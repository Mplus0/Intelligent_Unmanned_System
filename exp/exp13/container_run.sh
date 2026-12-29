#!/usr/bin/env bash
set -eo pipefail
source /opt/livox_ws/install/setup.bash
cd /workspace/FAST_LIO
if [[ ! -x install/fast_lio/lib/fast_lio/fastlio_mapping || "${EXP13_REBUILD:-0}" == 1 ]]; then
    CMAKE_BUILD_PARALLEL_LEVEL=2 MAKEFLAGS=-j2 colcon build --symlink-install \
        --base-paths . --executor sequential
fi
source install/setup.bash
exec python3 /workspace/exp13/acceptance.py "$@"
