"""시리얼 수신 → 원본 저장 → 상태 머신 검증/슬롯 기록 → DB 커밋 → WebSocket 푸시."""
import time
from decimal import Decimal

from ..calibration import machine
from ..calibration.units import convert, normalize_unit
from ..database import db
from ..serial_io.parser import get_parser
from .hub import hub


def handle_frame(device_id: str, raw: bytes, source: str = "serial", parser_name: str | None = None):
    event = None
    with db.tx() as conn:
        dev = conn.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
        if dev is None:
            return None
        import json
        cfg = json.loads(dev["serial_config"] or "{}")
        res = get_parser(parser_name or cfg.get("parser")).parse(raw)
        s = machine.active_session(conn, device_id)
        value = res.value
        unit = res.unit
        status = res.status
        if status == "ok" and unit and unit != dev["unit"]:
            value = convert(value, unit, dev["unit"])
        cur = conn.execute(
            "INSERT INTO raw_events(device_id,session_id,received_at,mono_ns,raw_hex,parsed_value,unit,parse_status,source)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            (device_id, s["id"] if s else None, machine.now(), time.monotonic_ns(), raw.hex(),
             str(value) if value is not None else None, unit, status if not res.detail else f"{status}:{res.detail}", source))
        rid = cur.lastrowid
        if status == "ok" and value is not None:
            event = machine.ingest(conn, device_id, rid, Decimal(value))
    hub.publish(device_id, event)
    return event
