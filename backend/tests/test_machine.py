from decimal import Decimal

import pytest

from app.calibration import machine
from app.calibration.machine import CalibrationError
from app.database import db
from app.services import connections, ingest, snapshot

WR = {"asset_number": "TR-026", "max_torque": "200", "unit": "N·m", "manufacturer": "X", "model": "Y", "serial_number": "1"}


def user(role="operator", uid=3):
    return {"id": uid, "name": "u", "role": role}


def frame(dev, v, unit="N.m"):
    return f"SIM,{dev},{v},{unit}\r\n".encode()


def feed(dev, v):
    return ingest.handle_frame(dev, frame(dev, v), "sim", "sim")


def start(dev="M06", wrench=WR, actor=None):
    with db.tx() as c:
        sid, _ = machine.start_session(c, device_id=dev, actor=actor or user(), wrench=wrench)
    return sid


def snap(dev="M06"):
    with db.read() as c:
        return snapshot.device_snapshot(c, dev)


def op(fn, *a, **k):
    with db.tx() as c:
        return fn(c, *a, **k)


def fill_stage(dev="M06", target=200):
    for i in range(4):
        feed(dev, f"{target - 2 + i * 0.1:.1f}")


def test_targets_and_empty_slots(conn_env):
    start()
    s = snap()
    assert [st["target"] for st in s["stages"]] == ["200", "200", "160", "120", "80", "40"]
    assert s["progress"] == {"done": 0, "total": 23}
    assert all(x is None for st in s["stages"] for x in st["slots"])
    assert s["last_value"] is None


def test_normal_23(conn_env):
    sid = start()
    for stage_i, st in enumerate(snap()["stages"]):
        for k in range(st["required"]):
            feed("M06", f"{Decimal(st['target']) - 1}")
        last = stage_i == len(snap()["stages"]) - 1
        # 단계가 차면 버튼 없이 자동으로 다음 단계(마지막이면 최종 검토)로 넘어간다
        assert snap()["session"]["status"] == ("FINAL_REVIEW" if last else "MEASURING")
    s = snap()
    assert s["session"]["status"] == "FINAL_REVIEW" and s["progress"]["done"] == 23


def test_preload_complete_auto_advances_to_next_stage(conn_env):
    sid = start()
    for _ in range(3):
        feed("M06", "199.8")
    assert snap()["session"]["status"] == "MEASURING"
    feed("M06", "199.9")  # 버튼 없이 바로 다음 단계(최대토크 본측정) 1번 슬롯
    s = snap()
    assert s["progress"]["done"] == 4 and s["queue"] == []
    assert s["stages"][1]["slots"][0]["value"] == "199.9"


def test_fifth_measurement_goes_to_next_stage_when_auto(conn_env):
    sid = start()
    for _ in range(3):
        feed("M06", "200")
    for _ in range(5):
        feed("M06", "197.5")
    s = snap()
    assert s["stages"][1]["slots"][3] is not None
    assert s["stages"][2]["slots"][0] is not None and s["stages"][2]["slots"][1] is None
    assert s["queue"] == []


def test_three_only_blocks_next(conn_env):
    sid = start()
    for _ in range(3):
        feed("M06", "200")
    for _ in range(3):
        feed("M06", "197")
    with pytest.raises(CalibrationError) as e:
        op(machine.next_stage, sid, user())
    assert "1회 부족" in e.value.message


def test_big_deviation_review_and_blocks_next(conn_env):
    sid = start()
    feed("M06", "320")  # 목표 200 대비 60% 차이
    s = snap()
    assert len(s["queue"]) == 1 and s["queue"][0]["status"] == "review" and s["progress"]["done"] == 0
    for _ in range(3):
        feed("M06", "199")
    with pytest.raises(CalibrationError) as e:
        op(machine.next_stage, sid, user())  # 후보 1건 때문에도, 슬롯 부족 때문에도 차단
    # 채택하면 4번째 슬롯이 아닌 3회(preload)이므로 이미 잠김 상태 → 후보 처리 필요
    assert snap()["session"]["status"] == "STAGE_REVIEW"
    with pytest.raises(CalibrationError) as e:
        op(machine.next_stage, sid, user())
    assert e.value.code == "unresolved_candidates"
    op(machine.exclude, snap()["queue"][0]["id"], user(), "렌치 오작동")
    op(machine.next_stage, sid, user())


