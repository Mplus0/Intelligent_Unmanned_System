#!/usr/bin/env bash
# Interpreter shim: start Gazebo headless in the named container first.
set -eu
exec docker exec -i -w /sim "${SKYMIND_GZ_CONTAINER:-skymind-gz}" python3 "$@"
