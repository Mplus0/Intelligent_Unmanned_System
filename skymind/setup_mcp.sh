#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
PYTHON=${PYTHON:-python3}
"$PYTHON" -c 'import sys; assert sys.version_info >= (3,10), "MCP requires Python >=3.10"'
"$PYTHON" -m venv .venv-mcp
.venv-mcp/bin/python -m pip install -r requirements-mcp.txt -r requirements.txt
# Reuse existing downloaded gesture model; only fetch it if absent.
mkdir -p .models
if [ ! -f .models/gesture.task ]; then
    curl --retry 3 -fLsS https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task -o .models/gesture.task.tmp
    echo '97952348cf6a6a4915c2ea1496b4b37ebabc50cbbf80571435643c455f2b0482  .models/gesture.task.tmp' | shasum -a 256 -c -
    mv .models/gesture.task.tmp .models/gesture.task
fi
