import json
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from .. import config
from ..calibration import machine, profiles
from ..calibration.machine import CalibrationError, now
from ..database import db
from ..reports import working_export
from ..serial_io import manager, simulator
from ..services import auth, backup, connections, snapshot
from ..services.hub import hub

router = APIRouter(prefix="/api")


# ------------------------------------------------------------------ auth / deps
def current_user(request: Request):
    token = request.headers.get("x-token") or (request.headers.get("authorization", "")[7:] or None)
    with db.read() as conn:
        u = auth.user_for_token(conn, token)
    return dict(u) if u else None


def require_user(user=Depends(current_user)):
    if not user:
        raise CalibrationError("auth_required", "로그인이 필요합니다.", 401)
    return user


def require_admin(user=Depends(require_user)):
    if user["role"] != "admin":
        raise CalibrationError("forbidden", "관리자 권한이 필요합니다.", 403)
    return user


def run(request: Request, op, *, device_of=None):
    """트랜잭션 실행 + 멱등성 키 처리 + 커밋 후 WebSocket 푸시."""
    key = request.headers.get("idempotency-key")
    if key:
        with db.read() as conn:
            row = conn.execute("SELECT response FROM idempotency WHERE key=?", (key,)).fetchone()
        if row:
            return json.loads(row["response"])
    with db.tx() as conn:
        result = op(conn)
        event, device_id = result if isinstance(result, tuple) else (result, None)
        if device_id is None and device_of:
            device_id = device_of(conn, event)
        if key:
            conn.execute("INSERT OR IGNORE INTO idempotency(key,response,created_at) VALUES(?,?,?)",
                         (key, json.dumps({"ok": True, "event": event}, ensure_ascii=False), now()))
    if device_id:
        hub.publish(device_id, event)
    return {"ok": True, "event": event}


def dev_of_session(sid):
    def f(conn, _ev):
        return machine.get_session(conn, sid)["device_id"]
    return f


def dev_of_measurement(mid):
    def f(conn, _ev):
        return machine._get_m(conn, mid)["device_id"]
    return f


class Ver(BaseModel):
    version: int | None = None


class Reason(Ver):
    reason: str | None = None


# ------------------------------------------------------------------ public info
@router.get("/mode")
def mode():
    return {"mode": config.MODE, "simulation": config.MODE == "simulation",
            "separate_approver": config.REQUIRE_SEPARATE_APPROVER}


@router.get("/users")
def users():
    with db.read() as conn:
        return [{"id": r["id"], "name": r["name"], "role": r["role"], "has_pin": bool(r["pin_hash"])}
                for r in conn.execute("SELECT * FROM users WHERE active=1 ORDER BY id")]


class Login(BaseModel):
    user_id: int
    pin: str | None = None


@router.post("/auth/login")
def login(body: Login):
    with db.tx() as conn:
        token = auth.login(conn, body.user_id, body.pin)
        u = conn.execute("SELECT id,name,role FROM users WHERE id=?", (body.user_id,)).fetchone()
    return {"token": token, "user": dict(u)}


@router.get("/auth/me")
def me(user=Depends(require_user)):
    return user


@router.get("/profiles")
def get_profiles():
    return {k: {"name": v["name"], "stages": v["stages"]} for k, v in profiles.load_profiles().items()}


# ------------------------------------------------------------------ devices
@router.get("/devices")
def devices():
    with db.read() as conn:
        return snapshot.all_snapshots(conn)


@router.get("/devices/{device_id}")
def device(device_id: str):
    with db.read() as conn:
        if not conn.execute("SELECT 1 FROM devices WHERE id=?", (device_id,)).fetchone():
            raise CalibrationError("not_found", "장비 없음", 404)
        return snapshot.device_snapshot(conn, device_id)


@router.get("/devices/{device_id}/raw-events")
def raw_events(device_id: str, limit: int = 100, user=Depends(require_user)):
    with db.read() as conn:
        rows = conn.execute("SELECT * FROM raw_events WHERE device_id=? ORDER BY id DESC LIMIT ?",
                            (device_id, min(limit, 500))).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["text"] = bytes.fromhex(r["raw_hex"]).decode("latin-1")
        except ValueError:
            d["text"] = ""
        out.append(d)
    return out


