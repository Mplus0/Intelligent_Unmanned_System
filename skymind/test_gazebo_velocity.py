"""Pending Ubuntu acceptance tests. No simulator required for these unit cases."""
import math
import unittest
from gazebo.velocity import Velocity, ZERO


class TestVelocity(unittest.TestCase):
    def setUp(self):
        self.c = Velocity()
        self.t = 0.
        self.pose = (0.,0.,0.)

    def frames(self, signal, n):
        for _ in range(n):
            self.t += .05
            self.c.observe(self.t,signal)
            state,cmd = self.c.tick(self.t,.05,self.pose,self.t)
        return state,cmd

    def fly(self):
        self.frames('Open_Palm',10)
        return self.frames([1,0],25)

    def test_activation(self):
        self.assertEqual(self.frames([1,0],30)[1],ZERO)
        self.assertEqual(self.fly()[1],(self.c.speed,0.))

    def test_turn(self):
        self.fly()
        _,v = self.frames([0,1],1)
        self.assertGreater(v[1],0)
        self.assertGreater(v[0],0)
        self.assertLessEqual(math.dist(v,(self.c.speed,0)),.125001)
        self.assertAlmostEqual(self.frames([0,1],25)[1][1],self.c.speed)

    def test_world_to_body(self):
        self.pose = (0.,0.,math.pi/2)
        _,v = self.fly()
        self.assertAlmostEqual(v[0],0)
        self.assertAlmostEqual(v[1],-self.c.speed)

    def test_release(self):
        self.fly()
        self.assertEqual(self.frames('Missing',1)[0],'BRAKING')
        self.frames('Missing',4)
        self.assertEqual(self.frames([1,0],12)[1],ZERO)

    def test_odom_timeout(self):
        self.fly()
        self.assertEqual(self.c.tick(self.t,.02,self.pose,self.t-.5),('WAIT ODOM',ZERO))
        self.assertEqual(self.frames([1,0],15)[1],ZERO)

    def test_camera_timeout(self):
        self.fly()
        for _ in range(20):
            self.t += .05
            _,v = self.c.tick(self.t,.05,self.pose,self.t)
        self.assertEqual(v,ZERO)

    def test_limit(self):
        self.pose = (9.9,0.,0.)
        self.assertEqual(self.fly()[1],ZERO)
