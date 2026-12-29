#!/bin/bash
set -eu
cd "$(dirname "$0")"
python3 -m venv .venv
.venv/bin/python -m pip install -U pip
.venv/bin/python -m pip install -r requirements.txt
mkdir -p .models
if [ -f .models/gesture.task ] && echo "97952348cf6a6a4915c2ea1496b4b37ebabc50cbbf80571435643c455f2b0482  .models/gesture.task" | shasum -a 256 -c -; then
    exit 0
fi
curl --retry 3 -fLsS https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task -o .models/gesture.task.tmp
echo '97952348cf6a6a4915c2ea1496b4b37ebabc50cbbf80571435643c455f2b0482  .models/gesture.task.tmp' | shasum -a 256 -c -
mv .models/gesture.task.tmp .models/gesture.task
