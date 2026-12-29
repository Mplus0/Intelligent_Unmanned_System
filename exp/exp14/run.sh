#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
if [[ " ${*} " == *' --help '* ]]; then
    echo '用法: bash exp/exp14/run.sh [--rviz] [--interactive] [--resolution 0.1|0.05] [--source /workspace/.../scans.pcd] [--goals /workspace/.../goals.json] [--goal-timeout 90]'
    echo '默认自动执行 0.10/0.05 m 两组；需要本机 DISPLAY 和 xauth（仿真 LiDAR 使用 OpenGL）。'
    exit 0
fi
: "${DISPLAY:?需要桌面 DISPLAY，仿真 LiDAR 即使不打开 RViz 也需要 OpenGL/X11}"
command -v docker >/dev/null
command -v xauth >/dev/null
mkdir -p "$ROOT/exp/exp14/runs"
exec 9>"$ROOT/exp/exp14/runs/.lock"
flock -n 9 || { echo '另一个实验十四任务正在运行' >&2; exit 1; }
# Shared planner/map logs must not be concurrently written by another simulator.
AUTH="$(mktemp)"
trap 'rm -f -- "$AUTH"' EXIT
xauth nlist "$DISPLAY" | sed 's/^..../ffff/' | xauth -f "$AUTH" nmerge -
[[ -s "$AUTH" ]] || { echo '未取得 X11 授权' >&2; exit 1; }
docker run --rm --init --ipc=host --user "$(id -u):$(id -g)" \
    -e ROS_DOMAIN_ID=114 -e ROS_LOCALHOST_ONLY=1 \
    -e "DISPLAY=$DISPLAY" -e XAUTHORITY=/tmp/exp14.xauth \
    -e QT_X11_NO_MITSHM=1 -e LIBGL_ALWAYS_SOFTWARE=1 \
    -v /tmp/.X11-unix:/tmp/.X11-unix:ro -v "$AUTH:/tmp/exp14.xauth:ro" \
    -v "$ROOT/SUPER:/workspace/SUPER" \
    -v "$ROOT/exp:/workspace/exp" -v "$ROOT/datasets:/workspace/datasets:ro" \
    super-humble:lab10 bash /workspace/exp/exp14/container_run.sh "$@"
