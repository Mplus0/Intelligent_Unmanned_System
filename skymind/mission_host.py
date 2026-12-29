"""Terminal MCP host. Model can propose/submit, only operator confirms locally."""
import argparse
import asyncio
import json
import os
import pathlib
import re
import sys
import tempfile
import time
import urllib.request
import uuid
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SYSTEM="""You are a simulation-only SkyMind mission planner. Call get_context before planning. Use only advertised tools and known references. In world XY, trace.rotation_deg > 0 is counterclockwise and < 0 is clockwise (顺时针90度=-90), scale 0.5 is half size. Preview first. If the user requests submission, you MUST call submit_mission with the returned plan_id and a unique request_id. Preview alone only creates a draft; submit_mission only creates WAITING_CONFIRMATION and never starts motion. Local confirmation is a separate operator action unavailable to you. Never claim execution unless get_mission verifies it. Active mission changes require explicit operator cancellation. To edit waiting plan, use replace_plan_id. Ask if ambiguous. Never expose or access real flight hardware. Reply in Chinese briefly."""

def send_operator(directory, payload):
    p=pathlib.Path(directory)
    tmp=p/'command.tmp'
    tmp.write_text(json.dumps(payload))
    tmp.replace(p/'command.json')

async def call(session,name,args):
    r=await session.call_tool(name,args)
    return json.loads(r.content[0].text)

def offline_steps(text,context):
    """Intentionally limited template parser, not a language model."""
    if text.startswith('['): return json.loads(text)
    tokens=[]
    hover=re.search(r'(?:悬停|停|hover)\s*([0-9一二三四五六七八九十]+)\s*(?:秒|s)',text,re.I)
    if any(w in text for w in ['起飞','takeoff']): tokens.append({'action':'takeoff'})
    if '画' in text or 'trace' in text:
        drawing='imported' if 'imported' in context['drawing_ids'] else 'demo_arrow'
        tokens.append({'action':'trace','drawing_id':drawing,'scale':.5 if '一半' in text else 1,
                       'rotation_deg':-90 if '顺时针' in text and '90' in text else 0})
    for name,cn in [('center','中心'),('north','北'),('east','东'),('south','南'),('west','西')]:
        if ('去'+cn in text or 'move '+name in text): tokens.append({'action':'move_to','waypoint_id':name})
    if hover:
        n=hover.group(1)
        duration=int(n) if n.isdigit() else '零一二三四五六七八九十'.index(n)
        tokens.append({'action':'hover','duration_s':duration})
    if any(w in text for w in ['降落','land']): tokens.append({'action':'land'})
    if '贪吃蛇' in text or text.strip()=='snake':
        tokens.append({'action':'snake','seed':42})
    if not tokens: raise ValueError('离线模板不理解该指令，请输入 JSON 步骤或使用 --llm')
    return tokens

def llm_request(messages,tools):
    base=os.environ.get('SKYMIND_LLM_BASE_URL','https://api.openai.com/v1').rstrip('/')
    key=os.environ.get('SKYMIND_LLM_API_KEY')
    model=os.environ.get('SKYMIND_LLM_MODEL')
    if not model: raise ValueError('设置 SKYMIND_LLM_MODEL')
    headers={'Content-Type':'application/json'}
    if key: headers['Authorization']='Bearer '+key
    req=urllib.request.Request(base+'/chat/completions',headers=headers,
        data=json.dumps({'model':model,'messages':messages,'tools':tools,'temperature':.1,'max_tokens':512}).encode())
    with urllib.request.urlopen(req,timeout=float(os.environ.get('SKYMIND_LLM_TIMEOUT','90'))) as res:
        return json.load(res)['choices'][0]['message']

def model_tool_summary(value):
    """Leave original MCP replies in the local UI; keep long sampled paths out of LLM context."""
    if isinstance(value,list):
        return [model_tool_summary(x) for x in value]
    if not isinstance(value,dict):
        return value
    compact={}
    for key,item in value.items():
        if key in ('path','original_path','actual_path','trail') and isinstance(item,list):
            compact[key]={'samples':len(item),'start':item[0] if item else None,
                          'end':item[-1] if item else None}
        else:
            compact[key]=model_tool_summary(item)
    return compact


