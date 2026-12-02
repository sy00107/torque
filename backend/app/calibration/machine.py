"""교정 상태 머신. 모든 함수는 호출자가 연 트랜잭션(conn) 안에서 실행된다.

상태: MEASURING → STAGE_REVIEW → (다음 MEASURING | FINAL_REVIEW) → APPROVED
      PAUSED(연결 장애/수동), ABORTED
측정 상태(measurements.status): accepted | review | excess | queued | excluded
"""
import json
from datetime import date, datetime, timezone
from decimal import Decimal

from .. import config
from . import profiles
from .units import NCM, NM, convert, fmt, normalize_unit

END_STATES = ("APPROVED", "ABORTED")
UNRESOLVED = ("review", "excess", "queued")
PRIVILEGED = ("admin", "reviewer")


def recommend_device(conn, w_nm: Decimal):
    """렌치 최대 토크(N·m 환산값)에 대해, 그 값을 담을 수 있는 가장 작은 정격의 측정기를 찾는다.
    예: 60 N·m 렌치 → 100 N·m 측정기 권장(200 N·m 측정기는 범위가 불필요하게 큼)."""
    best, best_cap = None, None
    for d in conn.execute("SELECT id, model, capacity, unit FROM devices ORDER BY sort_order"):
        cap_nm = convert(Decimal(d["capacity"]), d["unit"], NM)
        if cap_nm >= w_nm and (best_cap is None or cap_nm < best_cap):
            best, best_cap = d, cap_nm
    return best


class CalibrationError(Exception):
    def __init__(self, code: str, message: str, status: int = 409, data=None):
        super().__init__(message)
        self.code, self.message, self.status, self.data = code, message, status, data


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def audit(conn, session_id, actor_id, action, before=None, after=None, reason=None):
    conn.execute(
        "INSERT INTO audit_logs(session_id,actor_id,action,before,after,reason,timestamp) VALUES(?,?,?,?,?,?,?)",
        (session_id, actor_id, action,
         json.dumps(before, ensure_ascii=False) if before is not None else None,
         json.dumps(after, ensure_ascii=False) if after is not None else None,
         reason, now()),
    )


# ---------------------------------------------------------------- helpers
def get_session(conn, session_id):
    s = conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
    if not s:
        raise CalibrationError("not_found", "세션을 찾을 수 없습니다.", 404)
    return s


def active_session(conn, device_id):
    return conn.execute(
        "SELECT * FROM sessions WHERE device_id=? AND status NOT IN ('APPROVED','ABORTED')", (device_id,)
    ).fetchone()


def current_stage(conn, s):
    return conn.execute("SELECT * FROM stages WHERE session_id=? AND ord=?", (s["id"], s["current_stage"])).fetchone()


def accepted_slots(conn, stage_id):
    return {r["slot_index"]: r for r in conn.execute(
        "SELECT * FROM measurements WHERE stage_id=? AND status='accepted'", (stage_id,))}


def free_slot(conn, stage):
    used = accepted_slots(conn, stage["id"])
    for i in range(1, stage["required_count"] + 1):
        if i not in used:
            return i
    return None


def _set_session(conn, sid, **fields):
    cols = ", ".join(f"{k}=?" for k in fields)
    conn.execute(f"UPDATE sessions SET {cols}, version=version+1 WHERE id=?", (*fields.values(), sid))


def check_version(s, expected):
    if expected is not None and int(expected) != s["version"]:
        raise CalibrationError("version_conflict",
                               "다른 곳에서 세션 상태가 변경되었습니다. 화면을 갱신한 뒤 다시 시도하세요.", 409)


def check_owner(s, actor):
    if actor["role"] in PRIVILEGED or actor["id"] == s["user_id"]:
        return
    raise CalibrationError("forbidden", "해당 교정 세션의 담당 작업자만 수정할 수 있습니다.", 403)


