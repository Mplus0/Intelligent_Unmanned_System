"""Synthetic gesture labels over local operator channel, actual MCP + mock telemetry.
No claim that a camera was tested."""
import asyncio
import time
import tempfile
import sys
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mission_host import call, send_operator

async def main():
    with tempfile.TemporaryDirectory() as d:
        async with stdio_client(StdioServerParameters(command=sys.executable,
               args=['mcp_server.py','--operator-dir',d,'--gesture'],
               cwd=str(Path(__file__).resolve().parent))) as (r,w):
            async with ClientSession(r,w) as s:
                await s.initialize()
                for _ in range(60):
                    c=await call(s,'get_context',{})
                    if c['telemetry_fresh'] and c['phase']=='GROUND': break
                    await asyncio.sleep(.1)
                p=await call(s,'preview_mission',{'steps':[{'action':'takeoff'},{'action':'land'}],
                             'start_gate':'fresh_thumb_up'})
                assert 'plan_id' in p,p
                m=await call(s,'submit_mission',{'plan_id':p['plan_id'],'request_id':'gesture-fixture'})
                mid=m['mission_id']
                async def send(label,count):
                    for _ in range(count):
                        send_operator(d,{'gesture':{'mission_id':mid,'label':label,'score':.95,'stamp':time.monotonic()}})
                        await asyncio.sleep(.07)
                await send('Thumb_Up',8)
                assert (await call(s,'get_mission',{'mission_id':mid}))['status']=='WAITING_CONFIRMATION'
                send_operator(d,{'confirm':mid})
                await asyncio.sleep(.15)
                assert (await call(s,'get_mission',{'mission_id':mid}))['gesture_armed']
                await send('Thumb_Up',10)
                m=await call(s,'get_mission',{'mission_id':mid})
                assert m['status']=='WAITING_CONFIRMATION' and m['telemetry']['phase']=='GROUND'
                await send('Open_Palm',5)
                await send('Thumb_Up',9)
                m=await call(s,'get_mission',{'mission_id':mid})
                assert m['status']=='EXECUTING',m
                print('PASS: stale/held thumb ignored; fresh release + thumb accepted',flush=True)
                await call(s,'cancel_mission',{'mission_id':mid})
                for _ in range(20):
                    m=await call(s,'get_mission',{'mission_id':mid})
                    if m['status']=='CANCELLED': break
                    await asyncio.sleep(.1)
                assert m['status']=='CANCELLED',m
                await send('Thumb_Up',8)
                assert (await call(s,'get_mission',{'mission_id':mid}))['status']=='CANCELLED'
                print('PASS: cancel confirmed by telemetry; held thumb cannot restart',flush=True)

if __name__=='__main__': asyncio.run(main())