class DeviceConfig(BaseModel):
    port: str | None = None
    usb_serial: str | None = None
    serial_config: dict | None = None
    review_threshold_pct: str | None = None
    min_range: str | None = None
    calibration_due: str | None = None


@router.put("/devices/{device_id}/config")
def device_config(device_id: str, body: DeviceConfig, request: Request, user=Depends(require_admin)):
    for f in ("review_threshold_pct", "min_range"):
        v = getattr(body, f)
        if v not in (None, ""):
            try:
                Decimal(v)
            except InvalidOperation:
                raise CalibrationError("bad_request", f"{f} 숫자 형식 오류", 400)

    def op(conn):
        cur = conn.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
        if not cur:
            raise CalibrationError("not_found", "장비 없음", 404)
        new = {"port": body.port or None, "usb_serial": body.usb_serial or None,
               "serial_config": json.dumps(body.serial_config, ensure_ascii=False) if body.serial_config is not None else cur["serial_config"],
               "review_threshold_pct": body.review_threshold_pct or None, "min_range": body.min_range or None,
               "calibration_due": body.calibration_due or None}
        conn.execute("UPDATE devices SET port=?,usb_serial=?,serial_config=?,review_threshold_pct=?,min_range=?,calibration_due=? WHERE id=?",
                     (*new.values(), device_id))
        machine.audit(conn, None, user["id"], "device_config", before={k: cur[k] for k in new}, after=new)
        return {"kind": "config"}, device_id
    return run(request, op)


@router.get("/serial/ports")
def serial_ports(user=Depends(require_user)):
    return manager.list_serial_ports()


class SerialTest(BaseModel):
    port: str
    serial_config: dict = {}
    seconds: float = 3.0


@router.post("/serial/test")
def serial_test(body: SerialTest, user=Depends(require_admin)):
    return manager.test_port(body.port, body.serial_config, body.seconds)


@router.post("/backup")
def do_backup(user=Depends(require_admin)):
    return {"path": backup.backup_now()}


# ------------------------------------------------------------------ sessions
class Wrench(BaseModel):
    manufacturer: str | None = None
    model: str | None = None
    serial_number: str | None = None
    prev_report_number: str | None = None
    min_scale: str | None = None
    resolution: str | None = None
    wrench_type: str | None = None
    wrench_style: str | None = None
    asset_number: str | None = None
    max_torque: str
    unit: str


class StartBody(BaseModel):
    device_id: str
    wrench: Wrench
    direction: str | None = None
    standard_name: str | None = None
    profile: str = "default"
    confirm_warnings: bool = False


@router.post("/sessions")
def start(body: StartBody, request: Request, user=Depends(require_user)):
    def op(conn):
        sid, ev = machine.start_session(conn, device_id=body.device_id, actor=user, wrench=body.wrench.model_dump(),
                                        direction=body.direction, standard_name=body.standard_name,
                                        profile=body.profile, confirm_warnings=body.confirm_warnings)
        return {**ev, "session_id": sid}, body.device_id
    return run(request, op)


@router.get("/sessions/{sid}")
def session_detail(sid: int):
    with db.read() as conn:
        s = machine.get_session(conn, sid)
        snap = snapshot.device_snapshot(conn, s["device_id"])
        if not snap["session"] or snap["session"]["id"] != sid:
            snap = _historic_snapshot(conn, s)
        ords = {st["id"]: st["ord"] for st in snap["stages"]}
        ms = conn.execute("SELECT m.*, r.received_at FROM measurements m JOIN raw_events r ON r.id=m.raw_event_id WHERE m.session_id=? ORDER BY m.id", (sid,)).fetchall()
        audits = conn.execute("SELECT a.*, u.name AS actor FROM audit_logs a LEFT JOIN users u ON u.id=a.actor_id WHERE a.session_id=? ORDER BY a.id", (sid,)).fetchall()
        reports = conn.execute("SELECT * FROM reports WHERE session_id=? ORDER BY revision", (sid,)).fetchall()
    return {**snap, "measurements": [{**dict(m), "stage_ord": ords.get(m["stage_id"])} for m in ms],
            "audit": [dict(a) for a in audits], "reports": [dict(r) for r in reports]}