def _stage_complete(conn, stage) -> bool:
    return len(accepted_slots(conn, stage["id"])) >= stage["required_count"]


def _lock_stage(conn, s, stage):
    conn.execute("UPDATE stages SET status='locked' WHERE id=?", (stage["id"],))
    _set_session(conn, s["id"], status="STAGE_REVIEW")
    return {"kind": "stage_complete", "stage_ord": stage["ord"], "stage_kind": stage["kind"], "session_id": s["id"]}


# ---------------------------------------------------------------- start
def start_session(conn, *, device_id, actor, wrench: dict, direction=None, standard_name=None,
                  profile="default", confirm_warnings=False):
    dev = conn.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
    if not dev:
        raise CalibrationError("not_found", "장비를 찾을 수 없습니다.", 404)
    if dev["calibration_due"] and dev["calibration_due"] < date.today().isoformat():
        raise CalibrationError("device_expired", f"측정기 교정 유효기간이 만료되었습니다 ({dev['calibration_due']}).")
    if active_session(conn, device_id):
        raise CalibrationError("device_busy", "이 장비에는 이미 진행 중인 교정 세션이 있습니다.")

    w_unit = normalize_unit(wrench.get("unit"))
    if not w_unit:
        raise CalibrationError("bad_request", "렌치 단위는 N·m 또는 N·cm 이어야 합니다.", 400)
    try:
        w_max = Decimal(str(wrench.get("max_torque")))
    except Exception:
        raise CalibrationError("bad_request", "렌치 최대 토크가 올바르지 않습니다.", 400)
    if w_max <= 0:
        raise CalibrationError("bad_request", "렌치 최대 토크는 0보다 커야 합니다.", 400)
    try:
        prof = profiles.get_profile(profile)
    except KeyError:
        raise CalibrationError("bad_request", "알 수 없는 교정 프로파일입니다.", 400)

    max_dev = convert(w_max, w_unit, dev["unit"])
    cap = Decimal(dev["capacity"])
    if max_dev > cap:
        raise CalibrationError("range_exceeded",
                               f"렌치 최대 토크({fmt(max_dev)} {dev['unit']})가 측정기 정격({fmt(cap)} {dev['unit']})을 초과합니다.")
    warnings = []
    rec = recommend_device(conn, convert(w_max, w_unit, NM))
    if rec and rec["id"] != device_id:
        warnings.append(f"이 렌치({fmt(w_max)} {w_unit})는 측정기 {rec['id']} ({rec['capacity']} {rec['unit']})에서 측정하는 것이 적절합니다. "
                        f"더 큰 측정기({device_id})를 쓰면 상대 정확도가 떨어질 수 있습니다.")
    stages = []
    n_main = sum(1 for st in prof["stages"] if st["kind"] == "main")
    pts = profiles.special_points(w_max, w_unit) if prof.get("auto_points") else None
    if pts and len(pts) != n_main:
        pts = None
    main_i = 0
    for st in prof["stages"]:
        if pts:  # 최대 토크별 지정 5점 (사전부하는 최대점)
            wval = pts[0] if st["kind"] == "preload" else pts[main_i]
            main_i += st["kind"] == "main"
            st = {**st, "pct": (wval / w_max * 100).quantize(Decimal("0.1")).normalize()}
        else:
            wval = w_max * Decimal(str(st["pct"])) / 100
        target = convert(wval, w_unit, dev["unit"])
        if w_unit not in (NM, NCM) or dev["unit"] not in (NM, NCM):
            target = target.quantize(Decimal("0.001"))  # 단위 환산(lb) 시 소수 3자리
        stages.append((st, target, wval))
    lowest = min(t for _, t, _ in stages)
    if dev["min_range"] and lowest < Decimal(dev["min_range"]):
        warnings.append(f"최저 목표({fmt(lowest)} {dev['unit']})가 측정기 유효 하한({dev['min_range']} {dev['unit']}) 미만입니다. 더 작은 측정기를 사용하세요.")
    if warnings and not confirm_warnings:
        raise CalibrationError("needs_confirm", "경고를 확인해야 시작할 수 있습니다.", 409, {"warnings": warnings})

    cur = conn.execute(
        "INSERT INTO wrenches(manufacturer,model,serial_number,asset_number,max_torque,unit,prev_report_number,min_scale,resolution,wrench_type,wrench_style) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (wrench.get("manufacturer"), wrench.get("model"), wrench.get("serial_number"),
         wrench.get("asset_number"), fmt(w_max), w_unit, wrench.get("prev_report_number"),
         wrench.get("min_scale"), wrench.get("resolution"), wrench.get("wrench_type"), wrench.get("wrench_style")))
    wid = cur.lastrowid
    cur = conn.execute(
        "INSERT INTO sessions(device_id,user_id,wrench_id,status,direction,standard_name,profile_name,"
        "profile_snapshot,current_stage,started_at) VALUES(?,?,?,?,?,?,?,?,0,?)",
        (device_id, actor["id"], wid, "MEASURING", direction, standard_name, profile,
         json.dumps(prof, ensure_ascii=False), now()))
    sid = cur.lastrowid
    for i, (st, target, tw) in enumerate(stages):
        conn.execute(
            "INSERT INTO stages(session_id,ord,kind,pct,target,target_wrench,required_count,status) VALUES(?,?,?,?,?,?,?,?)",
            (sid, i, st["kind"], fmt(Decimal(str(st["pct"]))), fmt(target), fmt(tw), st["count"], "active" if i == 0 else "pending"))
    audit(conn, sid, actor["id"], "start", after={"device": device_id, "wrench": wrench, "profile": profile,
                                                    "direction": direction,
                                                    "warnings": warnings})
    first = conn.execute("SELECT * FROM stages WHERE session_id=? AND ord=0", (sid,)).fetchone()
    return sid, {"kind": "stage_start", "session_id": sid, "stage_ord": 0, "stage_kind": first["kind"],
                 "target": first["target"], "required": first["required_count"], "unit": dev["unit"]}