def test_undo_restores_slot_and_keeps_raw(conn_env):
    sid = start()
    for _ in range(3):
        feed("M06", "200")
    assert snap()["session"]["status"] == "MEASURING"  # 자동 전환됨
    op(machine.undo, sid, user())  # 작업자가 직전 단계의 마지막 기록도 취소 가능
    s = snap()
    assert s["session"]["status"] == "MEASURING" and s["progress"]["done"] == 2 and s["current"]["slot"] == 3
    assert [st["status"] for st in s["stages"]][:2] == ["active", "pending"]
    feed("M06", "200.2")
    assert snap()["progress"]["done"] == 3
    with db.read() as c:
        assert c.execute("SELECT COUNT(*) n FROM raw_events").fetchone()["n"] == 4
        assert c.execute("SELECT COUNT(*) n FROM measurements WHERE status='excluded'").fetchone()["n"] == 1


def test_same_value_four_times_all_recorded(conn_env):
    sid = start()
    for _ in range(3):
        feed("M06", "200")
    for _ in range(4):
        feed("M06", "197.6")
    assert [x["value"] for x in snap()["stages"][1]["slots"]] == ["197.6"] * 4


def test_unassigned_data_kept(conn_env):
    feed("M05", "50")
    s = snap("M05")
    assert s["session"] is None and len(s["unassigned"]) == 1


def test_second_session_same_device_blocked(conn_env):
    start()
    with pytest.raises(CalibrationError) as e:
        start(actor=user(uid=4))
    assert e.value.code == "device_busy"


def test_wrench_exceeds_capacity(conn_env):
    with pytest.raises(CalibrationError) as e:
        start(dev="M03", wrench=WR)  # 20 N·m 장비에 200 N·m 렌치
    assert e.value.code == "range_exceeded"


def test_low_range_warning_needs_confirm(conn_env):
    w = {**WR, "max_torque": "50"}
    with pytest.raises(CalibrationError) as e:
        start(dev="M08", wrench=w)  # 최저 목표 10 < 1000의 10%
    assert e.value.code == "needs_confirm"
    with db.tx() as c:
        machine.start_session(c, device_id="M08", actor=user(), wrench=w, confirm_warnings=True)


def test_unit_conversion_ncm_device(conn_env):
    w = {"asset_number": "T", "max_torque": "0.5", "unit": "N·m"}  # 50 N·cm
    start(dev="M01", wrench=w)
    assert snap("M01")["stages"][1]["target"] == "50"
    assert snap("M01")["device"]["unit"] == "N·cm"


def test_pause_on_disconnect_and_resume_requires_confirm(conn_env):
    sid = start()
    feed("M06", "199")
    connections.set_connected("M06", False, "unplugged")
    assert snap()["session"]["status"] == "PAUSED"
    connections.set_connected("M06", True, "back")
    feed("M06", "199.5")  # 복구 직후 데이터는 검토 큐
    assert snap()["queue"][0]["status"] == "queued" and snap()["progress"]["done"] == 1
    with pytest.raises(CalibrationError) as e:
        op(machine.resume, sid, user(), device_confirmed=False, connected=True)
    assert e.value.code == "confirm_device"
    op(machine.resume, sid, user(), device_confirmed=True, connected=True)
    assert snap()["session"]["status"] == "MEASURING"


def test_other_operator_cannot_modify(conn_env):
    sid = start()
    with pytest.raises(CalibrationError) as e:
        op(machine.undo, sid, user(uid=4))
    assert e.value.code == "forbidden"


def test_version_conflict(conn_env):
    sid = start()
    with pytest.raises(CalibrationError) as e:
        op(machine.pause, sid, user())
        op(machine.resume, sid, user(), expected_version=1)
    assert e.value.code == "version_conflict"


def test_replace_requires_reason_and_keeps_history(conn_env):
    sid = start()
    feed("M06", "320")  # 검토 후보(큰 오차) → 자동 전환 막음
    for _ in range(3):
        feed("M06", "200")
    s = snap()
    cand = s["queue"][0]["id"]
    target = s["stages"][0]["slots"][1]["measurement_id"]
    with pytest.raises(CalibrationError):
        op(machine.replace, cand, target, user(), "")
    op(machine.replace, cand, target, user(), "첫 값이 부정확")
    s = snap()
    assert s["stages"][0]["slots"][1]["value"] == "320" and s["queue"] == []


