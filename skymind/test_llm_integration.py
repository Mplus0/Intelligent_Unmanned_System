"""Loopback fixture for OpenAI-compatible function-call protocol. Not a live LLM."""
import asyncio
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import json
import os
import sys
import tempfile
import threading
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mission_host import call, language_round

class FakeLLM(BaseHTTPRequestHandler):
    n=0
    def log_message(self,*args): pass
    def do_POST(self):
        assert self.path=='/v1/chat/completions'
        data=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        assert data['model']=='fixture-only'
        assert {t['function']['name'] for t in data['tools']}=={
            'get_context','preview_mission','submit_mission','get_mission','cancel_mission'}
        idx=FakeLLM.n; FakeLLM.n+=1
        if idx==0: name,arguments='get_context',{}
        elif idx==1:
            context=json.loads(data['messages'][-1]['content'])
            assert context['telemetry_fresh']
            name,arguments='preview_mission',{'steps':[{'action':'takeoff'},{'action':'hover','duration_s':1}],
                                          'start_gate':'operator'}
        elif idx==2:
            plan=json.loads(data['messages'][-1]['content'])
            name,arguments='submit_mission',{'plan_id':plan['plan_id'],'request_id':'llm-fixture'}
        else:
            mission=json.loads(data['messages'][-1]['content'])
            assert mission['status']=='WAITING_CONFIRMATION' and mission['step_index']==0
            msg={'role':'assistant','content':'TEST FIXTURE: pending operator confirmation'}
            self.reply(msg); return
        self.reply({'role':'assistant','content':None,'tool_calls':[{'type':'function','id':f'fixture-{idx}',
                    'function':{'name':name,'arguments':json.dumps(arguments)}}]})
    def reply(self,msg):
        body=json.dumps({'choices':[{'message':msg}]}).encode()
        self.send_response(200)
        self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(body)))
        self.end_headers(); self.wfile.write(body)

async def main():
    server=ThreadingHTTPServer(('127.0.0.1',0),FakeLLM)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    # Explicitly override any user credentials; this fixture is local only.
    os.environ['SKYMIND_LLM_BASE_URL']=f'http://127.0.0.1:{server.server_port}/v1'
    os.environ['SKYMIND_LLM_MODEL']='fixture-only'
    os.environ.pop('SKYMIND_LLM_API_KEY',None)
    try:
        with tempfile.TemporaryDirectory() as d:
            async with stdio_client(StdioServerParameters(command=sys.executable,args=['mcp_server.py','--operator-dir',d],
                        cwd=str(Path(__file__).resolve().parent))) as (r,w):
                async with ClientSession(r,w) as session:
                    await session.initialize()
                    for _ in range(100):
                        c=await call(session,'get_context',{})
                        if c['telemetry_fresh']: break
                        await asyncio.sleep(.05)
                    tools=[{'type':'function','function':{'name':t.name,'description':t.description,'parameters':t.inputSchema}}
                           for t in (await session.list_tools()).tools]
                    history=[{'role':'system','content':'fixture only'}]
                    await language_round(session,tools,history,'起飞后悬停一秒')
                    c=await call(session,'get_context',{})
                    assert c['phase']=='GROUND'
                    result=await call(session,'get_mission',{'mission_id':c['active_mission']})
                    assert result['status']=='WAITING_CONFIRMATION'
                    assert FakeLLM.n==4
                    print('PASS: HTTP function-call fixture → real MCP → waiting confirmation, GROUND')
    finally:
        server.shutdown(); server.server_close()

if __name__=='__main__': asyncio.run(main())
