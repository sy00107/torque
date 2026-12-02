"""가상 장비 8대. 실제 장비 없이 정상/실수/초과/연결 장애 시나리오를 재현한다. (SIMULATION 전용)"""
import asyncio
import random
from decimal import Decimal

from ..calibration.units import fmt
from ..database import db
from ..services import connections, ingest, snapshot
from .parser import LineFramer

_framers: dict[str, LineFramer] = {}
_auto: dict[str, asyncio.Task] = {}


def connect_all():
    with db.read() as conn:
        ids = [r["id"] for r in conn.execute("SELECT id FROM devices")]
    for i in ids:
        connections.set_connected(i, True, "가상 장비")


def _frame(device_id: str, value: Decimal, unit: str) -> bytes:
    return f"SIM,{device_id},{fmt(value)},{unit.replace('·', '.')}\r\n".encode()


def emit(device_id: str, value: Decimal | None = None, kind: str = "normal", split: bool = False):
    """kind: normal(다음 슬롯 목표 근처) | extra(마지막 목표값, 초과 유발) | bad(목표와 큰 차이) | dup(직전과 동일값)"""
    with db.read() as conn:
        snap = snapshot.device_snapshot(conn, device_id)
    unit = snap["device"]["unit"]
    if not connections.get(device_id)["connected"]:
        raise ValueError("장비가 연결되어 있지 않습니다.")
    if value is None:
        st = _target_stage(snap)
        if st is None:
            raise ValueError("진행 중인 세션이 없어 값을 생성할 수 없습니다. value 를 직접 지정하세요.")
        target = Decimal(st["target"])
        if kind == "bad":
            value = target * Decimal("1.6")
        elif kind == "dup" and snap["last_value"]:
            value = Decimal(snap["last_value"]["value"])
        else:
            jitter = Decimal(str(round(random.uniform(-0.004, 0.004), 4)))
            value = (target * (Decimal("0.988") + jitter)).quantize(Decimal("0.01"))
    frame = _frame(device_id, value, unit)
    fr = _framers.setdefault(device_id, LineFramer())
    chunks = [frame[: len(frame) // 2], frame[len(frame) // 2:]] if split else [frame]
    out = []
    for c in chunks:
        for f in fr.feed(c):
            out.append(ingest.handle_frame(device_id, f, source="sim", parser_name="sim"))
    return out


def _target_stage(snap):
    if not snap["session"]:
        return None
    stages = snap["stages"]
    return stages[snap["session"]["current_stage"]] if stages else None


async def _auto_loop(device_id: str, interval: float):
    try:
        while True:
            await asyncio.sleep(interval)
            from starlette.concurrency import run_in_threadpool
            snap = await run_in_threadpool(lambda: _snap(device_id))
            if not snap["session"] or snap["session"]["status"] != "MEASURING" or snap["current"] is None or snap["current"]["slot"] is None:
                continue
            if not snap["device"]["connected"]:
                continue
            await run_in_threadpool(lambda: emit(device_id))
    except asyncio.CancelledError:
        pass


def _snap(device_id):
    with db.read() as conn:
        return snapshot.device_snapshot(conn, device_id)


def set_auto(device_id: str, on: bool, interval: float = 2.0):
    t = _auto.pop(device_id, None)
    if t:
        t.cancel()
    if on:
        _auto[device_id] = asyncio.get_running_loop().create_task(_auto_loop(device_id, interval))
    return {"auto": on}


def auto_state() -> dict[str, bool]:
    return {k: not v.done() for k, v in _auto.items()}
