#!/usr/bin/env bash
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR/backend"
exec "$DIR/.venv/bin/uvicorn" app:app --host 127.0.0.1 --port 8765 --reload