async def language_round(session,models_tools,history,text):
    history.append({'role':'user','content':text})
    preview_id=None
    submitted=False
    explicit_submit=(('提交' in text and not any(w in text for w in ('不要提交','不提交','仅预览','只预览')))
                     or bool(re.search(r'\bsubmit\b',text,re.I) and not re.search(r'\b(?:do not|don.t|never) submit\b',text,re.I)))
    for _ in range(8):
        msg=await asyncio.to_thread(llm_request,history,models_tools)
        history.append(msg)
        if not msg.get('tool_calls'):
            print('AI:',msg.get('content',''))
            # Some small tool-calling models stop after preview, incorrectly
            # treating it as submission. For an explicit user request only,
            # finish the non-executing MCP submission at the Host. No authority
            # is granted here; the operator still independently confirms.
            if preview_id and not submitted and explicit_submit:
                ctx=await call(session,'get_context',{})
                if not ctx.get('active_mission'):
                    value=await call(session,'submit_mission',{'plan_id':preview_id,'request_id':uuid.uuid4().hex})
                    print('HOST MCP submit_mission (explicit request, not LLM authorization):',json.dumps(value,ensure_ascii=False))
                    if value.get('status')=='WAITING_CONFIRMATION':
                        history.append({'role':'assistant','content':'本地 Host 已将已校验的预览提交到待操作者确认区：'+value['mission_id']+'。未开始执行。'})
            return
        for tc in msg['tool_calls']:
            f=tc['function']
            try:
                if f['name'] not in {t['function']['name'] for t in models_tools}: raise ValueError('tool not allowed')
                value=await call(session,f['name'],json.loads(f['arguments']))
            except Exception as e: value={'error':str(e)}
            if isinstance(value,dict):
                if f['name']=='preview_mission' and value.get('valid') and value.get('plan_id'):
                    preview_id=value['plan_id']
                    submitted=False
                if f['name']=='submit_mission' and value.get('status')=='WAITING_CONFIRMATION':
                    submitted=True
            print('MCP',f['name'],json.dumps(value,ensure_ascii=False))
            history.append({'role':'tool','tool_call_id':tc['id'],'content':json.dumps(model_tool_summary(value),ensure_ascii=False)})
    print('模型工具回合超过限制，未自动继续。')

async def gesture_confirm(session,directory,mission_id,camera):
    if camera is None: raise ValueError('fresh_thumb_up 需要 --camera 0')
    import cv2
    from app import recognizer, detect
    cap=cv2.VideoCapture(camera)
    if not cap.isOpened():
        cap.release()
        raise RuntimeError('摄像头不可用，任务仍未授权')
    try:
        with recognizer() as model:
            send_operator(directory,{'confirm':mission_id})
            # Ensure the arm command has reached the server before sending frames.
            for _ in range(20):
                m=await call(session,'get_mission',{'mission_id':mission_id})
                if m.get('gesture_armed'): break
                await asyncio.sleep(.1)
            else: raise RuntimeError('任务未进入手势确认状态')
            deadline=time.monotonic()+29
            while time.monotonic()<deadline:
                ok,frame=cap.read()
                if not ok: break
                label,score=detect(model,frame)
                send_operator(directory,{'gesture':{'mission_id':mission_id,'label':label,
                              'score':float(score),'stamp':time.monotonic()}})
                cv2.putText(frame,'Open palm or fist, THEN thumb up (hold); Q cancel',
                            (10,30),cv2.FONT_HERSHEY_SIMPLEX,.6,(0,255,0),2)
                cv2.putText(frame,str(label),(10,60),cv2.FONT_HERSHEY_SIMPLEX,.7,(0,255,0),2)
                cv2.imshow('SkyMind mission confirmation',frame)
                if cv2.waitKey(1)&255 in (ord('q'),27): break
                m=await call(session,'get_mission',{'mission_id':mission_id})
                if m.get('status')!='WAITING_CONFIRMATION':
                    print('手势确认结果:',m.get('status')); return
                await asyncio.sleep(.05)
            await call(session,'cancel_mission',{'mission_id':mission_id})
            print('手势确认取消或超时，未执行等待任务。')
    finally:
        cap.release()
        try: cv2.destroyWindow('SkyMind mission confirmation')
        except cv2.error: pass

async def demo(session,directory):
    for _ in range(60):
        c=await call(session,'get_context',{})
        if c.get('telemetry_fresh') and c['phase']=='GROUND':break
        await asyncio.sleep(.1)
    steps=[{'action':'takeoff'},{'action':'hover','duration_s':1},{'action':'land'}]
    p=await call(session,'preview_mission',{'steps':steps,'start_gate':'operator'})
    assert 'plan_id' in p,p
    m=await call(session,'submit_mission',{'plan_id':p['plan_id'],'request_id':uuid.uuid4().hex})
    print('待操作者确认',m['mission_id'],flush=True)
    assert m['status']=='WAITING_CONFIRMATION'
    await asyncio.sleep(.5)
    assert (await call(session,'get_mission',{'mission_id':m['mission_id']}))['status']=='WAITING_CONFIRMATION'
    # This CLI flag itself explicitly authorizes the predefined demonstration.
    send_operator(directory,{'confirm':m['mission_id']})
    for _ in range(100):
        m=await call(session,'get_mission',{'mission_id':m['mission_id']})
        print(m['status'],m['step_index'],m['telemetry']['phase'],flush=True)
        if m['status'] not in ('WAITING_CONFIRMATION','EXECUTING','CANCELLING'):
            if m['status']!='SUCCEEDED': raise RuntimeError(m)
            return
        await asyncio.sleep(.4)
    raise TimeoutError('demo timeout')

