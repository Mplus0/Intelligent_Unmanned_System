#!/usr/bin/env python3
"""Real-map simulation and paired ROG-Map resolution acceptance (ROS 2 Humble)."""
import argparse
import csv
from datetime import datetime
import json
import math
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

import numpy as np
from scipy.spatial import cKDTree
import yaml

from pcd_tools import prepare, read_xyz, write_xyz

ROOT = Path('/workspace/SUPER')
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'tools'))
from analyze_flight import analyze


def save(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + '\n')


def stats(path, column):
    with path.open() as stream:
        rows = list(csv.DictReader(stream, skipinitialspace=True))
    values = np.array([float(r[column]) for r in rows]) * 1000
    if not len(values) or not np.isfinite(values).all() or (values < 0).any():
        raise ValueError(f'invalid/empty timing: {path}:{column}')
    return {'samples': len(values), 'mean_ms': float(values.mean()),
            'p95_ms': float(np.percentile(values, 95)), 'max_ms': float(values.max())}


def stop(process):
    if process.poll() is None:
        os.killpg(process.pid, signal.SIGINT)
        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=5)
            raise RuntimeError('node did not shut down gracefully; logs may be incomplete')


def fly(out, sim_config, planner_config, goals, args, tree):
    import rclpy
    from geometry_msgs.msg import PoseStamped
    from nav_msgs.msg import Odometry
    from sensor_msgs.msg import PointCloud2
    from sensor_msgs_py import point_cloud2
    from visualization_msgs.msg import MarkerArray
    from rclpy.qos import qos_profile_sensor_data
    from rclpy.executors import ExternalShutdownException

    out.mkdir()
    processes, handles, samples = [], [], []
    events = {'goals': goals, 'arrivals': [], 'arrival_rule': 'distance <= 0.35 m and speed <= 0.15 m/s for 1 s',
              'collision_scope': 'sampled odometry versus processed static PCD; not a complete collision proof'}
    latest = {}
    cloud = {'frames': 0}
    origins, map_snapshots = [], {}
    capture = {'open': True}
    log_sources = [ROOT / 'super_planner/log/time_consuming.csv',
                   ROOT / 'rog_map/log/rm_performance_log.csv', ROOT / 'rog_map/log/rm_info_log.csv']
    before = {p: p.stat().st_mtime_ns if p.exists() else None for p in log_sources}
    cmd_dir = ROOT / 'super_planner/log/cmd_logs'
    old_cmds = {p: p.stat().st_mtime_ns for p in cmd_dir.glob('*.csv')}
    rclpy.init()
    node = rclpy.create_node('exp14_recorder')
    pub = node.create_publisher(PoseStamped, '/goal_pose', 10)

    def odom(msg):
        p, v = msg.pose.pose.position, msg.twist.twist.linear
        position = [p.x, p.y, p.z]
        speed = math.sqrt(v.x*v.x + v.y*v.y + v.z*v.z)
        if not all(math.isfinite(x) for x in position + [speed]):
            raise ValueError('nonfinite odometry')
        latest.update(position=position, speed=speed, received=time.monotonic())
        samples.append([node.get_clock().now().nanoseconds * 1e-9, *position, speed])

    def cloud_cb(msg):
        if msg.width * msg.height and msg.header.frame_id == 'world':
            cloud['frames'] += 1

    def bounds_cb(msg):
        for marker in msg.markers:
            if marker.ns == 'Local Map Origin':
                p = marker.pose.position
                origins.append([p.x, p.y, p.z])

    def map_cb(msg, key):
        # Replace transient startup frames until the stationary warmup has finished.
        if capture['open'] and msg.width * msg.height:
            points = np.asarray(list(point_cloud2.read_points(msg, field_names=('x', 'y', 'z'), skip_nans=True)))
            if points.dtype.names:
                points = np.column_stack([points[a] for a in 'xyz'])
            if len(points):
                map_snapshots[key] = points.reshape(-1, 3)

    node.create_subscription(Odometry, '/lidar_slam/odom', odom, qos_profile_sensor_data)
    node.create_subscription(PointCloud2, '/cloud_registered', cloud_cb, qos_profile_sensor_data)
    node.create_subscription(MarkerArray, '/rog_map/map_bound', bounds_cb, 10)
    node.create_subscription(PointCloud2, '/rog_map/occ', lambda msg: map_cb(msg, 'occupied'), 10)
    node.create_subscription(PointCloud2, '/rog_map/inf_occ', lambda msg: map_cb(msg, 'inflated'), 10)
    status = False
    try:
        commands = [
            ('simulator', ['ros2', 'run', 'perfect_drone_sim', 'perfect_drone_node', '--ros-args', '-p',
                           'config_name:=' + os.path.relpath(sim_config, ROOT / 'mars_uav_sim/perfect_drone_sim/config')]),
            ('planner', ['ros2', 'run', 'super_planner', 'fsm_node', '--ros-args', '-p',
                         'config_name:=' + os.path.relpath(planner_config, ROOT / 'super_planner/config')])]
        if args.rviz or args.interactive:
            commands.append(('rviz', ['ros2', 'run', 'rviz2', 'rviz2', '-d',
                                      str(HERE / 'exp14.rviz')]))
        for name, cmd in commands:
            handle = (out / f'{name}.log').open('w')
            handles.append(handle)
            processes.append(subprocess.Popen(cmd, stdout=handle, stderr=subprocess.STDOUT, start_new_session=True))

        def spin():
            rclpy.spin_once(node, timeout_sec=.05)
            for (name, _), process in zip(commands, processes):
                if process.poll() is not None:
                    raise RuntimeError(f'{name} exited (code {process.returncode}); inspect {name}.log')

        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            spin()
            if latest and cloud['frames'] >= 5 and pub.get_subscription_count():
                break
        else:
            raise RuntimeError('startup timeout: need fresh odometry, world cloud and goal subscriber')
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            spin()
        capture['open'] = False
        events['occupancy_snapshot_rule'] = 'latest frame at initial pose after startup readiness plus 2 s stationary warmup'
        if args.interactive:
            print('真实地图就绪：在 RViz 用 2D Goal Pose 点击目标；Ctrl+C 结束并归档。', flush=True)
            while True:
                spin()
        for index, goal in enumerate(goals):
            msg = PoseStamped()
            msg.header.frame_id = 'world'
            msg.header.stamp = node.get_clock().now().to_msg()
            msg.pose.position.x, msg.pose.position.y, msg.pose.position.z = map(float, goal)
            msg.pose.orientation.w = 1.
            pub.publish(msg)
            sent, settled = time.monotonic(), None
            while time.monotonic() - sent < args.goal_timeout:
                spin()
                fresh = latest and time.monotonic() - latest['received'] < .5
                if fresh and math.dist(latest['position'], goal) <= .35 and latest['speed'] <= .15:
                    settled = settled or time.monotonic()
                    if time.monotonic() - settled >= 1:
                        events['arrivals'].append({'index': index + 1, 'position': latest['position'],
                                                   'seconds': time.monotonic() - sent})
                        print(f'{out.name}: goal {index + 1}/{len(goals)} arrived', flush=True)
                        break
                else:
                    settled = None
            else:
                raise RuntimeError(f'goal {index + 1} timeout: {latest}')
        status = True
    except (KeyboardInterrupt, ExternalShutdownException):
        events['error'] = 'interactive session ended' if args.interactive else 'interrupted'
    except Exception as exc:
        events['error'] = str(exc)
    finally:
        for process in reversed(processes):
            try:
                stop(process)
            except Exception as exc:
                events['shutdown_error'] = str(exc)
                status = False
        events['node_exit_codes_after_shutdown'] = {name: process.returncode for (name, _), process in zip(commands, processes)}
        for handle in handles:
            handle.close()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
        with (out / 'odometry.csv').open('w') as stream:
            writer = csv.writer(stream)
            writer.writerow(['time', 'x', 'y', 'z', 'speed'])
            writer.writerows(samples)
        if samples:
            points = np.asarray(samples)[:, 1:4]
            distances = tree.query(points)[0]
            events['min_sampled_clearance_m'] = float(distances.min())
            events['path_length_m'] = float(np.linalg.norm(np.diff(points, axis=0), axis=1).sum())
            events['sampled_clearance_passed'] = bool(distances.min() > .2)
            status = status and events['sampled_clearance_passed']
        events['world_cloud_frames'] = cloud['frames']
        events['local_map_distinct_origins'] = len({tuple(p) for p in origins})
        events['local_map_sliding_observed'] = events['local_map_distinct_origins'] > 1
        save(out / 'local_map_origins.json', origins)
        for key, points in map_snapshots.items():
            write_xyz(out / f'{key}_initial.pcd', points)
        events['occupancy_snapshots'] = {key: len(points) for key, points in map_snapshots.items()}
        status = status and events['local_map_sliding_observed'] and len(map_snapshots) == 2
        for source in log_sources:
            if source.exists() and source.stat().st_mtime_ns != before[source]:
                shutil.copy2(source, out / source.name)
        commands = [p for p in cmd_dir.glob('*.csv') if p not in old_cmds or p.stat().st_mtime_ns != old_cmds[p]]
        if len(commands) == 1:
            shutil.copy2(commands[0], out / 'command.csv')
        else:
            events['command_log_error'] = f'expected one fresh command CSV, got {len(commands)}'
            status = False
        try:
            events['map_update'] = stats(out / 'rm_performance_log.csv', 'Total')
            events['replan'] = stats(out / 'time_consuming.csv', 'TOTAL_REPLAN')
            command_summary, _, _ = analyze(out / 'command.csv', out / 'time_consuming.csv')
            save(out / 'command_summary.json', command_summary)
        except Exception as exc:
            events['log_validation_error'] = str(exc)
            status = False
        events['passed'] = bool(status and len(events['arrivals']) == len(goals) and samples and cloud['frames'])
        save(out / 'events.json', events)
    return events