# ---------------------------------------------------------------- ingest
def _add_measurement(conn, raw_event_id, device_id, session_id, stage_id, value, status, reason=None, slot=None):
    cur = conn.execute(
        "INSERT INTO measurements(raw_event_id,device_id,session_id,stage_id,slot_index,value,status,reason,created_at,decided_at)"
        " VALUES(?,?,?,?,?,?,?,?,?,?)",
        (raw_event_id, device_id, session_id, stage_id, slot, fmt(value), status, reason, now(),
         now() if status == "accepted" else None))
    return cur.lastrowid


def ingest(conn, device_id, raw_event_id, value: Decimal) -> dict:
    """측정 완료 이벤트 1건을 상태 머신에 반영한다. 정식 기록 여부와 무관하게 항상 measurements 행을 남긴다."""
    # CCW 측정은 장비가 -값으로 보낸다. 원본(raw_events)은 부호 그대로 보존하고, 측정값은 크기로 기록한다.
    sign_note = "CCW(-값) 부호 제거" if value < 0 else None
    value = abs(value)
    dev = conn.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
    s = active_session(conn, device_id)
    if s is None:
        mid = _add_measurement(conn, raw_event_id, device_id, None, None, value, "queued", "활성 세션 없음")
        return {"kind": "unassigned", "measurement_id": mid, "value": fmt(value)}
    stage = current_stage(conn, s)
    base = {"session_id": s["id"], "value": fmt(value), "stage_ord": stage["ord"], "unit": dev["unit"]}
    if s["status"] == "PAUSED":
        mid = _add_measurement(conn, raw_event_id, device_id, s["id"], stage["id"], value, "queued", "일시정지/연결 복구 중 수신")
        return {**base, "kind": "queued", "measurement_id": mid}
    if s["status"] in ("STAGE_REVIEW", "FINAL_REVIEW"):
        mid = _add_measurement(conn, raw_event_id, device_id, s["id"], stage["id"], value, "excess", "단계 잠금 후 수신(초과/단계 전환 중)")
        return {**base, "kind": "excess", "measurement_id": mid}

    slot = free_slot(conn, stage)
    if slot is None:
        mid = _add_measurement(conn, raw_event_id, device_id, s["id"], stage["id"], value, "excess", "필요 횟수 초과")
        return {**base, "kind": "excess", "measurement_id": mid}

    reason = None
    if value == 0:
        reason = "0 값"
    elif dev["review_threshold_pct"]:
        target = Decimal(stage["target"])
        dev_pct = abs(value - target) / target * 100
        if dev_pct > Decimal(dev["review_threshold_pct"]):
            reason = f"목표 {stage['target']} 대비 {dev_pct:.1f}% 차이"
    if reason:
        mid = _add_measurement(conn, raw_event_id, device_id, s["id"], stage["id"], value, "review", reason)
        return {**base, "kind": "review", "measurement_id": mid, "reason": reason}

    mid = _add_measurement(conn, raw_event_id, device_id, s["id"], stage["id"], value, "accepted", reason=sign_note, slot=slot)
    ev = {**base, "kind": "recorded", "measurement_id": mid, "slot": slot, "required": stage["required_count"]}
    if slot >= stage["required_count"] or _stage_complete(conn, stage):
        ev["stage_event"] = _lock_and_advance(conn, s, stage)
    return ev


