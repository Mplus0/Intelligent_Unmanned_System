#!/usr/bin/env python3
"""Run a repeatable simulated click sequence inside a sourced SUPER ROS 2 workspace.

Does not change planner configuration. Use separate runs with the desired A/B YAML.
Only use with perfect_drone_sim: this script starts click_demo and publishes goals.
"""

import argparse
import json
import math
from pathlib import Path
import signal
import subprocess
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path, help='New output directory')
    parser.add_argument('--goals', required=True, type=Path, help='JSON list of [x,y,z], all yaw=0')
    parser.add_argument('--goal-timeout', type=float, default=90)
    args = parser.parse_args()
    goals = json.loads(args.goals.read_text())
    if not goals or any(not isinstance(g, list) or len(g) != 3 or
                        any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in g) for g in goals):
        parser.error('goals must be a nonempty list of finite [x,y,z] coordinates')
    if args.goal_timeout <= 0:
        parser.error('goal-timeout must be positive')
    import rclpy
    from geometry_msgs.msg import PoseStamped
    from nav_msgs.msg import Odometry

    args.out.mkdir(parents=True, exist_ok=False)
    events = {'goals': goals, 'arrival_rule': 'distance <= 0.35 m and odometry speed <= 0.15 m/s for 1 s',
              'arrivals': [], 'collision_checked': False}
    rclpy.init()
    node = rclpy.create_node('exp11_sequence_recorder')
    pub = node.create_publisher(PoseStamped, '/goal_pose', 10)
    latest = {}

    def on_odom(msg):
        p, v = msg.pose.pose.position, msg.twist.twist.linear
        latest.update(position=[p.x, p.y, p.z], speed=math.sqrt(v.x*v.x + v.y*v.y + v.z*v.z), received=time.monotonic())

    sub = node.create_subscription(Odometry, '/lidar_slam/odom', on_odom, 10)
    started = time.monotonic()
    process = None
    status = 1
    try:
        with (args.out / 'terminal.txt').open('w') as terminal:
            process = subprocess.Popen(['ros2', 'launch', 'mission_planner', 'click_demo.launch.py'], stdout=terminal, stderr=subprocess.STDOUT)
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                rclpy.spin_once(node, timeout_sec=.1)
                if latest and pub.get_subscription_count() > 0:
                    break
                if process.poll() is not None:
                    raise RuntimeError('launch exited before startup completed')
            else:
                raise RuntimeError('no odometry or goal subscriber within 45 s')
            for index, goal in enumerate(goals):
                msg = PoseStamped()
                msg.header.frame_id = 'world'
                msg.header.stamp = node.get_clock().now().to_msg()
                msg.pose.position.x, msg.pose.position.y, msg.pose.position.z = map(float, goal)
                msg.pose.orientation.w = 1.0
                pub.publish(msg)
                sent = time.monotonic()
                settled_since = None
                while time.monotonic() - sent < args.goal_timeout:
                    rclpy.spin_once(node, timeout_sec=.05)
                    if process.poll() is not None:
                        raise RuntimeError('launch exited during flight')
                    fresh = latest and time.monotonic() - latest['received'] < .5
                    distance = math.dist(latest['position'], goal) if fresh else math.inf
                    if distance <= .35 and latest['speed'] <= .15:
                        settled_since = settled_since or time.monotonic()
                        if time.monotonic() - settled_since >= 1:
                            events['arrivals'].append({'index': index + 1, 'goal': goal, 'position': latest['position'],
                                                       'speed_m_s': latest['speed'], 'seconds_after_goal': time.monotonic() - sent})
                            print(f'Goal {index + 1} arrived: {latest["position"]}', flush=True)
                            break
                    else:
                        settled_since = None
                else:
                    raise RuntimeError(f'goal {index + 1} timeout; last odometry: {latest}')
            status = 0
            events['result'] = 'all goals reached by odometry rule'
    except Exception as exc:
        events['result'] = str(exc)
        print(events['result'], flush=True)
    finally:
        if process and process.poll() is None:
            process.send_signal(signal.SIGINT)
            try:
                process.wait(timeout=25)
            except subprocess.TimeoutExpired:
                events['shutdown_error'] = 'launch did not exit within 25 s; inspect remaining processes before another run'
                status = 1
        events['elapsed_including_startup_shutdown_s'] = time.monotonic() - started
        (args.out / 'events.json').write_text(json.dumps(events, indent=2) + '\n')
        node.destroy_subscription(sub)
        node.destroy_node()
        rclpy.shutdown()
    return status


if __name__ == '__main__':
    raise SystemExit(main())
