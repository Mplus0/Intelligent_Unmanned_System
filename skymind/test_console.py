import json
import math
import tempfile
import time
import unittest
from unittest.mock import patch
from pathlib import Path

from fastapi.testclient import TestClient
from gazebo.flight import Flight
from gazebo.velocity import Velocity
from mission import FreshThumb, MissionManager
from mission_host import offline_steps
from web_app import create_app, options


class ControlTests(unittest.TestCase):
    def test_thumb_transition(self):
        for n,expected in [(5,True),(9,False)]:
            g=FreshThumb(0)
            for i,label in enumerate(['Closed_Fist']*3+['Transition','None']+['Transition']*(n-2)+['Thumb_Up']*6):
                g.observe(i*.1,label,.94)
            self.assertEqual(g.done,expected)

    def test_dropout_and_filter(self):
        v=Velocity()
        for i,s in enumerate(['Open_Palm']*9+[[1,0]]*12+['Missing']*2+[[0,1]]):
            v.observe(i*.05,s)
            state,_=v.tick(i*.05,.05,(0,0,0),i*.05)
        self.assertEqual(state,'STEERING')
        self.assertTrue(0<v.direction[0]<1 and 0<v.direction[1]<1)

    def test_patterns(self):
        manager=MissionManager(autostart=False)
        manager.telemetry.update(phase='GROUND',pos=[0,0,.12],odom_valid=True,received=time.monotonic())
        for name in ['circle','figure8','square','spiral']:
            steps=[{'action':'takeoff'},dict(action='move_relative',dx=1,dy=2,dz=.2),
                   dict(action='fly_pattern',pattern=name,radius=.8,turns=2,altitude_delta=1)]
            route=manager.call('preview_mission',dict(steps=steps,start_gate='operator'))['steps'][-1]['path']
            self.assertEqual(route[0],[1,2,1.7])
            self.assertAlmostEqual(math.dist(route[-1],[1,2,2.7]),0)
            self.assertAlmostEqual(route[48][2],2.2)
            self.assertGreater(max(p[1] for p in route),2.3)

    def test_mixed_waypoints(self):
        f=Flight()
        p=[0,0,1.5,0]
        f.enter('FLY',0)
        for i in range(300):
            now=.04*i
            f.observe(now,{'path':[[0,0],[0,0,2.45],[1,0]]} if not i else 'Missing',p)
            _,v=f.tick(now,.04,p,now,0)
            p[:3]=[a+.04*b for a,b in zip(p,v)]
        self.assertEqual(f.message,'TRACE DONE')
        self.assertAlmostEqual(p[2],2.45,places=3)

    def test_local_arm_and_frame_priority(self):
        with tempfile.TemporaryDirectory() as folder:
            manager=MissionManager(operator_dir=folder,autostart=False,gesture_enabled=True)
            manager.telemetry.update(phase='GROUND',pos=[0,0,.12],odom_valid=True,received=time.monotonic())
            plan=manager.preview([{'action':'takeoff'}],'operator')
            mid=manager.submit(plan['plan_id'],'web')['mission_id']
            def send(**args):
                Path(folder,'command.json').write_text(json.dumps(args))
                return manager.operator()
            Path(folder,'frame.json').write_text(json.dumps(dict(direct=[1,0],stamp=time.monotonic())))
            send(arm=mid)
            self.assertTrue(manager.read(mid)['gesture_armed'])
            self.assertIsNone(manager.operator())
            self.assertEqual(manager.read(mid)['status'],'WAITING_CONFIRMATION')
            send(cancel=mid)
            self.assertFalse(manager.read(mid)['gesture_armed'])
            self.assertFalse(manager.confirm(mid))

    def test_templates(self):
        steps=offline_steps('起飞，往前飞 2 米，上升 1 米，降落',{})
        self.assertEqual([s.get('dy') for s in steps],[None,2,0,None])
        self.assertEqual(steps[2]['dz'],1)
        self.assertEqual(offline_steps('半径一米，螺旋上升1.2米，飞两圈',{})[0],
                         dict(action='fly_pattern',pattern='spiral',altitude_delta=1.2,turns=2,radius=1))


class WebTests(unittest.TestCase):
    def test_web_mcp_operator(self):
        with tempfile.TemporaryDirectory() as directory:
            drawing=Path(directory)/'latest.json'
            app=create_app(options(['--drawing',str(drawing)]))
            with TestClient(app) as client, client.websocket_connect('/ws') as ws:
                def wait(predicate):
                    for _ in range(160):
                        snapshot=ws.receive_json()
                        if predicate(snapshot): return snapshot
                    self.fail(str(snapshot)[:300])
                wait(lambda s:s['context'].get('telemetry_fresh'))
                self.assertEqual(client.post('/api/voice').status_code,400)
                self.assertTrue(client.post('/api/drawing',json={'points':[[0,5],[100,5]]}).is_success)
                self.assertTrue(drawing.exists())
                result=client.post('/api/chat',json={'text':'起飞，向右飞0.5米，上升0.3米，降落'})
                self.assertTrue(result.is_success,result.text)
                s=wait(lambda s:s['mission'].get('status')=='WAITING_CONFIRMATION')
                self.assertEqual(s['context']['phase'],'GROUND')
                self.assertIn('imported',s['context']['drawing_ids'])
                self.assertEqual(client.post('/api/operator',json={'action':'takeoff'}).status_code,409)
                mid=s['mission']['mission_id']
                self.assertTrue(client.post('/api/operator',json=dict(action='confirm',mission_id=mid)).is_success)
                final=wait(lambda s:s['mission'].get('status')=='SUCCEEDED')
                self.assertGreater(max(p[2] for p in final['mission']['actual_path']),1.74)
                self.assertEqual(final['context']['phase'],'GROUND')
                with patch('web_app.transcribe',return_value='起飞，飞一个圆，降落'):
                    voice=client.post('/api/voice',files={'file':('sample.webm',b'sample')})
                self.assertTrue(voice.is_success,voice.text)
                pending=wait(lambda s:s['mission'].get('status')=='WAITING_CONFIRMATION')
                self.assertEqual(pending['mission']['plan_steps'][1]['pattern'],'circle')
                self.assertTrue(client.post('/api/operator',json=dict(action='cancel',
                    mission_id=pending['mission']['mission_id'])).is_success)
                wait(lambda s:s['mission'].get('status')=='CANCELLED')