# ---------------------------------------------------------------- operator actions
def _unresolved(conn, sid, statuses=UNRESOLVED):
    q = ",".join("?" * len(statuses))
    return conn.execute(f"SELECT * FROM measurements WHERE session_id=? AND status IN ({q})", (sid, *statuses)).fetchall()


def next_stage(conn, sid, actor, expected_version=None):
    s = get_session(conn, sid)
    check_owner(s, actor)
    check_version(s, expected_version)
    if s["status"] not in ("MEASURING", "STAGE_REVIEW"):
        raise CalibrationError("bad_state", f"현재 상태({s['status']})에서는 다음 단계로 이동할 수 없습니다.")
    stage = current_stage(conn, s)
    have = len(accepted_slots(conn, stage["id"]))
    if have < stage["required_count"]:
        short = stage["required_count"] - have
        raise CalibrationError("stage_incomplete", f"{short}회 부족합니다. ({have}/{stage['required_count']})")
    pending = _unresolved(conn, sid, ("review", "queued"))
    if pending:
        raise CalibrationError("unresolved_candidates", f"검토 대기 {len(pending)}건을 채택하거나 제외해야 다음 단계로 이동할 수 있습니다.")
    return _advance(conn, s, stage, actor["id"])


def _advance(conn, s, stage, actor_id, auto=False):
    """현재 단계를 확정하고 다음(미완료) 단계 또는 최종 검토로 넘어간다. 수동/자동 공용."""
    sid = s["id"]
    conn.execute("UPDATE stages SET status='confirmed' WHERE id=?", (stage["id"],))
    nxt = None
    for st in conn.execute("SELECT * FROM stages WHERE session_id=? AND ord>? ORDER BY ord", (sid, stage["ord"])):
        if not _stage_complete(conn, st):
            nxt = st
            break
        conn.execute("UPDATE stages SET status='confirmed' WHERE id=?", (st["id"],))
    audit(conn, sid, actor_id, "next_stage_auto" if auto else "next_stage", before={"stage": stage["ord"]},
          after={"stage": nxt["ord"] if nxt else "FINAL"})
    if nxt is None:
        _set_session(conn, sid, status="FINAL_REVIEW")
        return {"kind": "final_review", "session_id": sid}
    conn.execute("UPDATE stages SET status='active' WHERE id=?", (nxt["id"],))
    _set_session(conn, sid, status="MEASURING", current_stage=nxt["ord"])
    unit = conn.execute("SELECT unit FROM devices WHERE id=?", (s["device_id"],)).fetchone()["unit"]
    return {"kind": "stage_start", "session_id": sid, "stage_ord": nxt["ord"], "stage_kind": nxt["kind"],
            "target": nxt["target"], "required": nxt["required_count"], "unit": unit}