def plot_map(out, xyz, groups):
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(9, 7))
    near = xyz[(xyz[:, 2] > .3) & (xyz[:, 2] < 3.5)]
    ax.scatter(near[:, 0], near[:, 1], s=.2, color='gray', label='PCD obstacles, z=0.3..3.5 m')
    for name in groups:
        path = np.loadtxt(out / name / 'odometry.csv', delimiter=',', skiprows=1, ndmin=2)
        if len(path):
            ax.plot(path[:, 1], path[:, 2], label=name)
    ax.set(xlabel='X (m)', ylabel='Y (m)', title='Real-map closed-loop simulation')
    ax.axis('equal')
    ax.legend()
    fig.tight_layout()
    fig.savefig(out / 'flight_xy.png', dpi=160)
    plt.close(fig)
    if groups and all('map_update' in g and 'replan' in g for g in groups.values()):
        fig, axes = plt.subplots(1, 2, figsize=(10, 4))
        for ax, metric, title in zip(axes, ['map_update', 'replan'], ['ROG-Map update', 'Total replanning']):
            ax.bar(list(groups), [g[metric]['mean_ms'] for g in groups.values()])
            ax.set(title=title, ylabel='Mean time (ms)')
            ax.tick_params(axis='x', labelrotation=10)
        fig.tight_layout()
        fig.savefig(out / 'timing_comparison.png', dpi=160)
        plt.close(fig)
    snapshots = [out / name / 'occupied_initial.pcd' for name in groups]
    if snapshots and all(p.exists() for p in snapshots):
        fig, axes = plt.subplots(1, len(snapshots), figsize=(6 * len(snapshots), 5), squeeze=False)
        for ax, path, name in zip(axes[0], snapshots, groups):
            points = read_xyz(path)
            points = points[(points[:, 2] > 1.) & (points[:, 2] < 2.)]
            ax.scatter(points[:, 0], points[:, 1], s=.8)
            ax.set(xlabel='X (m)', ylabel='Y (m)', title=name + ' occupancy, z=1..2 m', xlim=(-12, 12), ylim=(-12, 12))
            ax.set_aspect('equal')
        fig.tight_layout()
        fig.savefig(out / 'occupancy_comparison.png', dpi=160)
        plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=HERE.parent / 'exp13/runs/latest/scans.pcd')
    parser.add_argument('--goals', type=Path, default=HERE / 'goals.json')
    parser.add_argument('--leaf', type=float, default=.1)
    parser.add_argument('--crop', nargs=6, type=float, default=[-20, 30, -20, 20, -2, 8])
    parser.add_argument('--resolution', type=float, choices=[.1, .05])
    parser.add_argument('--goal-timeout', type=float, default=90)
    parser.add_argument('--rviz', action='store_true')
    parser.add_argument('--interactive', action='store_true')
    args = parser.parse_args()
    if not math.isfinite(args.goal_timeout) or args.goal_timeout <= 0:
        parser.error('goal-timeout must be finite and positive')
    out = HERE / 'runs' / datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    out.mkdir(parents=True)
    summary = {'passed': False, 'groups': {}}
    print(f'结果目录：{out}', flush=True)
    try:
        # Resolve latest once so another exp13 run cannot change input during this run.
        source = args.source.resolve(strict=True)
        metadata = prepare(source, out / 'map.pcd', args.leaf, args.crop)
        save(out / 'map.json', metadata)
        xyz = read_xyz(out / 'map.pcd')
        tree = cKDTree(xyz)
        goals = json.loads(args.goals.read_text())
        if not goals or any(not isinstance(g, list) or len(g) != 3 or
                            any(type(v) not in (int, float) or not math.isfinite(v) for v in g) for g in goals):
            raise ValueError('goals must be a nonempty JSON list of finite [x,y,z] coordinates')
        # Click mode fixes altitude; reject a misleading custom route with different heights.
        if any(g[2] != 1.5 for g in goals):
            raise ValueError('click scene uses fixed height 1.5 m; all goal z must equal 1.5')
        for g in [[0, 0, 1.5]] + goals:
            if not ((xyz.min(0) < g).all() and (np.asarray(g) < xyz.max(0)).all()):
                raise ValueError(f'pose outside processed map bounds: {g}')
            if tree.query(g)[0] <= .6:
                raise ValueError(f'pose has insufficient static PCD clearance (need >0.6 m): {g}')
        save(out / 'goals.json', goals)
        for directory in ['super_planner/log/cmd_logs', 'super_planner/log/replan_logs', 'rog_map/log']:
            (ROOT / directory).mkdir(parents=True, exist_ok=True)
        previous = out / 'previous_logs'
        previous.mkdir()
        for relative in ['super_planner/log/time_consuming.csv', 'rog_map/log/rm_performance_log.csv', 'rog_map/log/rm_info_log.csv']:
            path = ROOT / relative
            if path.exists():
                shutil.copy2(path, previous / path.name)
        for resolution in ([args.resolution] if args.resolution else ([.1] if args.interactive else [.1, .05])):
            name = f'resolution_{resolution:.2f}'
            sim = yaml.safe_load((ROOT / 'mars_uav_sim/perfect_drone_sim/config/click.yaml').read_text())
            sim['pcd_name'] = os.path.relpath(out / 'map.pcd', ROOT / 'mars_uav_sim/marsim_render/pcd')
            sim['init_position'] = {'x': 0, 'y': 0, 'z': 1.5}
            sim['depth_image_en'] = False
            planner = yaml.safe_load((ROOT / 'super_planner/config/click_smooth_ros2.yaml').read_text())
            planner['rog_map']['resolution'] = resolution
            # Keep physical inflation and every other setting fixed across A/B.
            sim_path, planner_path = out / f'{name}_simulator.yaml', out / f'{name}_planner.yaml'
            sim_path.write_text(yaml.safe_dump(sim))
            planner_path.write_text(yaml.safe_dump(planner))
            summary['groups'][name] = fly(out / name, sim_path, planner_path, goals, args, tree)
            if not summary['groups'][name]['passed']:
                break
        plot_map(out, xyz, summary['groups'])
        summary['map'] = metadata
        summary['passed'] = not args.interactive and all(g['passed'] for g in summary['groups'].values())
    except Exception as exc:
        summary['error'] = str(exc)
    save(out / 'summary.json', summary)
    latest = HERE / 'runs/latest'
    if latest.is_symlink():
        latest.unlink()
    if not latest.exists():
        latest.symlink_to(out.name, target_is_directory=True)
    if args.interactive:
        print('交互观察已归档；不自动判定为导航验收通过。', flush=True)
        return 0 if ('error' not in summary and summary['groups'] and
                     all(g.get('error') == 'interactive session ended' and 'shutdown_error' not in g
                         for g in summary['groups'].values())) else 1
    print('PASS：实验十四验收通过' if summary['passed'] else f'FAIL：请检查 {out}/summary.json', flush=True)
    return 0 if summary['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
