"""Simulation-only game rules and measured-feedback regression tests."""
import math
import unittest
from gazebo.snake import Snake, SnakeFlight, cardinal
from gazebo.flight import STOP


class TestSnake(unittest.TestCase):
    def test_cardinal(self):
        self.assertEqual(cardinal((.9,.1)),(1,0))
        self.assertEqual(cardinal((.1,-.9)),(0,-1))
        self.assertIsNone(cardinal((.7,.7)))
        self.assertIsNone(cardinal((float('nan'),0)))

    def test_wait_and_reverse(self):
        g=Snake((0,0))
        self.assertIsNone(g.next_cell())
        self.assertFalse(g.turn((-1,0)))
        self.assertTrue(g.turn((0,1)))
        self.assertEqual(g.next_cell(),(0,1))
        self.assertFalse(g.turn((0,-1)))

    def test_grow_only_once_and_food_not_on_body(self):
        g=Snake((0,0))
        g.food=(1,0)
        g.turn((1,0))
        self.assertEqual(g.next_cell(),(1,0))
        self.assertEqual(g.score,0)
        self.assertEqual(g.body[0],(0,0))
        self.assertTrue(g.arrive())
        self.assertFalse(g.arrive())
        self.assertEqual((g.score,len(g.body)),(1,4))
        self.assertNotIn(g.food,g.body)

    def test_wall(self):
        g=Snake((0,0))
        g.food=(0,-4)
        g.turn((1,0))
        for _ in range(4):
            self.assertIsNotNone(g.next_cell())
            g.arrive()
        self.assertIsNone(g.next_cell())
        self.assertEqual(g.status,'WALL')

    def test_self_and_vacated_tail(self):
        g=Snake((0,0))
        g.body=[(0,0),(0,1),(1,1),(1,0),(2,0)]
        g.direction=(0,-1)
        g.turn((1,0))
        self.assertIsNone(g.next_cell())
        self.assertEqual(g.status,'SELF')
        g=Snake((0,0))
        g.body=[(0,0),(0,1),(1,1),(1,0)]
        g.direction=(0,-1)
        g.food=(-4,-4)
        g.turn((1,0))
        self.assertEqual(g.next_cell(),(1,0))
        g.arrive()
        self.assertEqual(len(set(g.body)),len(g.body))

    def test_trace_body(self):
        trail=[(0,0),(0,-1),(0,-2),(0,-3),(0,-4),(1,-4),(2,-4),(3,-4),(4,-4)]
        game=Snake((4,-4),42,trail)
        self.assertEqual(game.body_source,'trace')
        self.assertEqual(game.world(game.body[0]),(4,-4))
        self.assertNotIn(game.food,game.body)
        for a,b in zip(game.body,game.body[1:]):
            self.assertEqual(sum(abs(x-y) for x,y in zip(a,b)),1)
        self.assertEqual(Snake((0,0),42,[(0,0),(1,0),(1,1),(0,1),(0,0)]).body_source,'default')

    def test_restart_near_world_bounds(self):
        for p in [(9.4,9.4),(-9.4,-9.4)]:
            g=Snake(p)
            self.assertEqual(g.world(g.body[0]),p)
            self.assertTrue(all(max(map(abs,g.world((x,y)))) <= 9.5+1e-9
                                for x in range(-4,5) for y in range(-4,5)))


class TestSnakeFeedback(unittest.TestCase):
    def setUp(self):
        self.f=SnakeFlight()
        self.t=0.
        self.p=(0.,0.,1.5,0.)
        self.speed=0.
        self.frame()
        self.frame('START_SNAKE')

    def frame(self, signal='Missing', integrate=True):
        self.t+=.05
        self.f.observe(self.t,signal,self.p)
        state,v=self.f.tick(self.t,.05,self.p,self.t,self.speed)
        if integrate:
            self.p=tuple(a+.05*b for a,b in zip(self.p,(*v,0.)))
            self.speed=math.hypot(*v)
        return state,v

    def test_no_score_until_pose_arrives(self):
        g=self.f.game
        self.assertEqual(g.status,'READY')
        g.food=(1,0)
        self.frame({'turn':[1,0]},False)
        for _ in range(10):
            self.frame(integrate=False)
        self.assertEqual(g.score,0)
        for _ in range(100):
            self.frame()
            if g.score: break
        self.assertEqual(g.score,1)
        self.assertAlmostEqual(self.p[0],g.cell,delta=.075)

    def test_loss_and_restart(self):
        self.frame({'turn':[1,0]})
        state,v=self.f.tick(self.t+.4,.05,self.p,self.t+.4,self.speed)
        self.assertEqual((state,v),('SNAKE INPUT LOST',STOP))
        self.speed=0.
        self.t+=.4
        self.frame()
        self.frame('START_SNAKE')
        self.assertEqual(self.f.game.status,'READY')
        self.assertEqual(self.f.game.score,0)

    def test_stop_and_land(self):
        self.frame({'turn':[1,0]})
        self.assertEqual(self.frame('STOP')[1],STOP)
        self.assertEqual(self.f.game.status,'STOPPED')
        self.assertLess(self.frame('LAND')[1][2],0.)

    def test_stale_odom(self):
        self.frame({'turn':[1,0]})
        self.assertEqual(self.f.tick(self.t,.05,self.p,self.t-.4,0.),
                         ('SNAKE ODOM LOST',STOP))

    def test_mission_absolute_path(self):
        self.frame('STOP')
        self.frame('TAKEOFF')
        for _ in range(12): self.frame()
        self.assertEqual(self.f.phase,'FLY')
        self.frame({'path':[[self.p[0],self.p[1]],[self.p[0]+.85,self.p[1]]]})
        for _ in range(150):
            self.frame()
            if self.f.message=='TRACE DONE': break
        self.assertEqual(self.f.message,'TRACE DONE')


if __name__=='__main__':
    unittest.main()