def mcp_child_env():
    # The SDK deliberately limits inherited variables. Forward only the chosen
    # simulator container identity; never forward model API credentials.
    name=os.environ.get('SKYMIND_GZ_CONTAINER')
    return {'SKYMIND_GZ_CONTAINER': name} if name else None


async def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--backend',choices=['mock','gazebo'],default='mock')
    p.add_argument('--backend-python')
    p.add_argument('--drawing','--drawing-file',dest='drawing')
    p.add_argument('--llm',action='store_true')
    p.add_argument('--visual',action='store_true',help='Read-only planned/actual simulator dashboard')
    p.add_argument('--camera',type=int,help='本地手势确认摄像头编号，如 0')
    p.add_argument('--demo',action='store_true',help='Authorize predefined takeoff/hover/land smoke demonstration')
    args=p.parse_args()
    with tempfile.TemporaryDirectory(prefix='skymind-operator-') as directory:
        cmd=['mcp_server.py','--backend',args.backend,'--operator-dir',directory]
        if args.backend_python: cmd+=['--backend-python',args.backend_python]
        if args.camera is not None: cmd+=['--gesture']
        if args.drawing: cmd+=['--drawing',str(pathlib.Path(args.drawing).resolve())]
        async with stdio_client(StdioServerParameters(command=sys.executable,args=cmd,
                cwd=str(pathlib.Path(__file__).resolve().parent),env=mcp_child_env())) as (r,w):
            async with ClientSession(r,w) as session:
                await session.initialize()
                tools=(await session.list_tools()).tools
                print('MCP 已连接:',', '.join(t.name for t in tools))
                if args.demo: await demo(session,directory); return
                llm_tools=[{'type':'function','function':{'name':t.name,'description':t.description,
                           'parameters':t.inputSchema}} for t in tools]
                history=[{'role':'system','content':SYSTEM}]
                print('模式:', '在线 LLM' if args.llm else '离线模板（非 AI）',
                      '\n输入语句/JSON 步骤； /confirm <mission_id> 执行； /submit <plan_id>； /status <id>； /cancel <id>； /context； /turn w/a/s/d； /stop； /quit')
                panel_task=None
                if args.visual:
                    from mission_panel import monitor
                    panel_task=asyncio.create_task(monitor(session,call))
                try:
                    await terminal_loop(session,directory,args,llm_tools,history)
                finally:
                    if panel_task:
                        panel_task.cancel()
                        try: await panel_task
                        except asyncio.CancelledError: pass
                        except Exception as e: print('Visual panel:',e)

async def terminal_loop(session,directory,args,llm_tools,history):
    while True:
        try: text=(await asyncio.to_thread(input,'SkyMind> ')).strip()
        except EOFError: break
        try:
            if not text: continue
            if text=='/quit': break
            if text=='/context': print(await call(session,'get_context',{}))
            elif text.startswith('/submit '):
                print(await call(session,'submit_mission',{'plan_id':text.split()[1],'request_id':uuid.uuid4().hex}))
            elif text.startswith('/confirm '):
                mid=text.split(maxsplit=1)[1]
                m=await call(session,'get_mission',{'mission_id':mid})
                if m.get('start_gate')=='fresh_thumb_up':
                    await gesture_confirm(session,directory,mid,args.camera)
                else:
                    send_operator(directory,{'confirm':mid})
                    print('本地确认已提交，请 /status 核对。')
            elif text.startswith('/status '):
                m=await call(session,'get_mission',{'mission_id':text.split()[1]})
                if 'actual_path' in m:
                    m['actual_samples']=len(m.pop('actual_path'))
                print(json.dumps(m,ensure_ascii=False))
            elif text.startswith('/cancel '): print(await call(session,'cancel_mission',{'mission_id':text.split()[1]}))
            elif text.startswith('/turn '):
                send_operator(directory,{'turn':{'w':[0,1],'s':[0,-1],'a':[-1,0],'d':[1,0]}[text.split()[1]]})
            elif text=='/stop': send_operator(directory,{'stop':True})
            elif args.llm: await language_round(session,llm_tools,history,text)
            else:
                c=await call(session,'get_context',{})
                if text.startswith('/replace '):
                    _,old,body=text.split(maxsplit=2)
                    draft={'replace_plan_id':old,'steps':offline_steps(body,c),'start_gate':'operator'}
                else: draft={'steps':offline_steps(text,c),'start_gate':'operator'}
                if '拇指' in text or 'thumb' in text: draft['start_gate']='fresh_thumb_up'
                result=await call(session,'preview_mission',draft)
                print('预览:',json.dumps(result,ensure_ascii=False))
                if 'plan_id' in result:
                    m=await call(session,'submit_mission',{'plan_id':result['plan_id'],'request_id':uuid.uuid4().hex})
                    print('待确认:',json.dumps(m,ensure_ascii=False))
        except Exception as e: print('错误:',e)
if __name__=='__main__':
    asyncio.run(main())
