#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

: "${DISPLAY:?请在 Ubuntu 本机桌面终端运行}"
command -v xauth >/dev/null || {
    echo "缺少 xauth，请先执行 sudo apt install xauth" >&2
    exit 1
}

export SUPER_UID="$(id -u)"
export SUPER_GID="$(id -g)"
export SUPER_XAUTH="$(mktemp)"
trap 'rm -f -- "$SUPER_XAUTH"' EXIT

xauth nlist "$DISPLAY" \
    | sed 's/^..../ffff/' \
    | xauth -f "$SUPER_XAUTH" nmerge -

if [[ ! -s "$SUPER_XAUTH" ]]; then
    echo "未取得当前桌面会话的 X11 授权。" >&2
    exit 1
fi

docker compose run --build --rm --name super super
