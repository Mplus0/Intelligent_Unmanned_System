#!/usr/bin/env bash
# Run from any directory on the host. Runtime data stays outside git.
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
NAME=outdoor_Mainbuilding_10hz_2020-12-24-16-38-00
mkdir -p "$ROOT/datasets"
exec 9>"$ROOT/datasets/.exp13.lock"
flock -n 9 || { echo '另一个实验十三任务正在运行，请等待其完成。' >&2; exit 1; }
if [[ -f "$ROOT/exp/$NAME.bag" && ! -e "$ROOT/datasets/$NAME.bag" ]]; then
    mv -- "$ROOT/exp/$NAME.bag" "$ROOT/datasets/$NAME.bag"
fi
[[ -f "$ROOT/datasets/$NAME.bag" ]] || { echo "缺少 $ROOT/datasets/$NAME.bag" >&2; exit 1; }
if ! "$ROOT/datasets/.venv/bin/python" -c 'import rosbags.rosbag2' 2>/dev/null; then
    python3 -m venv "$ROOT/datasets/.venv"
    "$ROOT/datasets/.venv/bin/pip" install -r "$ROOT/exp/exp13/requirements.txt"
fi
"$ROOT/datasets/.venv/bin/python" "$ROOT/exp/exp13/convert_bag.py" \
    "$ROOT/datasets/$NAME.bag" "$ROOT/datasets/$NAME"
EXTRA=()
AUTH=''
cleanup() { [[ -z "$AUTH" ]] || rm -f -- "$AUTH"; }
trap cleanup EXIT
if [[ " ${*} " == *' --rviz '* ]]; then
    : "${DISPLAY:?--rviz 需要本机桌面的 DISPLAY}"
    AUTH="$(mktemp)"
    xauth nlist "$DISPLAY" | sed 's/^..../ffff/' | xauth -f "$AUTH" nmerge -
    [[ -s "$AUTH" ]] || { echo '未取得 X11 授权' >&2; exit 1; }
    EXTRA=(-e "DISPLAY=$DISPLAY" -e XAUTHORITY=/tmp/exp13.xauth \
        -e QT_X11_NO_MITSHM=1 -e LIBGL_ALWAYS_SOFTWARE=1 \
        -v /tmp/.X11-unix:/tmp/.X11-unix:ro -v "$AUTH:/tmp/exp13.xauth:ro")
fi
docker run --rm --init --ipc=host --user "$(id -u):$(id -g)" \
    -e ROS_DOMAIN_ID=113 -e ROS_LOCALHOST_ONLY=1 \
    -v "$ROOT/FAST_LIO:/workspace/FAST_LIO" \
    -v "$ROOT/exp/exp13:/workspace/exp13" \
    -v "$ROOT/datasets:/workspace/datasets" \
    "${EXTRA[@]}" super-humble:lab10 bash /workspace/exp13/container_run.sh "$@"
