#!/bin/bash
# myFoam launcher for Linux / inside WSL
PORT=${1:-8642}
HERE="$(cd "$(dirname "$0")" && pwd)"
exec python3 "$HERE/server/app.py" --port "$PORT"
