"""SQLite(WAL). 쓰기는 BEGIN IMMEDIATE 트랜잭션 + 프로세스 내 락으로 직렬화한다.
synchronous=FULL: 전원 차단 시에도 커밋된 원본 기록을 잃지 않도록 한다."""
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from .. import config
from .schema import SCHEMA

_lock = threading.RLock()
_path: Path = config.DB_PATH


def configure(path) -> None:
    global _path
    _path = Path(path)


def db_path() -> Path:
    return _path


def connect() -> sqlite3.Connection:
    _path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(_path, isolation_level=None, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=FULL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def tx():
    with _lock:
        conn = connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()


@contextmanager
def read():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


def init_db() -> None:
    with _lock:
        conn = connect()
        try:
            conn.executescript(SCHEMA)
            # 기존 DB 마이그레이션: 단위 표기 변경(lb/in→lbf·in, lb/ft→lbf·ft)
            conn.execute("UPDATE wrenches SET unit='lbf·in' WHERE unit='lb/in'")
            conn.execute("UPDATE wrenches SET unit='lbf·ft' WHERE unit='lb/ft'")
            # 기존 DB 마이그레이션(컬럼 추가)
            for table, col in (("wrenches", "prev_report_number"), ("wrenches", "min_scale"), ("wrenches", "resolution"), ("wrenches", "wrench_type"), ("wrenches", "wrench_style"), ("stages", "target_wrench")):
                cols = [r["name"] for r in conn.execute(f"PRAGMA table_info({table})")]
                if col not in cols:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} TEXT")
        finally:
            conn.close()
