"""Local simulation bridge. Stdout is reserved for camera client messages."""
import json
import math
import secrets
import select
import sys
import time
from control import Controller, Mock, Continuous, SmoothMock


class Super:
    def __init__(self):
        import rclpy
        from geometry_msgs.msg import PoseStamped
        from nav_msgs.msg import Odometry
        rclpy.init(args=[])
        self.ros, self.pose = rclpy, PoseStamped
        self.node = rclpy.create_node('skymind_sim')
        self.pub = self.node.create_publisher(PoseStamped, '/goal_pose', 1)
        self.odom = None
        self.node.create_subscription(Odometry, '/lidar_slam/odom', self.receive, 1)

    def receive(self, msg):
        self.odom = msg

    def read(self, now):
        self.ros.spin_once(self.node, timeout_sec=.01)
        msg = self.odom
        if msg is None:
            return (0,0,0), 0, False
        p, v = msg.pose.pose.position, msg.twist.twist.linear
        stamp = msg.header.stamp
        age = self.node.get_clock().now().nanoseconds - (stamp.sec*10**9 + stamp.nanosec)
        owners = self.node.get_publishers_info_by_topic('/lidar_slam/odom')
        planners = self.node.get_subscriptions_info_by_topic('/goal_pose')
        valid = (msg.header.frame_id == 'world' and 0 <= age < 500_000_000
                 and [x.node_name for x in owners] == ['perfect_tracking']
                 and [x.node_name for x in planners] == ['fsm_node']
                 and self.pub.get_subscription_count() == 1)
        return (p.x,p.y,p.z), math.hypot(v.x,v.y,v.z), valid

    def send(self, goal):
        msg = self.pose()
        msg.header.frame_id = 'world'
        msg.header.stamp = self.node.get_clock().now().to_msg()
        msg.pose.position.x, msg.pose.position.y, msg.pose.position.z = goal
        msg.pose.orientation.w = 1.
        self.pub.publish(msg)


    def stop(self):
        # SUPER ignores clicks < 0.1 m away. Request a nearby braking goal
        # along measured velocity, never assume that it was accepted.
        pos, speed, valid = self.read(time.monotonic())
        if not valid or not all(map(math.isfinite, (*pos,speed))):
            return
        v = self.odom.twist.twist.linear
        norm = math.hypot(v.x,v.y)
        if norm < .04:
            dx,dy = 0.,0.
        else:
            length = min(.5,max(.22,norm**2/8))
            dx,dy = length*v.x/norm,length*v.y/norm
        self.send((max(-10.,min(10.,pos[0]+dx)),max(-10.,min(10.,pos[1]+dy)),1.5))


def serve(sim, step=False):
    ctrl = Controller() if step else Continuous()
    state, pos = 'STARTING', (0,0,0)
    try:
        while True:
            token = secrets.token_hex(8)
            start = time.monotonic()
            print(json.dumps([token, state, pos, ctrl.goal]), flush=True)
            if not step and not select.select([sys.stdin],[],[],.35)[0]:
                if ctrl.active:
                    sim.stop()
                ctrl.halt('WAIT FOR LINK')
            line = sys.stdin.readline()
            if not line:
                return
            key, label = json.loads(line)
            now = time.monotonic()
            pos, speed, valid = sim.read(now)
            valid = valid and key == token and now-start < (.45 if step else .35)
            state, goal = ctrl.update(now, label, pos, speed, valid)
            if goal == 'STOP':
                sim.stop()
            elif goal:
                sim.send(goal)
    finally:
        if not step and ctrl.active:
            sim.stop()


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    backend = parser.add_mutually_exclusive_group(required=True)
    backend.add_argument('--mock', action='store_true')
    backend.add_argument('--super', action='store_true')
    parser.add_argument('--step', action='store_true')
    args = parser.parse_args()
    serve(Super() if args.super else Mock() if args.step else SmoothMock(), args.step)
