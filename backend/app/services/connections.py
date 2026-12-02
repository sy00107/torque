"""장비 연결 상태(메모리). 연결 장애 시 활성 세션을 자동 일시정지한다."""
import threading

from ..calibration import machine
from ..database import db
from .hub import hub

_lock = threading.Lock()
_state: dict[str, dict] = {}


def get(device_id: str) -> dict:
    with _lock:
        return dict(_state.get(device_id, {"connected": False, "detail": "미연결"}))


def all_states() -> dict:
    with _lock:
        return {k: dict(v) for k, v in _state.items()}


def set_connected(device_id: str, connected: bool, detail: str = ""):
    with _lock:
        prev = _state.get(device_id, {}).get("connected")
        _state[device_id] = {"connected": connected, "detail": detail}
    event = None
    if prev is not connected:
        if not connected:
            with db.tx() as conn:
                s = machine.active_session(conn, device_id)
                if s and s["status"] in ("MEASURING", "STAGE_REVIEW", "FINAL_REVIEW"):
                    machine.pause(conn, s["id"], None, reason=f"연결 장애: {detail}", system=True)
                    event = {"kind": "paused", "system": True, "session_id": s["id"]}
        else:
            event = {"kind": "reconnected"}
    hub.publish(device_id, event)
