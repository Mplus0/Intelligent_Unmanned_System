#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
source /opt/ros/jazzy/setup.bash
export GZ_PARTITION="${GZ_PARTITION:-skymind_local}"
mkdir -p .cache
python3 -m gazebo.trainer > .cache/warehouse.sdf
exec gz sim -r "$PWD/.cache/warehouse.sdf"
