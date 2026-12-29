#!/usr/bin/env python3
"""Full sequence acceptance and streaming map export, executed inside Humble."""
import argparse
import csv
import datetime
import json
import math
import os
from pathlib import Path
import shutil
import signal
import subprocess
import time

import numpy as np
import rclpy
from rclpy.node import Node
from nav_msgs.msg import Odometry, Path as RosPath
from sensor_msgs.msg import PointCloud2
import yaml

BASE = Path('/workspace/exp13')
BAG = Path('/workspace/datasets/outdoor_Mainbuilding_10hz_2020-12-24-16-38-00')
FAST = Path('/workspace/FAST_LIO')


class Recorder(Node):
    def __init__(self, output):
        super().__init__('exp13_acceptance')
        self.rows = []
        self.clouds = self.points = self.paths = 0
        self.frames = set()
        self.raw = (output / 'points.bin.partial').open('wb')
        self.subs = [self.create_subscription(Odometry, '/Odometry', self.odom, 200),
                     self.create_subscription(PointCloud2, '/cloud_registered', self.cloud, 50),
                     self.create_subscription(RosPath, '/path', self.path, 20)]

    def odom(self, msg):
        p, q = msg.pose.pose.position, msg.pose.pose.orientation
        self.rows.append([msg.header.stamp.sec + msg.header.stamp.nanosec / 1e9,
                          p.x, p.y, p.z, q.x, q.y, q.z, q.w])
        self.frames.add(msg.header.frame_id)

    def cloud(self, msg):
        self.frames.add(msg.header.frame_id)
        fields = {f.name: f for f in msg.fields}
        if not all(k in fields and fields[k].datatype == 7 for k in ('x', 'y', 'z')):
            raise RuntimeError('点云 XYZ 不是 FLOAT32')
        dtype = np.dtype({'names': ['x', 'y', 'z'],
                          'formats': [('>' if msg.is_bigendian else '<') + 'f4'] * 3,
                          'offsets': [fields[k].offset for k in ('x', 'y', 'z')],
                          'itemsize': msg.point_step})
        data = np.ndarray((msg.height, msg.width), dtype=dtype, buffer=msg.data,
                          strides=(msg.row_step, msg.point_step))
        xyz = np.stack([data[k].ravel() for k in ('x', 'y', 'z')], axis=1)
        xyz = np.asarray(xyz[np.isfinite(xyz).all(axis=1)], dtype='<f4')
        self.raw.write(xyz.tobytes())
        self.points += len(xyz)
        self.clouds += 1

    def path(self, msg):
        self.paths += bool(msg.poses)

    def save(self, output):
        self.raw.close()
        with (output / 'trajectory.tum').open('w') as f:
            f.write('# timestamp x y z qx qy qz qw\n')
            for row in self.rows:
                f.write(' '.join(f'{v:.9f}' for v in row) + '\n')
        with (output / 'scans.pcd').open('wb') as dst:
            dst.write(('# .PCD v0.7\nVERSION 0.7\nFIELDS x y z\nSIZE 4 4 4\n'
                       'TYPE F F F\nCOUNT 1 1 1\n'
                       f'WIDTH {self.points}\nHEIGHT 1\nVIEWPOINT 0 0 0 1 0 0 0\n'
                       f'POINTS {self.points}\nDATA binary\n').encode())
            with (output / 'points.bin.partial').open('rb') as src:
                shutil.copyfileobj(src, dst)
        (output / 'points.bin.partial').unlink()