def test_approve_flow_and_revision(conn_env):
    sid = start()
    for st in snap()["stages"]:
        for _ in range(st["required"]):
            feed("M06", st["target"])
    assert snap()["session"]["status"] == "FINAL_REVIEW"
    with pytest.raises(CalibrationError):
        op(machine.approve, sid, user())  # 작업자는 승인 불가
    admin = user("admin", 1)
    ev = op(machine.approve, sid, admin)
    assert ev["revision"] == 1 and snap()["session"]["status"] == "APPROVED"
    op(machine.reopen_for_revision, sid, admin, "오기 정정")
    ev = op(machine.approve, sid, admin)
    assert ev["revision"] == 2
    with db.read() as c:
        assert [r["status"] for r in c.execute("SELECT status FROM reports ORDER BY revision")] == ["superseded", "approved"]


def test_approve_blocked_incomplete_or_unresolved(conn_env):
    sid = start()
    with pytest.raises(CalibrationError):
        op(machine.approve, sid, user("admin", 1))


def test_append_only(conn_env):
    import sqlite3
    feed("M06", "1")
    with pytest.raises(sqlite3.Error):
        op(lambda c: c.execute("DELETE FROM raw_events"))


def test_new_session_resets_only_that_panel(conn_env):
    sid = start()
    for _ in range(3):
        feed("M06", "200")
    op(machine.abort, sid, user(), "테스트")
    start(dev="M05", wrench={**WR, "max_torque": "100"})
    start()
    assert snap()["progress"]["done"] == 0
    with db.read() as c:
        assert c.execute("SELECT COUNT(*) n FROM measurements WHERE session_id=?", (sid,)).fetchone()["n"] == 3


def test_eight_devices_independent(conn_env):
    sids = {}
    for i in range(1, 9):
        dev = f"M0{i}"
        cap = float(snap(dev)["device"]["capacity"])
        unit = snap(dev)["device"]["unit"]
        sids[dev] = start(dev, {"asset_number": dev, "max_torque": str(cap), "unit": unit}, user(uid=3 + i % 3))
    for dev in sids:
        ingest.handle_frame(dev, frame(dev, snap(dev)["stages"][0]["target"], snap(dev)["device"]["unit"].replace("·", ".")), "sim", "sim")
    for dev in sids:
        assert snap(dev)["progress"]["done"] == 1
        assert snap(dev)["stages"][0]["slots"][0]["value"] == snap(dev)["stages"][0]["target"]


def test_imperial_over_capacity_and_targets(conn_env):
    w = {"asset_number": "T", "max_torque": "100", "unit": "lbf·ft", "prev_report_number": "R-1"}
    start(dev="M06", wrench=w)  # 100 lb·ft = 135.582 N·m
    s = snap("M06")
    assert s["stages"][1]["target"] == "135.582" and s["stages"][1]["target_wrench"] == "100"
    assert s["stages"][2]["target"] == "108.465" and s["stages"][2]["target_wrench"] == "80"
    assert s["session"]["wrench"]["prev_report_number"] == "R-1"
    w2 = {"asset_number": "T2", "max_torque": "150", "unit": "lbf·ft"}
    with pytest.raises(CalibrationError) as e:
        start(dev="M05", wrench=w2)  # 203.4 N·m > 100 N·m 정격
    assert e.value.code == "range_exceeded"


def test_lb_in_units(conn_env):
    from app.calibration.units import convert, normalize_unit
    from decimal import Decimal
    assert normalize_unit("lb/in") == "lbf·in" and normalize_unit("LBF·FT") == "lbf·ft"
    assert round(convert(Decimal(100), "lbf·in", "N·m"), 4) == Decimal("11.2985")
    assert round(convert(Decimal(10), "lbf·in", "N·cm"), 3) == Decimal("112.985")


def test_special_five_points(conn_env):
    start(dev="M06", wrench={**WR, "max_torque": "120"})
    s = snap("M06")
    assert [st["target"] for st in s["stages"]] == ["120", "120", "90", "70", "50", "30"]
    assert [st["target_wrench"] for st in s["stages"]] == ["120", "120", "90", "70", "50", "30"]
    assert s["stages"][4]["pct"] == "41.7" and s["progress"]["total"] == 23


@pytest.mark.parametrize("mx,expect", [("60", ["60", "50", "40", "30", "20"]), ("13", ["13", "11", "9", "7", "5"]),
                                       ("11", ["11", "9", "7", "5", "3"]), ("800", ["800", "700", "600", "400", "200"])])
def test_special_points_table(mx, expect):
    from decimal import Decimal
    from app.calibration import profiles
    assert [str(x) for x in profiles.special_points(Decimal(mx), "N·m")] == expect


def test_non_special_is_even_split(conn_env):
    start(dev="M06", wrench={**WR, "max_torque": "150"})
    assert [st["target"] for st in snap("M06")["stages"]] == ["150", "150", "120", "90", "60", "30"]