def _lock_and_advance(conn, s, stage):
    """단계가 다 차면 잠그고, 검토 대기(review/queued)가 없으면 버튼 없이 자동으로 다음 단계로 넘어간다."""
    ev = _lock_stage(conn, s, stage)
    if not _unresolved(conn, s["id"], ("review", "queued")):
        ev["auto_advance"] = _advance(conn, s, stage, None, auto=True)
    return ev


def _reopen_stage(conn, s, stage):
    """슬롯이 비면 해당 단계를 다시 입력 가능 상태로 만든다."""
    conn.execute("UPDATE stages SET status='active' WHERE id=?", (stage["id"],))
    conn.execute("UPDATE stages SET status='pending' WHERE session_id=? AND ord>? AND status='active'", (s["id"], stage["ord"]))
    if s["status"] in ("MEASURING", "STAGE_REVIEW", "FINAL_REVIEW") and (
            s["status"] != "MEASURING" or s["current_stage"] != stage["ord"]):
        _set_session(conn, s["id"], status="MEASURING", current_stage=stage["ord"])


def _exclude_accepted(conn, m, actor, reason, action, allow_prev_stage=False):
    s = get_session(conn, m["session_id"])
    if s["status"] in END_STATES:
        raise CalibrationError("bad_state", "종료된 세션의 기록은 수정할 수 없습니다. 개정 절차를 사용하세요.")
    stage = conn.execute("SELECT * FROM stages WHERE id=?", (m["stage_id"],)).fetchone()
    if stage["ord"] != s["current_stage"] and actor["role"] not in PRIVILEGED and not allow_prev_stage:
        raise CalibrationError("forbidden", "이전 단계 수정은 관리자/검토자 권한이 필요합니다.", 403)
    conn.execute("UPDATE measurements SET status='excluded', reason=?, decided_by=?, decided_at=? WHERE id=?",
                 (reason, actor["id"], now(), m["id"]))
    audit(conn, s["id"], actor["id"], action, before={"measurement": m["id"], "stage": stage["ord"], "slot": m["slot_index"], "value": m["value"]},
          after={"status": "excluded"}, reason=reason)
    _reopen_stage(conn, s, stage)
    ev = {"kind": "undone", "session_id": s["id"], "stage_ord": stage["ord"], "slot": m["slot_index"]}
    if stage["ord"] != s["current_stage"]:
        ev["warning"] = "이전 단계가 수정되었습니다. 후속 단계 및 성적서 유효성을 검토하세요."
    return ev


def undo(conn, sid, actor, expected_version=None):
    s = get_session(conn, sid)
    check_owner(s, actor)
    check_version(s, expected_version)
    if s["status"] not in ("MEASURING", "STAGE_REVIEW", "FINAL_REVIEW"):
        raise CalibrationError("bad_state", "현재 상태에서는 기록을 취소할 수 없습니다.")
    stage = current_stage(conn, s)
    m = conn.execute("SELECT * FROM measurements WHERE stage_id=? AND status='accepted' ORDER BY id DESC LIMIT 1",
                     (stage["id"],)).fetchone()
    prev = False
    if not m:  # 단계가 자동 전환된 직후: 직전 단계의 마지막 기록을 취소할 수 있게 한다.
        m = conn.execute("SELECT * FROM measurements WHERE session_id=? AND status='accepted' ORDER BY id DESC LIMIT 1",
                         (sid,)).fetchone()
        prev = True
    if not m:
        raise CalibrationError("nothing_to_undo", "취소할 기록이 없습니다.")
    return _exclude_accepted(conn, m, actor, "작업자 최근 기록 취소", "undo", allow_prev_stage=prev)


