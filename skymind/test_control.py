import unittest
from control import Controller, Mock, MOVES


class TestControl(unittest.TestCase):
    def setUp(self):
        self.c = Controller()
        self.sim = Mock()
        self.t = 0
        self.sent = []

    def run_frames(self, label, count=7, valid=True):
        for _ in range(count):
            self.t += .1
            pos, speed, _ = self.sim.read(self.t)
            state, target = self.c.update(self.t, label, pos, speed, valid)
            if target:
                self.sent.append(target)
                self.sim.send(target)
        return state

    def test_square_and_hold(self):
        for label in MOVES:
            self.run_frames('Open_Palm')
            self.run_frames('Transition', 3)
            self.run_frames(label, 50)
        self.assertEqual(self.sent, [(0,2,1.5),(0,0,1.5),(-2,0,1.5),(0,0,1.5)])
        self.assertIsNone(self.c.goal)

    def test_requires_palm(self):
        self.run_frames('Victory', 12)
        self.run_frames('Open_Palm', 3)
        self.run_frames('Victory')
        self.assertFalse(self.sent)

    def test_drop(self):
        for label,valid in [('Missing',True),('Thumb_Up',False)]:
            self.run_frames('Open_Palm')
            self.run_frames('Thumb_Up',3)
            self.run_frames(label,1,valid)
            self.run_frames('Thumb_Up')
        self.assertFalse(self.sent)

    def test_stale(self):
        self.run_frames('Open_Palm')
        self.t += 1
        self.run_frames('Victory')
        self.assertFalse(self.sent)

    def test_bounds(self):
        self.sim.target = self.sim.pos = (10,0,1.5)
        self.run_frames('Open_Palm')
        self.run_frames('Victory')
        self.assertFalse(self.sent)

    def test_busy_and_timeout(self):
        self.run_frames('Open_Palm')
        self.run_frames('Victory')
        self.sim.target = self.sim.pos
        self.run_frames('Open_Palm')
        self.assertEqual(self.run_frames('Thumb_Down',310),'TIMEOUT - CHECK SIM')
        self.assertEqual(len(self.sent),1)

    def test_unstable(self):
        self.run_frames('Open_Palm')
        for _ in range(5):
            self.run_frames('Thumb_Up',3)
            self.run_frames('Victory',3)
        self.assertFalse(self.sent)

    def test_bad_odom(self):
        self.run_frames('Open_Palm')
        self.c.update(self.t+.01,'Victory',(float('nan'),0,1.5),0)
        self.run_frames('Victory')
        self.assertFalse(self.sent)
