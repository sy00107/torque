"""장비 패널/상세 화면용 서버 스냅샷. 재접속 시 이 값으로 복구한다."""
from . import connections


def device_snapshot(conn, device_id: str) -> dict:
    d = conn.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
    cs = connections.get(device_id)
    out = {
        "device": {"id": d["id"], "model": d["model"], "capacity": d["capacity"], "unit": d["unit"],
                   "connected": cs["connected"], "connection_detail": cs["detail"], "port": d["port"],
                   "review_threshold_pct": d["review_threshold_pct"], "calibration_due": d["calibration_due"]},
        "session": None, "stages": [], "last_value": None, "progress": {"done": 0, "total": 0},
        "queue": [], "unassigned": [], "current": None,
    }
    un = conn.execute("SELECT id,value,reason,created_at FROM measurements WHERE device_id=? AND session_id IS NULL AND status='queued' ORDER BY id", (device_id,)).fetchall()
    out["unassigned"] = [dict(r) for r in un]
    s = conn.execute(
        "SELECT s.*, u.name AS user_name, w.asset_number, w.manufacturer AS w_manufacturer, w.model AS w_model,"
        " w.serial_number AS w_serial, w.prev_report_number, w.min_scale, w.resolution, w.wrench_type, w.wrench_style, w.max_torque, w.unit AS w_unit FROM sessions s"
        " JOIN users u ON u.id=s.user_id JOIN wrenches w ON w.id=s.wrench_id"
        " WHERE s.device_id=? ORDER BY s.id DESC LIMIT 1", (device_id,)).fetchone()
    if not s:
        return out
    rep = conn.execute("SELECT revision FROM reports WHERE session_id=? AND status='approved'", (s["id"],)).fetchone()
    out["session"] = {
        "id": s["id"], "status": s["status"], "prev_status": s["prev_status"], "pause_reason": s["pause_reason"],
        "version": s["version"], "user_id": s["user_id"], "user_name": s["user_name"], "direction": s["direction"],
        "standard_name": s["standard_name"], "started_at": s["started_at"], "completed_at": s["completed_at"],
        "current_stage": s["current_stage"], "report_revision": rep["revision"] if rep else None,
        "wrench": {"asset_number": s["asset_number"], "manufacturer": s["w_manufacturer"], "model": s["w_model"],
                   "serial_number": s["w_serial"], "prev_report_number": s["prev_report_number"],
                   "min_scale": s["min_scale"], "resolution": s["resolution"],
                   "wrench_type": s["wrench_type"], "wrench_style": s["wrench_style"], "max_torque": s["max_torque"], "unit": s["w_unit"]},
    }
    meas = conn.execute("SELECT * FROM measurements WHERE session_id=? AND status='accepted'", (s["id"],)).fetchall()
    by_stage = {}
    for m in meas:
        by_stage.setdefault(m["stage_id"], {})[m["slot_index"]] = m
    done = total = 0
    for st in conn.execute("SELECT * FROM stages WHERE session_id=? ORDER BY ord", (s["id"],)):
        slots = []
        got = by_stage.get(st["id"], {})
        for i in range(1, st["required_count"] + 1):
            m = got.get(i)
            slots.append({"index": i, "value": m["value"], "measurement_id": m["id"]} if m else None)
        done += len(got)
        total += st["required_count"]
        out["stages"].append({"id": st["id"], "ord": st["ord"], "kind": st["kind"], "pct": st["pct"],
                              "target": st["target"], "target_wrench": st["target_wrench"], "required": st["required_count"], "status": st["status"],
                              "slots": slots})
    out["progress"] = {"done": done, "total": total}
    if s["status"] == "MEASURING":
        cur = out["stages"][s["current_stage"]]
        nxt = next((i + 1 for i, x in enumerate(cur["slots"]) if x is None), None)
        out["current"] = {"stage_ord": cur["ord"], "slot": nxt}
    q = conn.execute("SELECT id,value,status,reason,stage_id,created_at FROM measurements WHERE session_id=? AND status IN ('review','excess','queued') ORDER BY id", (s["id"],)).fetchall()
    ords = {st["id"]: st["ord"] for st in out["stages"]}
    out["queue"] = [{**dict(r), "stage_ord": ords.get(r["stage_id"])} for r in q]
    lv = conn.execute("SELECT parsed_value,unit,received_at FROM raw_events WHERE session_id=? AND parsed_value IS NOT NULL ORDER BY id DESC LIMIT 1", (s["id"],)).fetchone()
    if lv:
        out["last_value"] = {"value": lv["parsed_value"], "unit": d["unit"], "received_at": lv["received_at"]}
    return out


def all_snapshots(conn) -> list[dict]:
    ids = [r["id"] for r in conn.execute("SELECT id FROM devices ORDER BY sort_order, id")]
    return [device_snapshot(conn, i) for i in ids]
