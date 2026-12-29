"""Explicit closed-loop local test; use python test_mcp_integration.py."""
import asyncio
import json
import tempfile
import sys
import uuid
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mission_host import call, send_operator

async def wait(session,id,timeout=45):
    for _ in range(int(timeout*4)):
        m=await call(session,'get_mission',{'mission_id':id})
        if m['status'] not in ('EXECUTING','WAITING_CONFIRMATION','CANCELLING'):
            assert m['status']=='SUCCEEDED',m
            return m
        await asyncio.sleep(.25)
    raise TimeoutError(id)

async def main():
    with tempfile.TemporaryDirectory() as d:
        async with stdio_client(StdioServerParameters(command=sys.executable,
          args=['mcp_server.py','--operator-dir',d],cwd=str(Path(__file__).resolve().parent))) as (r,w):
            async with ClientSession(r,w) as s:
                await s.initialize()
                for _ in range(100):
                    c=await call(s,'get_context',{})
                    if c['telemetry_fresh'] and c['phase']=='GROUND': break
                    await asyncio.sleep(.05)
                async def run(steps):
                    p=await call(s,'preview_mission',{'steps':steps,'start_gate':'operator'})
                    assert 'plan_id' in p,p
                    m=await call(s,'submit_mission',{'plan_id':p['plan_id'],'request_id':uuid.uuid4().hex})
                    assert m['status']=='WAITING_CONFIRMATION',m
                    send_operator(d,{'confirm':m['mission_id']})
                    result=await wait(s,m['mission_id'])
                    print('SUCCEEDED:',[t['action'] for t in steps],result['telemetry']['phase'],
                          'samples=',len(result['actual_path']),flush=True)
                    return result
                result=await run([{'action':'takeoff'},{'action':'trace','drawing_id':'demo_L','rotation_deg':90,'scale':.25},{'action':'hover','duration_s':1}])
                assert result['step_index']==3
                assert set(c['available_actions']) == {'takeoff','hover','move_to','move_relative','fly_pattern','trace','land'}
                result=await run([{'action':'land'}])
                assert result['telemetry']['phase']=='GROUND'
if __name__=='__main__': asyncio.run(main())
