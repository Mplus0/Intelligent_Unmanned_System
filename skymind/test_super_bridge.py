"""Unit tests for the warehouse Gazebo world and SUPER trajectory bridge."""
import math
from pathlib import Path
import unittest
from urllib.parse import unquote, urlparse
from xml.etree import ElementTree

from gazebo.flight import STOP, Z_MAX, Z_MIN
from gazebo.super_bridge import SuperFlight, sparse, track
from gazebo.trainer import world


class FakeBridge:
    def __init__(self, online=True):
        self.online = online
        self.ref = (0., 0, STOP, STOP)
        self.goals = []
        self.sent_calls = 0

    def status(self, now):
        return dict(online=self.online, streaming=now - self.ref[0] < .18,
                    commands=self.ref[1], goals=len(self.goals))

    def send(self, now, pose, velocity, target):
        self.sent_calls += 1
        if target is not None:
            self.goals.append((now, tuple(target)))
        return True


class WarehouseAndSuperTests(unittest.TestCase):
    def test_warehouse_sdf_and_bundled_meshes(self):
        root = ElementTree.fromstring(world())
        uris = [el.text for el in root.findall('.//mesh/uri') if el.text]
        self.assertGreaterEqual(len(uris), 5)
        names = {Path(unquote(urlparse(u).path)).name for u in uris}
        self.assertIn('yunque-M.dae', names)
        self.assertIn('aws_robomaker_warehouse_ShelfD_01_visual.DAE', names)
        self.assertIn('aws_robomaker_warehouse_ShelfE_01_visual.DAE', names)
        self.assertIn('aws_robomaker_warehouse_PalletJackB_01_visual.DAE', names)
        for u in uris:
            self.assertTrue(Path(unquote(urlparse(u).path)).is_file(), u)

    def test_sparse_preserves_corners_and_endpoints(self):
        # L-shaped dense path: (0,0,1.5) -> (2,0,1.5) -> (2,2,2.5)
        leg1 = [(i * .1, 0., 1.5) for i in range(21)]
        leg2 = [(2., i * .1, 1.5 + i * .05) for i in range(1, 21)]
        out = sparse(leg1 + leg2, spacing=1.)
        self.assertEqual(out[0], (0., 0., 1.5))
        self.assertEqual(out[-1], (2., 2., 2.5))
        # Corner at (2, 0, 1.5) must be preserved
        self.assertTrue(any(math.dist(p, (2., 0., 1.5)) < .15 for p in out))
        self.assertLess(len(out), 10)

    def test_track_rotation_and_limits(self):
        # Yaw = +90 deg: world +Y is body +X (forward)
        vx, vy, vz = track((0., 0., 1.5, math.pi / 2), (0., 5., 4.), (0., 1., 2.))
        self.assertAlmostEqual(vx, 1.65, places=3)
        self.assertAlmostEqual(vy, 0., places=3)
        self.assertAlmostEqual(vz, 1., places=3)

    def test_super_trace_3d_completion_and_terminal_trim(self):
        bridge = FakeBridge(online=True)
        ctrl = SuperFlight(bridge)
        now = 1.
        pose = [0., 0., .12, 0.]
        speed = 0.
        ctrl.observe(now, 'Missing', tuple(pose))
        ctrl.tick(now, .05, tuple(pose), now, speed)
        # Climb to 1.5 m
        now += .05
        ctrl.observe(now, 'TAKEOFF', tuple(pose))
        ctrl.tick(now, .05, tuple(pose), now, speed)
        pose[2] = 1.5
        for _ in range(12):
            now += .05
            ctrl.observe(now, 'Missing', tuple(pose))
            ctrl.tick(now, .05, tuple(pose), now, 0.)
        self.assertEqual(ctrl.phase, 'FLY')

        # 3D path climbing above old 3.0 m ceiling (up to 3.6 m, within Z_MAX=4.2)
        path = [[0., 0., 1.5], [1.5, 0., 2.5], [1.5, 1.5, 3.6]]
        now += .05
        ctrl.observe(now, {'path': path}, tuple(pose))
        self.assertEqual(ctrl.phase, 'TRACE')

        # Simulate SUPER publishing decelerating pos_cmd toward each issued goal,
        # stopping 6 cm short of the voxel-snapped target to test terminal trim.
        cmd_count = 0
        for _ in range(400):
            now += .05
            if bridge.goals:
                g = bridge.goals[-1][1]
                d = math.dist(pose[:3], g)
                if d > .06:
                    spd = min(1.1, 2.2 * d)
                    step = min(d - .05, spd * .05)
                    ref_p = tuple(p + (t - p) * step / d for p, t in zip(pose[:3], g))
                    ref_v = tuple((t - p) / d * spd for p, t in zip(pose[:3], g))
                    cmd_count += 1
                    bridge.ref = (now, cmd_count, ref_p, ref_v)
            ctrl.observe(now, 'Missing', tuple(pose))
            state, vel = ctrl.tick(now, .05, tuple(pose), now, speed)
            ctrl.velocity = vel
            pose[0] += vel[0] * .05
            pose[1] += vel[1] * .05
            pose[2] += vel[2] * .05
            speed = math.hypot(*vel)
            if state == 'TRACE DONE':
                break
        self.assertEqual(state, 'TRACE DONE')
        self.assertGreater(len(bridge.goals), 0)
        self.assertLess(math.dist(pose[:3], (1.5, 1.5, 3.6)), .08)
        self.assertTrue(Z_MIN <= pose[2] <= Z_MAX)

    def test_super_steering_and_pause_timeout_reset(self):
        bridge = FakeBridge(online=True)
        ctrl = SuperFlight(bridge)
        now = 1.
        pose = (0., 0., 1.5, 0.)
        ctrl.enter('FLY', now)
        # Arm palm then point forward (+Y)
        for _ in range(9):
            now += .05
            ctrl.observe(now, 'Open_Palm', pose)
            ctrl.tick(now, .05, pose, now, 0.)
        for _ in range(6):
            now += .05
            ctrl.observe(now, [0., 1.], pose)
            state, _ = ctrl.tick(now, .05, pose, now, 0.)
        self.assertEqual(state, 'STEERING')
        self.assertGreater(len(bridge.goals), 0)
        self.assertGreater(bridge.goals[-1][1][1], .5)

        # Simulate an old pos_cmd timestamp from 5 seconds earlier when a new leg starts:
        # must NOT immediately trigger SUPER TIMEOUT on the same tick.
        now += 5.
        ctrl.enter('FLY', now)
        bridge.ref = (now - 5., 1, (0., 0., 1.5), STOP)
        ctrl.observe(now, {'path': [[0., 0., 1.5], [1., 0., 1.5]]}, pose)
        state, _ = ctrl.tick(now, .05, pose, now, 0.)
        self.assertNotEqual(state, 'SUPER TIMEOUT')

        # After > 2s with still no fresh pos_cmd, must safely enter HOLD
        for _ in range(45):
            now += .05
            ctrl.observe(now, 'Missing', pose)
            state, vel = ctrl.tick(now, .05, pose, now, 0.)
            if state == 'SUPER TIMEOUT':
                break
        self.assertEqual(state, 'SUPER TIMEOUT')
        self.assertEqual(ctrl.phase, 'HOLD')
        self.assertEqual(vel, STOP)

    def test_super_offline_failsafe(self):
        bridge = FakeBridge(online=False)
        ctrl = SuperFlight(bridge)
        now = 1.
        pose = (0., 0., 1.5, 0.)
        ctrl.enter('FLY', now)
        ctrl.observe(now, {'path': [[0., 0., 1.5], [1., 0., 1.5]]}, pose)
        state, vel = ctrl.tick(now, .05, pose, now, 0.)
        self.assertEqual(state, 'SUPER OFFLINE')
        self.assertEqual(ctrl.phase, 'HOLD')
        self.assertEqual(vel, STOP)


if __name__ == '__main__':
    unittest.main()