def _historic_snapshot(conn, s):
    """과거 세션 상세 (장비의 최신 세션이 아닌 경우)."""
    # 최신 세션 스냅샷 로직을 재사용하기 위해 임시로 동일 쿼리를 session id 로 수행
    from ..services.snapshot import device_snapshot  # noqa
    sql_s = conn.execute(
        "SELECT s.*, u.name AS user_name, w.asset_number, w.manufacturer AS w_manufacturer, w.model AS w_model,"
        " w.serial_number AS w_serial, w.prev_report_number, w.min_scale, w.resolution, w.wrench_type, w.wrench_style, w.max_torque, w.unit AS w_unit FROM sessions s JOIN users u ON u.id=s.user_id"
        " JOIN wrenches w ON w.id=s.wrench_id WHERE s.id=?", (s["id"],)).fetchone()
    d = conn.execute("SELECT * FROM devices WHERE id=?", (s["device_id"],)).fetchone()
    stages = []
    for st in conn.execute("SELECT * FROM stages WHERE session_id=? ORDER BY ord", (s["id"],)):
        got = {m["slot_index"]: m for m in conn.execute("SELECT * FROM measurements WHERE stage_id=? AND status='accepted'", (st["id"],))}
        stages.append({"id": st["id"], "ord": st["ord"], "kind": st["kind"], "pct": st["pct"], "target": st["target"], "target_wrench": st["target_wrench"],
                       "required": st["required_count"], "status": st["status"],
                       "slots": [({"index": i, "value": got[i]["value"], "measurement_id": got[i]["id"]} if i in got else None)
                                 for i in range(1, st["required_count"] + 1)]})
    return {"device": {"id": d["id"], "model": d["model"], "capacity": d["capacity"], "unit": d["unit"]},
            "session": {"id": sql_s["id"], "status": sql_s["status"], "user_name": sql_s["user_name"], "version": sql_s["version"],
                        "direction": sql_s["direction"], "standard_name": sql_s["standard_name"], "started_at": sql_s["started_at"],
                        "completed_at": sql_s["completed_at"], "current_stage": sql_s["current_stage"],
                        "wrench": {"asset_number": sql_s["asset_number"], "manufacturer": sql_s["w_manufacturer"], "model": sql_s["w_model"],
                                   "serial_number": sql_s["w_serial"], "prev_report_number": sql_s["prev_report_number"],
                                   "min_scale": sql_s["min_scale"], "resolution": sql_s["resolution"],
                                   "wrench_type": sql_s["wrench_type"], "wrench_style": sql_s["wrench_style"], "max_torque": sql_s["max_torque"], "unit": sql_s["w_unit"]}},
            "stages": stages, "queue": [], "unassigned": [], "progress": {}, "last_value": None, "current": None}


