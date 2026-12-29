import time
import unittest
from mission import MissionManager, FreshThumb

class MissionTests(unittest.TestCase):
    def setUp(self):
        self.m=MissionManager(autostart=False)
        self.m.telemetry.update(phase='GROUND',pos=[0,0,.12],odom_valid=True,received=time.monotonic())
    def plan(self,steps=None,replace=None):
        return self.m.call('preview_mission',{'steps':steps or [{'action':'takeoff'},{'action':'hover','duration_s':1},{'action':'land'}],
                        'start_gate':'operator',**({'replace_plan_id':replace} if replace else {})})
    def test_no_start_before_confirmation(self):
        p=self.plan(); m=self.m.submit(p['plan_id'],'one')
        self.assertEqual(m['status'],'WAITING_CONFIRMATION')
        self.assertEqual(self.m.tick(time.monotonic()),'Missing')
        self.assertEqual(self.m.submit(p['plan_id'],'one')['mission_id'],m['mission_id'])
        self.assertTrue(self.m.confirm(m['mission_id']))
        self.assertEqual(self.m.tick(time.monotonic()),'TAKEOFF')
    def test_replace_revokes(self):
        p=self.plan(); m=self.m.submit(p['plan_id'],'one')
        q=self.plan(replace=p['plan_id'])
        self.assertFalse(self.m.confirm(m['mission_id']))
        self.assertEqual(self.m.read(m['mission_id'])['status'],'SUPERSEDED')
        with self.assertRaises(ValueError): self.m.submit(p['plan_id'],'two')
        self.assertEqual(self.m.submit(q['plan_id'],'three')['status'],'WAITING_CONFIRMATION')
    def test_bounds(self):
        self.m.telemetry.update(phase='FLY',pos=[9.3,0,1.5])
        with self.assertRaises(ValueError):
            self.plan([{'action':'trace','drawing_id':'demo_arrow','scale':1,'rotation_deg':0}])
    def test_stale_pose(self):
        p=self.plan(); m=self.m.submit(p['plan_id'],'one')
        self.m.telemetry['pos']=[1,0,.12]
        self.assertFalse(self.m.confirm(m['mission_id']))
        self.assertEqual(self.m.read(m['mission_id'])['status'],'FAILED')
    def test_cancel(self):
        p=self.plan(); m=self.m.submit(p['plan_id'],'one')
        self.assertEqual(self.m.cancel(m['mission_id'])['status'],'CANCELLED')
        self.assertFalse(self.m.confirm(m['mission_id']))
    def test_fresh_thumb(self):
        self.m.gesture_enabled=True
        p=self.m.call('preview_mission',{'steps':[{'action':'takeoff'}],'start_gate':'fresh_thumb_up'})
        mid=self.m.submit(p['plan_id'],'fresh')['mission_id']
        self.assertTrue(self.m.confirm(mid))
        t=self.m.gates[mid].armed_at
        for i in range(12):
            self.assertFalse(self.m.gesture(mid,'Thumb_Up',.9,t+i*.06))
        self.assertEqual(self.m.tick(time.monotonic()),'Missing')
        for i in range(4):
            self.assertFalse(self.m.gesture(mid,'Open_Palm',.9,t+.75+i*.06))
        for i in range(7):
            result=self.m.gesture(mid,'Thumb_Up',.9,t+1+i*.06)
            if i<6: self.assertFalse(result)
        self.assertTrue(result)
        self.assertFalse(self.m.gesture(mid,'Thumb_Up',.9,t+1.42))
        self.assertEqual(self.m.tick(time.monotonic()),'TAKEOFF')

    def test_gesture_cancel(self):
        self.m.gesture_enabled=True
        p=self.m.call('preview_mission',{'steps':[{'action':'takeoff'}],'start_gate':'fresh_thumb_up'})
        mid=self.m.submit(p['plan_id'],'cancel')['mission_id']
        self.assertTrue(self.m.confirm(mid))
        self.m.cancel(mid)
        self.assertFalse(self.m.gesture(mid,'Thumb_Up',.99))
        self.assertEqual(self.m.tick(time.monotonic()),'Missing')

    def test_thumb_gap(self):
        g=FreshThumb(0)
        for t in (0,.08,.16): self.assertFalse(g.observe(t,'Open_Palm',.9))
        self.assertFalse(g.observe(.24,'Thumb_Up',.9))
        for t in (.8,.9,1.,1.1,1.2): self.assertFalse(g.observe(t,'Thumb_Up',.9))

    def test_stale_trace_done_cannot_complete_new_trace(self):
        now=time.monotonic()
        self.m.telemetry.update(phase='FLY',state='TRACE DONE',pos=[0,0,1.5],speed=0)
        self.m.drawings['loop']=[(0,0),(100,0),(100,100),(0,100),(0,0)]
        p=self.plan([{'action':'trace','drawing_id':'loop','scale':.25,'rotation_deg':0},
                     {'action':'trace','drawing_id':'loop','scale':.25,'rotation_deg':0}])
        mid=self.m.submit(p['plan_id'],'loop')['mission_id']
        self.assertTrue(self.m.confirm(mid))
        self.assertIsInstance(self.m.tick(now),dict)
        self.m.tick(now+.05)
        self.assertEqual(self.m.missions[mid]['step_index'],0)
        self.m.telemetry.update(phase='TRACE',state='TRACE 1/10')
        self.m.tick(now+.1)
        self.m.telemetry.update(phase='FLY',state='TRACE DONE')
        self.m.tick(now+.15)
        self.assertEqual(self.m.missions[mid]['step_index'],1)
        self.assertIsInstance(self.m.tick(now+.2),dict)
        self.m.tick(now+.25)
        self.assertEqual(self.m.missions[mid]['step_index'],1)
        self.m.telemetry.update(phase='TRACE',state='TRACE 1/10')
        self.m.tick(now+.3)
        self.m.telemetry.update(phase='FLY',state='TRACE DONE')
        self.m.tick(now+.35)
        self.assertEqual(self.m.missions[mid]['step_index'],2)

    def test_cancel_requires_stopped(self):
        p=self.plan();mid=self.m.submit(p['plan_id'],'moving')['mission_id']
        self.m.confirm(mid)
        self.m.cancel(mid)
        self.m.telemetry.update(phase='HOLD',speed=.3)
        now=time.monotonic()
        self.m.tick(now)
        self.m.tick(now+.1)
        self.assertEqual(self.m.missions[mid]['status'],'CANCELLING')
        self.m.telemetry['speed']=.05
        self.m.tick(now+.2)
        self.assertEqual(self.m.missions[mid]['status'],'CANCELLED')

    def test_invalid_action(self):
        with self.assertRaises(Exception): self.plan([{'action':'takeoff','height':10}])

if __name__=='__main__':
    unittest.main()
