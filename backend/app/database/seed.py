import json

from .. import config
from ..services.auth import hash_pin
from . import db


def seed(force_sim_threshold: bool | None = None):
    sim = config.MODE == "simulation" if force_sim_threshold is None else force_sim_threshold
    cfg = json.loads((config.CONFIG_DIR / "devices.example.json").read_text(encoding="utf-8"))
    with db.tx() as conn:
        if conn.execute("SELECT COUNT(*) c FROM devices").fetchone()["c"] == 0:
            for i, d in enumerate(cfg["devices"]):
                if sim:
                    serial_cfg = {"parser": "sim", "delimiter": "\\r\\n"}
                else:  # 토니치 실측(2026-12-01) 기준 기본값. 장비별로 다르면 설정 화면에서 수정.
                    serial_cfg = {"baudrate": "2400", "bytesize": 8, "parity": "none", "stopbits": 1,
                                  "rtscts": False, "xonxoff": False, "delimiter": "\\r\\n", "parser": "tonichi"}
                conn.execute(
                    "INSERT INTO devices(id,model,capacity,unit,serial_config,review_threshold_pct,min_range,sort_order)"
                    " VALUES(?,?,?,?,?,?,?,?)",
                    (d["id"], d["model"], d["capacity"], d["unit"], json.dumps(serial_cfg),
                     config.SIM_REVIEW_THRESHOLD_PCT if sim else None,
                     str(float(d["capacity"]) * float(config.DEFAULT_MIN_RANGE_RATIO)).rstrip("0").rstrip("."), i))
        if conn.execute("SELECT COUNT(*) c FROM users").fetchone()["c"] == 0:
            users = [("관리자", "admin", hash_pin(config.ADMIN_PIN)), ("검토자", "reviewer", None),
                     ("작업자1", "operator", None), ("작업자2", "operator", None), ("작업자3", "operator", None)]
            conn.executemany("INSERT INTO users(name,role,pin_hash) VALUES(?,?,?)", users)
