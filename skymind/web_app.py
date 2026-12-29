"""Single local browser host for SkyMind. Only the MCP server owns the adapter."""
import argparse
import asyncio
import io
import json
import math
import os
import sys
import tempfile
import threading
import time
import uuid
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, StreamingResponse
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from starlette.middleware.trustedhost import TrustedHostMiddleware
from gazebo.flight import stroke
from mission_host import (system_for, call, language_round, mcp_child_env,
                          offline_steps, send_operator)

ROOT = Path(__file__).resolve().parent


def transcribe(audio):
    from faster_whisper import WhisperModel
    folder = ROOT/'.models/whisper-base'
    if not hasattr(transcribe, 'model'):
        name = str(folder) if (folder/'model.bin').exists() else 'base'
        transcribe.model = WhisperModel(name, device='cpu', compute_type='int8', local_files_only=True)
    segments, _ = transcribe.model.transcribe(io.BytesIO(audio), language='zh', beam_size=3, temperature=0,
                                             vad_filter=True, condition_on_previous_text=False)
    return ''.join(s.text for s in segments).strip()


class Console:
    def __init__(self, args, directory, session, tools):
        self.args, self.directory, self.session = args, Path(directory), session
        self.tools = [{'type':'function','function':{'name':t.name,'description':t.description,
                       'parameters':t.inputSchema}} for t in tools]
        self.history = [{'role':'system','content':system_for(args.backend)+' 用户要求飞行时预览并提交等待确认，除非用户明确只要预览。'}]
        self.events = deque(maxlen=16)
        self.trail = deque(maxlen=1000)
        self.context, self.mission, self.draft = {}, {}, None
        self.mode = 'nav' if args.backend=='px4_nav' else 'direct'
        self.camera = '未启用相机' if args.camera is None else '相机启动中'
        self.jpeg, self.label = None, '—'
        self.closed = threading.Event()
        self.points, self.last_tip, self.frozen = [], 0, False
        self.points_lock = threading.Lock()
        self.busy = asyncio.Lock()
        self.voice_lock = asyncio.Lock()
        self.drawing = Path(args.drawing).resolve()
        self.clients = 0
        self.error = ''
        self.original = []
        if self.drawing.exists():
            try:
                self.original = json.loads(self.drawing.read_text())['points']
            except (ValueError,KeyError,TypeError):
                pass

    def camera_loop(self):
        import cv2
        from app import detect, recognizer
        cap = cv2.VideoCapture(self.args.camera)
        try:
            if not cap.isOpened():
                raise RuntimeError('无法打开摄像头')
            with recognizer(video=True) as model:
                while not self.closed.is_set():
                    ok, frame = cap.read()
                    if not ok: raise RuntimeError('摄像头已断开')
                    frame = cv2.resize(cv2.flip(frame,1),(640,480))
                    mid = self.context.get('active_mission')
                    armed = self.mission.get('gesture_armed') and mid
                    tips = []
                    label,score = detect(model,frame,steer=not armed,pen=tips,video=True)
                    now = time.monotonic()
                    self.camera = '实时画面'
                    self.label = label if isinstance(label,str) else 'Pointing'
                    if tips:
                        x,y=tips[0]
                        cv2.arrowedLine(frame,(x,y),(int(x+64*label[0]),int(y+64*label[1])),
                                        (105,235,155),4,tipLength=.32)
                    cv2.putText(frame,self.label,(18,38),cv2.FONT_HERSHEY_SIMPLEX,.8,(120,255,200),2)
                    self.jpeg = cv2.imencode('.jpg',frame,[cv2.IMWRITE_JPEG_QUALITY,78])[1].tobytes()
                    if not self.clients: continue
                    if armed:
                        payload={'gesture':dict(mission_id=mid,label=label,score=score,stamp=now)}
                    elif self.mode=='direct' and not mid:
                        payload={'direct':label,'stamp':now}
                    elif self.mode=='draw':
                        with self.points_lock:
                            if self.last_tip and now-self.last_tip>.35: self.frozen=True
                            if tips and not self.frozen and len(self.points)<1500:
                                self.points.extend(tips)
                                self.last_tip=now
                        continue
                    else: continue
                    temp=self.directory/'frame.tmp'
                    temp.write_text(json.dumps(payload))
                    temp.replace(self.directory/'frame.json')
        except Exception as exc:
            self.camera=str(exc)
            self.jpeg=None
        finally:
            cap.release()

    async def monitor(self):
        while True:
            try:
                ctx=await call(self.session,'get_context',{})
                mid=ctx['active_mission'] or ctx['last_mission']
                if mid and (ctx['active_mission'] or self.mission.get('mission_id')!=mid or
                            self.mission.get('status') in ('EXECUTING','CANCELLING','WAITING_CONFIRMATION')):
                    self.mission=await call(self.session,'get_mission',{'mission_id':mid})
                self.context=ctx
                if ctx['telemetry_fresh'] and (not self.trail or math.dist(ctx['position'], self.trail[-1])>.025):
                    self.trail.append(ctx['position'])
                self.error=''
            except Exception as e:
                self.error=str(e)
            await asyncio.sleep(.12)

    async def invoke(self, session, name, args):
        event={'name':name,'args':args,'result':'调用中…'}
        self.events.appendleft(event)
        value=await call(session,name,args)
        if value.get('error'):
            event['result']=str(value['error'])[:220]
        elif name=='preview_mission':
            self.draft=value
            event['result']=value['plan_id']+' · '+str(len(value['steps']))+' 步'
        elif name=='get_context':
            event['result']=value['phase']+' · '+value['backend']
        else:
            event['result']=value.get('status','完成')+' '+value.get('mission_id','')
            if name=='submit_mission':
                self.draft=None
                self.mission=value
                self.context=value['telemetry']
        return value

    async def plan(self,text):
        if not text.strip(): raise HTTPException(400,'请输入指令')
        if self.busy.locked(): raise HTTPException(409,'上一条指令仍在处理中')
        async with self.busy:
            try:
                if self.args.llm:
                    if len(self.history)>25: self.history=self.history[:1]
                    history=self.history.copy()
                    previous=self.context.get('active_mission')
                    prior_draft=self.draft
                    answer=await language_round(self.session,self.tools,history,text,self.invoke)
                    self.history=history
                    if self.context.get('active_mission') and self.context['active_mission']!=previous:
                        answer='已提交，等待本地确认。请核对任务区显示的实际步骤。'
                    elif self.draft and self.draft is not prior_draft:
                        answer='已生成预览，尚未提交。请核对计划后点击「提交预览」。'
                    return {'text':text,'answer':answer or '工具调用达到上限，请查看调用记录。'}
                ctx=await self.invoke(self.session,'get_context',{})
                if text.strip() in ('状态','查询状态','/context'):
                    return {'text':text,'answer':f"{ctx['phase']} · 高度 {ctx['position'][2]:.2f} m"}
                draft=await self.invoke(self.session,'preview_mission',dict(
                    steps=offline_steps(text,ctx), start_gate='fresh_thumb_up' if '拇指' in text else 'operator'))
                if 'error' in draft: raise ValueError(draft['error'])
                if any(w in text for w in ('只预览','仅预览','不提交','不要提交')):
                    return {'text':text,'answer':'已生成预览，可在任务区提交。'}
                await self.submit(draft['plan_id'])
                return {'text':text,'answer':'已生成计划，等待你在任务区确认。'}
            except (ValueError,KeyError,OSError,RuntimeError) as e:
                raise HTTPException(400,str(e)[:300]) from e

    async def submit(self,pid):
        result=await self.invoke(self.session,'submit_mission',dict(plan_id=pid,request_id=uuid.uuid4().hex))
        if result.get('error'): raise HTTPException(409,result['error'][:200])
        return result

    def snapshot(self):
        with self.points_lock:
            points=self.points.copy()
        m=self.mission
        return dict(context=self.context,mission=m,draft=self.draft,events=list(self.events),
                    trail=list(self.trail),mode=self.mode,camera=self.camera,video=self.jpeg is not None,
                    label=self.label,points=points,original=self.original,llm=self.args.llm,
                    busy=self.busy.locked(),error=self.error)


