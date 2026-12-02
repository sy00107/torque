import pytest
from fastapi.testclient import TestClient

from app.database import db


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db.configure(tmp_path / "api.db")
    from app import config
    monkeypatch.setattr(config, "BACKUP_DIR", tmp_path / "bk")
    from app.main import app
    with TestClient(app) as c:
        yield c


def login(c, name="작업자1"):
    users = {u["name"]: u for u in c.get("/api/users").json()}
    r = c.post("/api/auth/login", json={"user_id": users[name]["id"]})
    return {"x-token": r.json()["token"]}


def test_full_flow_over_http_and_ws(client):
    c = client
    assert len(c.get("/api/devices").json()) == 8
    h = login(c)
    assert c.post("/api/sessions", json={"device_id": "M06", "wrench": {"asset_number": "TR-1", "max_torque": "200", "unit": "N·m"}}).status_code == 401
    with c.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "snapshot"
        r = c.post("/api/sessions", headers={**h, "Idempotency-Key": "k1"},
                   json={"device_id": "M06", "wrench": {"asset_number": "TR-1", "max_torque": "200", "unit": "N·m"}})
        assert r.status_code == 200, r.text
        sid = r.json()["event"]["session_id"]
        # 같은 멱등성 키 재시도 → 새 세션 만들지 않음
        assert c.post("/api/sessions", headers={**h, "Idempotency-Key": "k1"},
                      json={"device_id": "M06", "wrench": {"asset_number": "TR-1", "max_torque": "200", "unit": "N·m"}}).json()["event"]["session_id"] == sid
        msg = ws.receive_json()
        assert msg["type"] == "device" and msg["device"]["session"]["id"] == sid
        # 동일 장비 다른 작업자 동시 시작 차단
        h2 = login(c, "작업자2")
        r2 = c.post("/api/sessions", headers=h2, json={"device_id": "M06", "wrench": {"asset_number": "TR-2", "max_torque": "200", "unit": "N·m"}})
        assert r2.status_code == 409 and r2.json()["code"] == "device_busy"
        for _ in range(3):
            assert c.post("/api/sim/emit", json={"device_id": "M06", "split": True}).status_code == 200
        d = c.get("/api/devices/M06").json()
        assert d["progress"]["done"] == 3 and d["session"]["status"] == "MEASURING"  # 단계 완료 시 자동 전환
        # 다른 작업자는 수정 불가
        assert c.post(f"/api/sessions/{sid}/undo", headers=h2, json={}).status_code == 403
        assert c.post(f"/api/sessions/{sid}/next-stage", headers=h, json={"version": 1}).status_code == 409
    assert c.get(f"/api/sessions/{sid}/report").status_code == 200
    assert c.get(f"/api/sessions/{sid}").json()["audit"]


def test_asset_number_optional(client):
    c = client
    h = login(c)
    r = c.post("/api/sessions", headers=h, json={"device_id": "M04", "wrench": {"max_torque": "50", "unit": "N·m"}})
    assert r.status_code == 200, r.text
    assert r.json()["event"]["session_id"]
