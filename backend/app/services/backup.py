"""SQLite 온라인 백업 (sqlite3 backup API). 시작 시 + 주기적으로 실행."""
import sqlite3
import threading
import time
from datetime import datetime

from .. import config
from ..database import db


def backup_now(keep: int = 30) -> str:
    config.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    dst = config.BACKUP_DIR / f"torque_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
    src = db.connect()
    try:
        out = sqlite3.connect(dst)
        try:
            src.backup(out)
        finally:
            out.close()
    finally:
        src.close()
    files = sorted(config.BACKUP_DIR.glob("torque_*.db"))
    for old in files[:-keep]:
        old.unlink(missing_ok=True)
    return str(dst)


def start_periodic(interval_s: int = 6 * 3600):
    def loop():
        while True:
            time.sleep(interval_s)
            try:
                backup_now()
            except Exception as e:  # noqa
                print("backup failed:", e)
    threading.Thread(target=loop, daemon=True, name="backup").start()