def stop(proc):
    if proc is None or proc.poll() is not None:
        return
    os.killpg(proc.pid, signal.SIGINT)
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()
        raise RuntimeError('子进程未能正常退出，已终止；本次不计为验收通过')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--rviz', action='store_true', help='回放时打开 RViz')
    parser.add_argument('--rate', type=float, default=1.0)
    args = parser.parse_args()
    if not math.isfinite(args.rate) or args.rate <= 0:
        parser.error('--rate 必须为正有限数')
    output = BASE / 'runs' / datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    output.mkdir(parents=True)
    print(f'验收结果目录：{output}', flush=True)
    cfg = yaml.safe_load((FAST / 'config/avia.yaml').read_text())
    params = cfg['/**']['ros__parameters']
    params['publish']['path_en'] = True
    params['publish']['dense_publish_en'] = False
    params['pcd_save']['pcd_save_en'] = False  # External recorder avoids disabled upstream cache.
    params['runtime_pos_log_enable'] = True
    config = output / 'avia_exp13.yaml'
    config.write_text(yaml.safe_dump(cfg))
    source = json.loads((BAG / 'conversion.json').read_text())
    expected = source['topics']['/livox/lidar']['messages']
    duration = source['duration_seconds']
    timing = FAST / 'Log/fast_lio_time_log.csv'
    if timing.exists():
        shutil.move(str(timing), str(output / 'previous_fast_lio_time_log.csv'))
    rclpy.init()
    node = Recorder(output)
    mapping = player = rviz = None
    handles = []
    error = None
    def launch(cmd, name):
        log = (output / name).open('w')
        handles.append(log)
        return subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, start_new_session=True)
    try:
        mapping = launch([str(FAST / 'install/fast_lio/lib/fast_lio/fastlio_mapping'),
                          '--ros-args', '--params-file', str(config)], 'mapping.log')
        deadline = time.monotonic() + 30
        while node.count_publishers('/Odometry') < 1 or node.count_subscribers('/livox/lidar') < 1:
            if mapping.poll() is not None:
                raise RuntimeError('FAST-LIO 启动失败，请查看 mapping.log')
            if time.monotonic() > deadline:
                raise RuntimeError('等待 FAST-LIO 话题超时')
            rclpy.spin_once(node, timeout_sec=0.2)
        if args.rviz:
            rviz = launch(['rviz2', '-d', str(BASE / 'exp13.rviz')], 'rviz.log')
        player = launch(['ros2', 'bag', 'play', str(BAG), '--rate', str(args.rate),
                         '--delay', '3', '--read-ahead-queue-size', '2000'], 'playback.log')
        deadline = time.monotonic() + duration / args.rate + 90
        next_print = time.monotonic()
        while player.poll() is None:
            if mapping.poll() is not None:
                raise RuntimeError('FAST-LIO 在回放中退出')
            if rviz is not None and rviz.poll() is not None:
                raise RuntimeError('RViz 提前退出，请查看 rviz.log 或使用无图形模式')
            if time.monotonic() > deadline:
                raise RuntimeError('数据回放超时')
            rclpy.spin_once(node, timeout_sec=0.1)
            if time.monotonic() >= next_print:
                print(f'已收到定位 {len(node.rows)}/{expected} 帧，点云 {node.clouds} 帧，'
                      f'地图累计 {node.points:,} 点', flush=True)
                next_print = time.monotonic() + 15
        if player.returncode != 0:
            raise RuntimeError(f'回放失败，退出码 {player.returncode}')
        drain_until = time.monotonic() + 5
        while time.monotonic() < drain_until:
            rclpy.spin_once(node, timeout_sec=0.1)
    except (Exception, KeyboardInterrupt) as exc:
        error = f'{type(exc).__name__}: {exc}'
    finally:
        # Keep RViz's accumulated clouds available after playback and map export.
        for proc in (player, mapping):
            try:
                stop(proc)
            except Exception as exc:
                error = error or str(exc)
        node.save(output)
        node.destroy_node()
        rclpy.shutdown()
        for handle in handles:
            handle.close()
        if error is not None:
            stop(rviz)
    mean_ms = None
    if timing.exists():
        shutil.copy2(timing, output / 'processing_time.csv')
        with timing.open() as f:
            times = [float(row[1]) * 1000 for row in list(csv.reader(f))[1:]]
        if times:
            mean_ms = float(np.mean(times))
    rows = np.array(node.rows)
    span = float(rows[-1, 0] - rows[0, 0]) if len(rows) > 1 else 0
    finite = bool(len(rows) and np.isfinite(rows).all())
    checks = {
        'processes_completed': error is None and mapping is not None and mapping.returncode == 0,
        'odometry_coverage_at_least_90_percent': len(rows) >= expected * 0.9,
        'time_coverage_at_least_90_percent': span >= duration * 0.9,
        'odometry_finite_and_time_increasing': finite and bool(np.all(np.diff(rows[:, 0]) > 0)),
        'cloud_coverage_at_least_90_percent': node.clouds >= expected * 0.9,
        'world_frame_correct': node.frames == {'camera_init'},
        'path_published': node.paths > 0,
        'pcd_has_points': node.points > 10000,
        'processing_mean_under_100ms': mean_ms is not None and math.isfinite(mean_ms) and mean_ms < 100,
    }
    report = {
        'passed': all(checks.values()), 'checks': checks, 'error': error,
        'input_lidar_frames': expected, 'odometry_frames': len(rows),
        'odometry_span_seconds': span, 'odometry_hz': (len(rows) - 1) / span if span else 0,
        'cloud_frames': node.clouds, 'pcd_points': node.points,
        'pcd_bytes': (output / 'scans.pcd').stat().st_size,
        'processing_mean_ms': mean_ms, 'playback_rate': args.rate,
        'trajectory_length_m': float(np.linalg.norm(np.diff(rows[:, 1:4], axis=0), axis=1).sum()) if finite else None,
        'endpoint_displacement_m': float(np.linalg.norm(rows[-1, 1:4] - rows[0, 1:4])) if finite else None,
        'accuracy_note': '无真值；端点距离仅作记录，未确认闭环时不能视为漂移或定位精度。',
    }
    (output / 'summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    if finite and len(rows) > 1:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(8, 6))
        ax.plot(rows[:, 1], rows[:, 2], linewidth=1)
        ax.scatter(rows[0, 1], rows[0, 2], label='Start', color='green')
        ax.scatter(rows[-1, 1], rows[-1, 2], label='End', color='red')
        ax.set(xlabel='X (m)', ylabel='Y (m)', title='FAST-LIO2 Mainbuilding trajectory')
        ax.axis('equal')
        ax.grid(True, alpha=0.3)
        ax.legend()
        fig.tight_layout()
        fig.savefig(output / 'trajectory.png', dpi=160)
        plt.close(fig)
        with (output / 'scans.pcd').open('rb') as f:
            while f.readline().strip() != b'DATA binary':
                pass
            offset = f.tell()
        if node.points:
            points = np.memmap(output / 'scans.pcd', mode='r', offset=offset,
                               dtype='<f4', shape=(node.points, 3))
            sample = points[::max(1, node.points // 200000)]
            fig, ax = plt.subplots(figsize=(9, 7))
            artist = ax.scatter(sample[:, 0], sample[:, 1], c=sample[:, 2], s=0.2,
                                cmap='viridis', rasterized=True)
            ax.plot(rows[:, 1], rows[:, 2], color='red', linewidth=0.8, label='Trajectory')
            ax.set(xlabel='X (m)', ylabel='Y (m)', title='Accumulated registered point cloud')
            ax.axis('equal')
            ax.legend()
            fig.colorbar(artist, ax=ax, label='Z (m)')
            fig.tight_layout()
            fig.savefig(output / 'map_xy.png', dpi=160)
            plt.close(fig)
    latest = BASE / 'runs/latest'
    if latest.is_symlink():
        latest.unlink()
    latest.symlink_to(output.name)
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    print('PASS：实验十三验收通过' if report['passed'] else 'FAIL：实验十三验收未通过', flush=True)
    if rviz is not None and rviz.poll() is None:
        print('回放与保存已完成，RViz 保持打开。可旋转、缩放查看地图；关闭窗口或按 Ctrl+C 退出。', flush=True)
        signal.signal(signal.SIGINT, signal.default_int_handler)
        try:
            rviz.wait()
        except KeyboardInterrupt:
            stop(rviz)
    raise SystemExit(0 if report['passed'] else 1)


if __name__ == '__main__':
    main()
