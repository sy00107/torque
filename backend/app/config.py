import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "config"
# simulation | serial
MODE = os.environ.get("TORQUE_MODE", "simulation")
DB_PATH = Path(os.environ.get("TORQUE_DB", ROOT / "data" / "torque.db"))
BACKUP_DIR = Path(os.environ.get("TORQUE_BACKUP_DIR", ROOT / "data" / "backups"))
ADMIN_PIN = os.environ.get("TORQUE_ADMIN_PIN", "0000")
REQUIRE_SEPARATE_APPROVER = os.environ.get("TORQUE_SEPARATE_APPROVER", "0") == "1"
# 측정기 유효 하한 경고 기본 비율(정격 대비). 매뉴얼 확인 전 임시 경고값이며 장비별로 수정 가능.
DEFAULT_MIN_RANGE_RATIO = "0.1"
SIM_REVIEW_THRESHOLD_PCT = "25"  # 시뮬레이션 데모용. 실운영 기본값은 미설정(None)
