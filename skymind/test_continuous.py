import math
import unittest
from control import Continuous, SmoothMock


class TestContinuous(unittest.TestCase):
    def setUp(self):
        self.ctrl = Continuous()
        self.sim = SmoothMock()
        self.t = 0.
        self.sent = []
        self.stops = 0
        self.run_for('Open_Palm', .5)

    def run_for(self, signal, seconds, valid=True):
        speeds = []
        for i in range(round(seconds*50)):
            self.t += .02
            p, speed, _ = self.sim.read(self.t)
            speeds.append(speed)
            state, goal = self.ctrl.update(self.t, signal, p, speed, valid)
            if goal == 'STOP':
                self.stops += 1
                self.sim.stop()
            elif goal:
                self.sent.append((self.t,goal))
                self.sim.send(goal)
        return speeds

    def test_cruise(self):
        speeds = self.run_for([0,1],4)
        self.assertGreater(min(speeds[35:]),1.5)
        self.assertGreater(self.sim.pos[1],5)
        self.assertTrue(all(b[0]-a[0]>=.15 for a,b in zip(self.sent,self.sent[1:])))

    def test_turn(self):
        self.run_for([0,1],1)
        speeds = self.run_for([1,0],1)
        self.assertGreater(min(speeds),.8)
        self.assertGreater(self.sim.pos[0],.7)
        self.assertGreater(self.sim.pos[1],.7)
        self.assertEqual(self.stops,0)

    def test_diagonal_reverse(self):
        self.run_for([.707,.707],1)
        x,y,_=self.sim.pos
        self.assertAlmostEqual(x,y)
        self.run_for([-.707,-.707],1.6)
        self.assertLess(self.sim.pos[0],0)

    def test_release(self):
        self.run_for([1,0],1.5)
        x=self.sim.pos[0]
        self.run_for('Missing',1)
        self.assertLess(self.sim.pos[0]-x,.31)
        self.assertEqual(self.sim.velocity,(0,0))
        self.run_for([1,0],1)
        self.assertIsNone(self.ctrl.active)
        self.assertEqual(self.stops,1)

    def test_limit(self):
        self.run_for([1,0],9)
        self.assertLessEqual(self.sim.pos[0],10)
        self.assertEqual(self.stops,1)
        self.assertTrue(all(abs(p[0])<=10 for _,p in self.sent))

    def test_loss(self):
        self.run_for([0,1],1)
        self.run_for([0,1],.2,False)
        self.run_for([0,1],1)
        self.assertEqual(self.stops,1)
        self.assertIsNone(self.ctrl.active)

    def test_short_noise(self):
        for bad in [[0,1],[1,0],[float('nan'),0],[0,0],[2,0]]:
            self.run_for(bad,.1)
        self.assertFalse(self.sent)
