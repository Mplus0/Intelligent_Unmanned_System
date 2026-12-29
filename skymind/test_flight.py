"""Run on Ubuntu alongside the velocity suite. No hardware publishers."""
import math
import unittest
from xml.etree import ElementTree
from gazebo.flight import Flight, STOP, stroke
from gazebo.trainer import world


class TestFlight(unittest.TestCase):
    def setUp(self):
        self.f = Flight()
        self.now = 1.
        self.pose = (0.,0.,.12,0.)
        self.frame()

    def frame(self, msg='Missing', speed=0.):
        self.now += .05
        self.f.observe(self.now,msg,self.pose)
        return self.f.tick(self.now,.05,self.pose,self.now,speed)

    def fly(self):
        self.assertGreater(self.frame('TAKEOFF')[1][2],0)
        self.pose = (0.,0.,1.5,0.)
        for _ in range(12):
            self.frame()
        self.assertEqual(self.f.phase,'FLY')

    def test_keyboard_after_climb(self):
        move = {'keyboard':[0,1]}
        self.assertEqual(self.frame(move), ('GROUND', STOP))
        self.frame('TAKEOFF')
        self.assertEqual(self.frame(move)[1][:2], (0,0))
        self.pose = (0.,0.,1.5,0.)
        for _ in range(12):
            self.frame()
        self.assertGreater(self.frame(move)[1][1], 0)
        self.assertEqual(self.frame()[1], STOP)
        self.assertLess(self.frame({'keyboard':[-1,0]})[1][0], 0)
        self.assertEqual(self.frame({'keyboard':[4,0]})[1], STOP)

    def test_ground_lock(self):
        self.assertEqual(self.frame([1,0]),('GROUND',STOP))

    def test_vertical_feedback(self):
        self.fly()
        self.pose=(0,0,1.4,0)
        self.assertGreater(self.frame()[1][2],0)
        self.assertLess(self.frame('LAND')[1][2],0)
        self.pose=(0,0,.12,0)
        for _ in range(12):
            self.frame()
        self.assertEqual(self.f.phase,'GROUND')

    def test_frozen_height(self):
        self.frame('TAKEOFF')
        for _ in range(260):
            self.frame()
        self.assertEqual(self.f.phase,'HOLD')

    def test_closed_loop_needs_progress(self):
        self.fly()
        self.frame({'stroke':[[0,0],[100,0],[100,100],[0,100],[0,0]]})
        for _ in range(15):
            self.frame()
        self.assertEqual(self.f.phase,'TRACE')
        self.assertEqual(self.frame('STOP')[1],STOP)
        self.assertIsNone(self.f.goal)

    def test_path_completion(self):
        self.fly()
        self.frame({'stroke':[[0,0],[0,100],[100,100]]})
        for _ in range(500):
            _,(x,y,z)=self.frame()
            self.pose=tuple(a+.05*b for a,b in zip(self.pose,(x,y,z,0)))
            if self.f.message=='TRACE DONE':
                break
        self.assertEqual(self.f.message,'TRACE DONE')
        self.assertLess(math.dist(self.pose[:2],(4,-4)),.08)

    def test_bounds_and_input(self):
        self.fly()
        self.pose=(8.,0.,1.5,0.)
        self.assertEqual(self.frame({'stroke':[[0,0],[100,0]]}),('INVALID PATH',STOP))
        with self.assertRaises(ValueError):
            stroke([[0,0],[1,1]])
        with self.assertRaises(ValueError):
            stroke([[0,0],[math.nan,20]])

    def test_stale_odom(self):
        self.fly()
        self.frame({'stroke':[[0,0],[0,100]]})
        self.assertEqual(self.f.tick(self.now,.05,self.pose,self.now-.4,0.),('WAIT ODOM',STOP))
        self.assertEqual(self.frame(),('HOLD',STOP))

    def test_input_timeout(self):
        self.fly()
        self.assertEqual(self.f.tick(self.now+.4,.05,self.pose,self.now+.4,0.),('INPUT LOST',STOP))

    def test_fixture(self):
        model=ElementTree.fromstring(world()).find("./world/model[@name='skymind_sim']")
        self.assertEqual(model.findtext('plugin/odom_topic'),'/model/skymind_sim/odometry')
        self.assertEqual(model.findtext('plugin/topic'),'/model/skymind_sim/cmd_vel')