def _get_m(conn, mid):
    m = conn.execute("SELECT * FROM measurements WHERE id=?", (mid,)).fetchone()
    if not m:
        raise CalibrationError("not_found", "측정 기록을 찾을 수 없습니다.", 404)
    return m


def accept(conn, mid, actor, expected_version=None):
    m = _get_m(conn, mid)
    if m["status"] not in UNRESOLVED:
        raise CalibrationError("bad_state", "검토 대기 상태의 값만 채택할 수 있습니다.")
    if m["session_id"] is None:
        raise CalibrationError("no_session", "활성 세션이 없던 시점의 값입니다. 제외 처리하거나 새 교정에서 재측정하세요.")
    s = get_session(conn, m["session_id"])
    check_owner(s, actor)
    check_version(s, expected_version)
    if s["status"] != "MEASURING":
        raise CalibrationError("bad_state", "측정 중인 단계에서만 채택할 수 있습니다. (잠긴 단계는 '취소' 또는 '교체' 사용)")
    stage = current_stage(conn, s)
    slot = free_slot(conn, stage)
    if slot is None:
        raise CalibrationError("stage_full", "현재 단계의 슬롯이 모두 찼습니다. 기존 기록을 취소하거나 '교체'를 사용하세요.")
    note = None
    if m["stage_id"] != stage["id"]:
        note = f"단계 {m['stage_id']} 수신값을 현재 단계에 채택"
    conn.execute("UPDATE measurements SET status='accepted', stage_id=?, slot_index=?, decided_by=?, decided_at=? WHERE id=?",
                 (stage["id"], slot, actor["id"], now(), mid))
    audit(conn, s["id"], actor["id"], "accept", before={"measurement": mid, "status": m["status"], "value": m["value"]},
          after={"stage": stage["ord"], "slot": slot}, reason=note)
    ev = {"kind": "accepted", "session_id": s["id"], "slot": slot, "stage_ord": stage["ord"]}
    if _stage_complete(conn, stage):
        ev["stage_event"] = _lock_and_advance(conn, s, stage)
    return ev


def exclude(conn, mid, actor, reason, expected_version=None):
    reason = (reason or "").strip()
    if not reason:
        raise CalibrationError("reason_required", "제외 사유를 입력해야 합니다.", 400)
    m = _get_m(conn, mid)
    if m["status"] == "accepted":
        if actor["role"] not in PRIVILEGED:
            s = get_session(conn, m["session_id"])
            check_owner(s, actor)
        return _exclude_accepted(conn, m, actor, reason, "exclude_accepted")
    if m["status"] not in UNRESOLVED:
        raise CalibrationError("bad_state", "이미 제외된 값입니다.")
    if m["session_id"] is not None:
        s = get_session(conn, m["session_id"])
        check_owner(s, actor)
        check_version(s, expected_version)
    conn.execute("UPDATE measurements SET status='excluded', reason=?, decided_by=?, decided_at=? WHERE id=?",
                 (reason, actor["id"], now(), mid))
    audit(conn, m["session_id"], actor["id"], "exclude", before={"measurement": mid, "status": m["status"], "value": m["value"]},
          after={"status": "excluded"}, reason=reason)
    return {"kind": "excluded", "session_id": m["session_id"]}