def test_recommend_smaller_device_warns(conn_env):
    # 60 N·m 렌치 → 100 N·m(M05) 권장, 200 N·m(M06)로 시작하면 경고
    with pytest.raises(CalibrationError) as e:
        start(dev="M06", wrench={**WR, "max_torque": "60"})
    assert e.value.code == "needs_confirm"
    assert any("M05" in w for w in e.value.data["warnings"])
    with db.tx() as c:
        machine.start_session(c, device_id="M06", actor=user(), wrench={**WR, "max_torque": "60"}, confirm_warnings=True)


def test_recommend_correct_device_no_warning(conn_env):
    # 60 N·m 렌치를 적정 측정기(M05, 100 N·m)로 재면 경고 없음
    start(dev="M05", wrench={**WR, "max_torque": "60"})  # 예외 없이 시작되어야 함


def test_recommend_exact_capacity_match(conn_env):
    # 정확히 정격과 같으면 그 장비가 곧 권장 장비
    start(dev="M06", wrench={**WR, "max_torque": "200"})


def test_recommend_across_unit_boundary(conn_env):
    # 60 N·cm 렌치는 M01(60 N·cm)이 권장. M02(600 N·cm)로 재면 경고.
    with pytest.raises(CalibrationError) as e:
        start(dev="M02", wrench={"asset_number": "T", "max_torque": "60", "unit": "N·cm"})
    assert e.value.code == "needs_confirm" and any("M01" in w for w in e.value.data["warnings"])


def test_new_manufacturers_and_units_roundtrip(conn_env):
    w = {"asset_number": "T", "manufacturer": "CDI", "max_torque": "6", "unit": "kgf·m",
         "min_scale": "0.1", "resolution": "0.01", "prev_report_number": "R-9"}
    with db.tx() as c:  # 6 kgf·m(58.8399 N·m) 은 M05 권장 → M06 에서 시작하려면 확인 필요
        machine.start_session(c, device_id="M06", actor=user(), wrench=w, confirm_warnings=True)
    s = snap("M06")
    assert s["session"]["wrench"]["manufacturer"] == "CDI"
    assert s["session"]["wrench"]["min_scale"] == "0.1" and s["session"]["wrench"]["resolution"] == "0.01"
    assert s["stages"][1]["target"] == "58.84"


def test_additional_unit_conversions(conn_env):
    from app.calibration.units import convert, normalize_unit
    from decimal import Decimal
    assert normalize_unit("kgf.cm") == "kgf·cm" and normalize_unit("GF.CM") == "gf·cm" and normalize_unit("ozf.in") == "ozf·in"
    assert round(convert(Decimal(10), "kgf·cm", "N·cm"), 4) == Decimal("98.0665")
    assert round(convert(Decimal(1), "kgf·m", "N·m"), 5) == Decimal("9.80665")
    assert round(convert(Decimal(16), "ozf·in", "lbf·in"), 3) == Decimal("1.000")


def test_wrench_type_and_style_roundtrip(conn_env):
    w = {**WR, "max_torque": "20", "wrench_type": "토크드라이버", "wrench_style": "Dial"}
    start(dev="M03", wrench=w)
    s = snap("M03")
    assert s["session"]["wrench"]["wrench_type"] == "토크드라이버"
    assert s["session"]["wrench"]["wrench_style"] == "Dial"


def test_review_candidate_blocks_auto_advance_until_resolved(conn_env):
    sid = start()
    feed("M06", "320")
    for _ in range(3):
        feed("M06", "200")
    assert snap()["session"]["status"] == "STAGE_REVIEW"  # 검토 대기가 있으면 자동 전환하지 않는다
    op(machine.exclude, snap()["queue"][0]["id"], user(), "오작동")
    op(machine.next_stage, sid, user())
    assert snap()["session"]["status"] == "MEASURING"


def test_ccw_negative_values_recorded_as_magnitude_raw_keeps_sign(conn_env):
    start()
    for _ in range(3):
        feed("M06", "-200")
    s = snap()
    assert s["progress"]["done"] == 3 and s["queue"] == []
    assert all(x["value"] == "200" for x in s["stages"][0]["slots"])
    feed("M06", "-197.5")
    assert snap()["stages"][1]["slots"][0]["value"] == "197.5"
    with db.read() as c:
        assert c.execute("SELECT COUNT(*) n FROM raw_events WHERE parsed_value LIKE '-%'").fetchone()["n"] == 4


def test_negative_without_session_kept_as_magnitude(conn_env):
    ev = feed("M06", "-50")
    assert ev["kind"] == "unassigned" and ev["value"] == "50"