def create_app(args):
    @asynccontextmanager
    async def lifespan(app):
        with tempfile.TemporaryDirectory(prefix='skymind-web-') as directory:
            cmd=['mcp_server.py','--backend',args.backend,'--operator-dir',directory,'--drawing',str(Path(args.drawing).resolve())]
            if args.backend_python: cmd+=['--backend-python',args.backend_python]
            if args.camera is not None: cmd+=['--gesture']
            params=StdioServerParameters(command=sys.executable,args=cmd,cwd=str(ROOT),env=mcp_child_env())
            async with stdio_client(params) as (r,w), ClientSession(r,w) as session:
                await session.initialize()
                host=Console(args,directory,session,(await session.list_tools()).tools)
                app.state.host=host
                poll=asyncio.create_task(host.monitor())
                camera=None
                if args.camera is not None:
                    camera=threading.Thread(target=host.camera_loop,daemon=True)
                    camera.start()
                try:
                    yield
                finally:
                    host.closed.set()
                    if camera: await asyncio.to_thread(camera.join,2)
                    poll.cancel()
                    await asyncio.gather(poll,return_exceptions=True)

    app=FastAPI(lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=['localhost','127.0.0.1','testserver'])

    @app.middleware('http')
    async def local_request(request, next_handler):
        from fastapi.responses import JSONResponse
        origin=request.headers.get('origin')
        if request.method=='POST' and origin and origin!='http://'+request.headers['host']:
            return JSONResponse({'detail':'仅限本机控制页面'},status_code=403)
        return await next_handler(request)

    @app.get('/')
    async def index():
        return FileResponse(ROOT/'web/index.html')

    @app.websocket('/ws')
    async def live(ws:WebSocket):
        origin=ws.headers.get('origin')
        if origin and origin!='http://'+ws.headers['host']:
            return await ws.close(code=1008)
        await ws.accept()
        h=app.state.host
        h.clients+=1
        try:
            while True:
                await ws.send_json(h.snapshot())
                await asyncio.sleep(.12)
        except (WebSocketDisconnect,OSError):
            pass
        finally:
            h.clients-=1

    @app.get('/api/video')
    async def video():
        async def stream():
            while True:
                frame=app.state.host.jpeg
                if frame: yield b'--frame\r\nContent-Type: image/jpeg\r\n\r\n'+frame+b'\r\n'
                await asyncio.sleep(.05)
        return StreamingResponse(stream(),media_type='multipart/x-mixed-replace; boundary=frame')

    @app.post('/api/chat')
    async def chat(data:dict):
        return await app.state.host.plan(data.get('text',''))

    @app.post('/api/voice')
    async def voice(file:UploadFile|None=None):
        audio=await file.read() if file else None
        if not audio: raise HTTPException(400,'没有录到音频，请重试或使用文字。')
        h=app.state.host
        try:
            async with h.voice_lock:
                text=await asyncio.to_thread(transcribe,audio)
        except Exception as exc:
            raise HTTPException(503,'无法离线转写，请检查 faster-whisper、base 权重及录音格式。可继续打字。') from exc
        if not text: raise HTTPException(400,'未识别到语音，请重试。')
        return await h.plan(text)

    @app.post('/api/drawing')
    async def drawing(data:dict):
        h=app.state.host
        with h.points_lock:
            points=data.get('points',h.points)
            if data.get('clear'):
                h.points,h.last_tip,h.frozen=[],0,False
                return {'ok':True}
            try: stroke(points)
            except (TypeError,ValueError): raise HTTPException(400,'请画一条更长的连续线条。')
            h.drawing.parent.mkdir(parents=True,exist_ok=True)
            tmp=h.drawing.with_suffix('.tmp')
            record=dict(drawing_id='drawing_'+str(time.time_ns()),points=points)
            tmp.write_text(json.dumps(record))
            tmp.replace(h.drawing)
            h.original=points
            h.frozen=True
        return {'drawing_id':record['drawing_id']}

    @app.post('/api/operator')
    async def operator(data:dict):
        h=app.state.host
        action=data.get('action')
        mid=h.context.get('active_mission')
        if h.args.backend=='px4_nav' and action in ('direct','draw','takeoff','land'):
            raise HTTPException(409,'请预览自主任务并确认')
        if action in ('direct','draw'):
            h.mode=action
            return {'ok':True}
        if action=='submit':
            if not h.draft or data.get('plan_id')!=h.draft['plan_id']:
                raise HTTPException(409,'请重新预览任务。')
            return await h.submit(data['plan_id'])
        if action=='stop': payload={'stop':True}
        elif action in ('takeoff','land') and not mid:
            payload={'manual':action.upper()}
        elif action in ('confirm','arm','cancel','home') and mid and data.get('mission_id')==mid:
            if action=='arm' and not h.jpeg: raise HTTPException(409,'请先启用相机。')
            payload={action:mid}
        else: raise HTTPException(409,'任务状态已变化，请检查当前任务。')
        if action!='stop' and (h.directory/'command.json').exists():
            raise HTTPException(409,'上一条操作尚未处理。')
        send_operator(h.directory,payload)
        return {'ok':True}

    return app


def options(argv=None):
    p=argparse.ArgumentParser()
    p.add_argument('--backend',choices=['mock','gazebo','px4_nav'],default='mock')
    p.add_argument('--backend-python')
    p.add_argument('--camera',type=int)
    p.add_argument('--llm',action='store_true')
    p.add_argument('--drawing',default=str(ROOT/'drawings/latest.json'))
    p.add_argument('--port',type=int,default=8000)
    return p.parse_args(argv)


if __name__=='__main__':
    args=options()
    if args.llm:
        os.environ.setdefault('SKYMIND_LLM_BASE_URL','http://127.0.0.1:8080/v1')
        os.environ.setdefault('SKYMIND_LLM_MODEL','skymind-local')
    uvicorn.run(create_app(args),host='127.0.0.1',port=args.port)
