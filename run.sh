#!/usr/bin/env bash
# 백엔드(+빌드된 프론트) 실행. 기본: 시뮬레이션 모드. 실장비: TORQUE_MODE=serial ./run.sh
cd "$(dirname "$0")/backend" && exec ../.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
