import pytest

from app import config
from app.database import db, seed


@pytest.fixture()
def conn_env(tmp_path, monkeypatch):
    db.configure(tmp_path / "t.db")
    db.init_db()
    seed.seed(force_sim_threshold=True)
    from app.services import connections
    for i in range(1, 9):
        connections._state[f"M0{i}"] = {"connected": True, "detail": "test"}
    yield