def replace(conn, candidate_id, target_id, actor, reason, expected_version=None):
    """초과/후보값으로 기존 정식 기록을 교체. 작업자 확인과 사유 필수."""
    reason = (reason or "").strip()
    if not reason:
        raise CalibrationError("reason_required", "교체 사유를 입력해야 합니다.", 400)
    cand, target = _get_m(conn, candidate_id), _get_m(conn, target_id)
    if cand["status"] not in UNRESOLVED or target["status"] != "accepted":
        raise CalibrationError("bad_state", "검토 대기 값으로 정식 기록을 교체할 수 있습니다.")
    if cand["session_id"] != target["session_id"] or cand["session_id"] is None:
        raise CalibrationError("bad_state", "같은 세션의 값끼리만 교체할 수 있습니다.")
    s = get_session(conn, cand["session_id"])
    check_owner(s, actor)
    check_version(s, expected_version)
    if s["status"] in END_STATES:
        raise CalibrationError("bad_state", "종료된 세션입니다.")
    stage = conn.execute("SELECT * FROM stages WHERE id=?", (target["stage_id"],)).fetchone()
    if stage["ord"] != s["current_stage"] and actor["role"] not in PRIVILEGED:
        raise CalibrationError("forbidden", "이전 단계 수정은 관리자/검토자 권한이 필요합니다.", 403)
    conn.execute("UPDATE measurements SET status='excluded', reason=?, decided_by=?, decided_at=? WHERE id=?",
                 (f"교체됨: {reason}", actor["id"], now(), target_id))
    conn.execute("UPDATE measurements SET status='accepted', stage_id=?, slot_index=?, decided_by=?, decided_at=?, reason=? WHERE id=?",
                 (target["stage_id"], target["slot_index"], actor["id"], now(), f"교체 채택: {reason}", candidate_id))
    audit(conn, s["id"], actor["id"], "replace",
          before={"measurement": target_id, "value": target["value"], "stage": stage["ord"], "slot": target["slot_index"]},
          after={"measurement": candidate_id, "value": cand["value"]}, reason=reason)
    return {"kind": "replaced", "session_id": s["id"], "stage_ord": stage["ord"], "slot": target["slot_index"]}


def pause(conn, sid, actor, reason="작업자 일시정지", system=False):
    s = get_session(conn, sid)
    if not system:
        check_owner(s, actor)
    if s["status"] not in ("MEASURING", "STAGE_REVIEW", "FINAL_REVIEW"):
        raise CalibrationError("bad_state", "일시정지할 수 없는 상태입니다.")
    _set_session(conn, sid, status="PAUSED", prev_status=s["status"], pause_reason="connection" if system else "manual")
    audit(conn, sid, actor["id"] if actor else None, "pause", before={"status": s["status"]}, reason=reason)
    return {"kind": "paused", "session_id": sid, "system": system}


def resume(conn, sid, actor, device_confirmed=False, connected=True, expected_version=None):
    s = get_session(conn, sid)
    check_owner(s, actor)
    check_version(s, expected_version)
    if s["status"] != "PAUSED":
        raise CalibrationError("bad_state", "일시정지 상태가 아닙니다.")
    if s["pause_reason"] == "connection":
        if not connected:
            raise CalibrationError("device_disconnected", "장비 연결이 복구되지 않았습니다.")
        if not device_confirmed:
            raise CalibrationError("confirm_device", "재연결된 장비가 맞는지 확인(장비 식별 확인)해야 재개할 수 있습니다.")
    _set_session(conn, sid, status=s["prev_status"] or "MEASURING", prev_status=None, pause_reason=None)
    audit(conn, sid, actor["id"], "resume", after={"status": s["prev_status"]})
    return {"kind": "resumed", "session_id": sid}


def abort(conn, sid, actor, reason, expected_version=None):
    reason = (reason or "").strip()
    if not reason:
        raise CalibrationError("reason_required", "중단 사유를 입력해야 합니다.", 400)
    s = get_session(conn, sid)
    check_owner(s, actor)
    check_version(s, expected_version)
    if s["status"] in END_STATES:
        raise CalibrationError("bad_state", "이미 종료된 세션입니다.")
    _set_session(conn, sid, status="ABORTED", completed_at=now())
    audit(conn, sid, actor["id"], "abort", before={"status": s["status"]}, reason=reason)
    return {"kind": "aborted", "session_id": sid}


