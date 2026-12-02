#!/usr/bin/env bash
# 실장비 모드 실행: 실제 기록 DB(data/real.db) 사용. 사용법: ./real.sh
ROOT="$(cd "$(dirname "$0")" && pwd)"
export TORQUE_MODE=serial
export TORQUE_DB="$ROOT/data/real.db"
exec "$ROOT/run.sh"
