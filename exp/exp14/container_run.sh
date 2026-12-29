#!/usr/bin/env bash
set -eo pipefail
source /opt/ros/humble/setup.bash
cd /workspace/SUPER
[[ -x install/super_planner/lib/super_planner/fsm_node && -x install/perfect_drone_sim/lib/perfect_drone_sim/perfect_drone_node ]] || {
    echo '缺少 SUPER 构建产物，请先按 docker/README.md 编译工作空间' >&2
    exit 1
}
source install/setup.bash
export MPLBACKEND=Agg
exec python3 /workspace/exp/exp14/acceptance.py "$@"
