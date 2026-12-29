#!/usr/bin/env python3
"""Convert indexed ROS1 Livox data to Humble rosbag2 v8, without editing CDR bytes."""
import argparse
import json
import os
from pathlib import Path

from rosbags.rosbag1 import Reader
from rosbags.rosbag2 import Writer
from rosbags.typesys import Stores, get_typestore, get_types_from_msg


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    source, dest = args.source, args.destination
    signature = {'source': source.name, 'bytes': source.stat().st_size,
                 'mtime_ns': source.stat().st_mtime_ns, 'converter': 1}
    marker = dest / 'conversion.json'
    if marker.exists() and json.loads(marker.read_text())['source_signature'] == signature:
        print(f'复用已转换数据：{dest}')
        return
    if dest.exists():
        raise RuntimeError(f'{dest} 已存在但未通过转换缓存检查；请更换目录或人工检查。')
    temp = dest.with_name(dest.name + '.partial')
    if temp.exists():
        raise RuntimeError(f'发现未完成转换 {temp}，请检查后删除该目录再重试。')
    store = get_typestore(Stores.ROS2_HUMBLE)
    target = get_typestore(Stores.ROS2_HUMBLE)
    with Reader(source) as reader:
        for conn in reader.connections:
            definitions = get_types_from_msg(conn.msgdef.data, conn.msgtype)
            definitions.pop('std_msgs/msg/Header', None)
            store.register(definitions)
            definitions = get_types_from_msg(
                conn.msgdef.data.replace('livox_ros_driver/', 'livox_ros_driver2/'),
                conn.msgtype.replace('livox_ros_driver/', 'livox_ros_driver2/'))
            definitions.pop('std_msgs/msg/Header', None)
            target.register(definitions)
        topics = {c.topic: {'type': c.msgtype, 'messages': c.msgcount}
                  for c in reader.connections}
        if set(topics) != {'/livox/lidar', '/livox/imu'}:
            raise RuntimeError(f'本实验要求 Livox 点云与 IMU 两路数据，实际为 {topics}')
        with Writer(temp, version=8) as writer:
            mapping = {c.id: writer.add_connection(
                c.topic, c.msgtype.replace('livox_ros_driver/', 'livox_ros_driver2/'),
                typestore=target) for c in reader.connections}
            for conn, stamp, raw in reader.messages():
                writer.write(mapping[conn.id], stamp, store.ros1_to_cdr(raw, conn.msgtype))
        # v8 metadata is directly supported by Humble. Preserve all data and timestamps.
        report = {'source_signature': signature, 'topics': topics,
                  'duration_seconds': reader.duration / 1e9}
        (temp / 'conversion.json').write_text(json.dumps(report, indent=2) + '\n')
    os.rename(temp, dest)
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
