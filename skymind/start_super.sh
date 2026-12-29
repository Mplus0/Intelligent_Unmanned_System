#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if ! docker inspect -f '{{.State.Running}}' super 2>/dev/null | grep -qx true; then
    docker run --rm -d --name super -u rosdev -w /workspace/SUPER \
        -v "$PWD/../SUPER:/workspace/SUPER:ro" super-humble:lab10 sleep infinity
fi
# Keep the compiled planner and its packaged configs unchanged.
sed -e 's/click_height: 1.5/click_height: -10.0/' -e 's/virtual_ceil_height: 3.5/virtual_ceil_height: 6.0/' \
    -e 's/virtual_ground_height: -0.1/virtual_ground_height: -1.0/' \
    -e 's/max_vel: 5.0/max_vel: 1.35/' -e 's/max_acc: 5.0/max_acc: 4.0/' \
    -e "s/min_acc_thr: 6.0/min_acc_thr: 2.0/" -e "s/goal_yaw_en: true/goal_yaw_en: false/" -e "s/click_yaw_en: true/click_yaw_en: false/" \
    -e 's/visualization_en: true/visualization_en: false/' -e '/^  visualization:/,+1s/enable: true/enable: false/' \
    ../SUPER/super_planner/config/click_smooth_ros2.yaml | docker exec -i super sh -c 'cat >/tmp/skymind_warehouse.yaml'
exec docker exec -i super bash -c 'source /opt/ros/humble/setup.bash && source /workspace/SUPER/install/setup.bash &&
    exec /workspace/SUPER/install/super_planner/lib/super_planner/fsm_node --ros-args -p config_name:=../../../../tmp/skymind_warehouse.yaml'