def approve(conn, sid, actor, expected_version=None):
    s = get_session(conn, sid)
    check_version(s, expected_version)
    if actor["role"] not in PRIVILEGED:
        raise CalibrationError("forbidden", "승인은 검토자/관리자만 할 수 있습니다.", 403)
    if config.REQUIRE_SEPARATE_APPROVER and actor["id"] == s["user_id"]:
        raise CalibrationError("forbidden", "측정 작업자와 승인자는 달라야 합니다.", 403)
    if s["status"] != "FINAL_REVIEW":
        raise CalibrationError("bad_state", "최종 검토 상태에서만 승인할 수 있습니다.")
    for st in conn.execute("SELECT * FROM stages WHERE session_id=?", (sid,)):
        n = len(accepted_slots(conn, st["id"]))
        if n < st["required_count"]:
            raise CalibrationError("incomplete", f"필수 기록이 부족합니다. (단계 {st['ord']}: {n}/{st['required_count']})")
    pend = _unresolved(conn, sid)
    if pend:
        raise CalibrationError("unresolved_candidates", f"미해결 후보 {len(pend)}건을 채택/제외해야 승인할 수 있습니다.")
    rev = conn.execute("SELECT COALESCE(MAX(revision),0)+1 AS r FROM reports WHERE session_id=?", (sid,)).fetchone()["r"]
    conn.execute("UPDATE reports SET status='superseded' WHERE session_id=? AND status='approved'", (sid,))
    conn.execute("INSERT INTO reports(session_id,revision,template_version,status,approved_by,created_at) VALUES(?,?,?,?,?,?)",
                 (sid, rev, "working-form-v0", "approved", actor["id"], now()))
    _set_session(conn, sid, status="APPROVED", completed_at=now())
    audit(conn, sid, actor["id"], "approve", after={"revision": rev})
    return {"kind": "approved", "session_id": sid, "revision": rev}


def reopen_for_revision(conn, sid, actor, reason):
    """승인된 성적서는 덮어쓰지 않는다. 개정 절차를 열면 FINAL_REVIEW 로 돌아가고 재승인 시 새 개정본이 생성된다."""
    reason = (reason or "").strip()
    if not reason:
        raise CalibrationError("reason_required", "개정 사유를 입력해야 합니다.", 400)
    if actor["role"] not in PRIVILEGED:
        raise CalibrationError("forbidden", "개정은 검토자/관리자만 할 수 있습니다.", 403)
    s = get_session(conn, sid)
    if s["status"] != "APPROVED":
        raise CalibrationError("bad_state", "승인된 세션만 개정할 수 있습니다.")
    if active_session(conn, s["device_id"]):
        raise CalibrationError("device_busy", "해당 장비에 진행 중인 다른 세션이 있어 개정을 열 수 없습니다.")
    _set_session(conn, sid, status="FINAL_REVIEW", completed_at=None)
    audit(conn, sid, actor["id"], "reopen_for_revision", before={"status": "APPROVED"}, after={"status": "FINAL_REVIEW"}, reason=reason)
    return {"kind": "reopened", "session_id": sid}


def handover(conn, sid, actor, new_user_id):
    if actor["role"] not in PRIVILEGED:
        raise CalibrationError("forbidden", "인수인계는 관리자/검토자만 할 수 있습니다.", 403)
    s = get_session(conn, sid)
    if s["status"] in END_STATES:
        raise CalibrationError("bad_state", "종료된 세션입니다.")
    u = conn.execute("SELECT * FROM users WHERE id=? AND active=1", (new_user_id,)).fetchone()
    if not u:
        raise CalibrationError("not_found", "사용자를 찾을 수 없습니다.", 404)
    _set_session(conn, sid, user_id=u["id"])
    audit(conn, sid, actor["id"], "handover", before={"user": s["user_id"]}, after={"user": u["id"]})
    return {"kind": "handover", "session_id": sid}
