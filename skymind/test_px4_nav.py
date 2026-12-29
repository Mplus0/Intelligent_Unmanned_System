import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mission_host import offline_steps
from px4_nav import Flight, HOME, NAV_TOOLS, NavManager, launch_spec, route

class NavigationTests(unittest.TestCase):
    def test_route(self):
        steps=route([dict(action='move_relative',dx=2,dy=0,dz=1),
                     dict(action='patrol',points=[[1,2,3],[4,5,6]]),dict(action='return_home')])
        self.assertEqual(steps[0]['target'],[HOME[0]+2,HOME[1],HOME[2]+1])
        self.assertEqual(steps[-1]['target'],HOME)
        self.assertIn(';1,2,3;4,5,6;',launch_spec(steps,'test')[1]['MISSION_GOALS_XYZ_M'])

    def test_survey(self):
        cmd,env=launch_spec(route(offline_steps('区域探索建图',dict(backend='px4_nav'))),'test')
        self.assertIn('survey',cmd[0])
        self.assertNotIn('MISSION_GOALS_XYZ_M',env)

    def test_waiting_does_not_launch(self):
        with patch('px4_nav.subprocess.Popen') as proc:
            manager=NavManager('px4_nav')
            try:
                self.assertTrue(manager.thread.is_alive())
                import time
                time.sleep(.12)
                plan=manager.call('preview_mission',dict(steps=[dict(action='survey')],start_gate='operator'))
                mission=manager.submit(plan['plan_id'],'req')
                self.assertEqual(mission['status'],'WAITING_CONFIRMATION')
                self.assertNotIn('confirm',{x['name'] for x in NAV_TOOLS})
                manager.cancel(mission['mission_id'])
                proc.assert_not_called()
            finally: manager.close()

    def test_log_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Flight(dict(mission_id='test'))
            f.folder=Path(tmp)
            (f.folder/'mppi').mkdir()
            (f.folder/'mppi/mppi_track.jsonl').write_text('{"p":[0,0,0],"stamp_ns":0}\n{"p":[0,3,4],"stamp_ns":2000000000}\n')
            (f.folder/'ros_drone_nav.log').write_text('MISSION_RESULT success=true\n')
            f.logs()
            self.assertEqual(f.metrics['distance_m'],5)
            self.assertEqual(f.metrics['mean_mps'],2.5)
            self.assertIsNone(f.metrics['collision_free'])
            self.assertFalse(f.landed)
            with (f.folder/'ros_drone_nav.log').open('a') as log: log.write('VEHICLE_DESTROYED\n')
            f.logs()
            self.assertFalse(f.metrics['collision_free'])
            f.close()