@router.get("/sessions/{sid}/report")
def report(sid: int):
    d = session_detail(sid)
    detail = {**d, "wrench": d["session"]["wrench"], "user_name": d["session"]["user_name"],
              "report_revision": d["session"].get("report_revision")}
    return Response(working_export.build(detail),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="working_record_session_{sid}.xlsx"'})


def _sess_route(path: str, fn, body_model=Ver):
    @router.post(f"/sessions/{{sid}}/{path}")
    def handler(sid: int, request: Request, body: body_model, user=Depends(require_user)):  # type: ignore[valid-type]
        return run(request, lambda conn: fn(conn, sid, user, body), device_of=dev_of_session(sid))
    handler.__name__ = "sess_" + path.replace("-", "_")
    return handler


_sess_route("next-stage", lambda c, sid, u, b: machine.next_stage(c, sid, u, b.version))
_sess_route("undo", lambda c, sid, u, b: machine.undo(c, sid, u, b.version))
_sess_route("pause", lambda c, sid, u, b: machine.pause(c, sid, u, b.reason or "작업자 일시정지"), Reason)


class ResumeBody(Ver):
    device_confirmed: bool = False


_sess_route("resume", lambda c, sid, u, b: machine.resume(
    c, sid, u, b.device_confirmed,
    connections.get(machine.get_session(c, sid)["device_id"])["connected"], b.version), ResumeBody)
_sess_route("abort", lambda c, sid, u, b: machine.abort(c, sid, u, b.reason, b.version), Reason)
_sess_route("approve", lambda c, sid, u, b: machine.approve(c, sid, u, b.version))
_sess_route("reopen", lambda c, sid, u, b: machine.reopen_for_revision(c, sid, u, b.reason), Reason)


class HandoverBody(Ver):
    user_id: int


_sess_route("handover", lambda c, sid, u, b: machine.handover(c, sid, u, b.user_id), HandoverBody)


# ------------------------------------------------------------------ measurements
@router.post("/measurements/{mid}/accept")
def m_accept(mid: int, body: Ver, request: Request, user=Depends(require_user)):
    return run(request, lambda c: machine.accept(c, mid, user, body.version), device_of=dev_of_measurement(mid))


@router.post("/measurements/{mid}/exclude")
def m_exclude(mid: int, body: Reason, request: Request, user=Depends(require_user)):
    return run(request, lambda c: machine.exclude(c, mid, user, body.reason, body.version), device_of=dev_of_measurement(mid))


class ReplaceBody(Reason):
    target_id: int


@router.post("/measurements/{mid}/replace")
def m_replace(mid: int, body: ReplaceBody, request: Request, user=Depends(require_user)):
    return run(request, lambda c: machine.replace(c, mid, body.target_id, user, body.reason, body.version),
               device_of=dev_of_measurement(mid))


# ------------------------------------------------------------------ simulation (SIMULATION 전용)
sim = APIRouter(prefix="/sim")


class SimEmit(BaseModel):
    device_id: str
    kind: str = "normal"
    value: str | None = None
    split: bool = False


@sim.post("/emit")
def sim_emit(body: SimEmit):
    try:
        v = Decimal(body.value) if body.value else None
        simulator.emit(body.device_id, v, body.kind, body.split)
    except (ValueError, InvalidOperation) as e:
        raise CalibrationError("sim_error", str(e), 400)
    return {"ok": True}


class SimConn(BaseModel):
    device_id: str
    connected: bool


@sim.post("/connect")
def sim_connect(body: SimConn):
    connections.set_connected(body.device_id, body.connected, "가상 장비" if body.connected else "가상 연결 끊김")
    return {"ok": True}


class SimAuto(BaseModel):
    device_id: str
    on: bool
    interval: float = 2.0


@sim.post("/auto")
def sim_auto_ep(body: SimAuto):
    return simulator.set_auto(body.device_id, body.on, body.interval)


@sim.get("/auto")
def sim_auto_state():
    return simulator.auto_state()


if config.MODE == "simulation":
    router.include_router(sim)


@router.get("/profiles/points")
def preview_points(max_torque: str, unit: str):
    """시작 화면 미리보기용: 렌치 최대 토크 → 측정 5점(내림차순)."""
    from ..calibration.units import normalize_unit
    u = normalize_unit(unit)
    try:
        m = Decimal(max_torque)
    except InvalidOperation:
        raise CalibrationError("bad_request", "최대 토크 형식 오류", 400)
    if not u or m <= 0:
        raise CalibrationError("bad_request", "단위/최대 토크 오류", 400)
    pts = profiles.special_points(m, u)
    from ..calibration.units import NM, convert, fmt
    with db.read() as conn:
        rec = machine.recommend_device(conn, convert(m, u, NM))
    rec_out = {"id": rec["id"], "capacity": rec["capacity"], "unit": rec["unit"]} if rec else None
    if pts:
        return {"special": True, "points": [fmt(p) for p in pts], "recommended_device": rec_out}
    return {"special": False, "points": [fmt(m * Decimal(x) / 100) for x in (100, 80, 60, 40, 20)], "recommended_device": rec_out}
