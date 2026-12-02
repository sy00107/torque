import json
from decimal import Decimal

from .. import config

_DEFAULT = {
    "default": {
        "name": "기본 프로파일 (사전부하 3 + 5점 x 4회)",
        "auto_points": True,
        "stages": [
            {"kind": "preload", "pct": 100, "count": 3},
            {"kind": "main", "pct": 100, "count": 4},
            {"kind": "main", "pct": 80, "count": 4},
            {"kind": "main", "pct": 60, "count": 4},
            {"kind": "main", "pct": 40, "count": 4},
            {"kind": "main", "pct": 20, "count": 4},
        ],
    }
}


def load_profiles() -> dict:
    p = config.CONFIG_DIR / "calibration_profiles.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return _DEFAULT


def special_points(w_max: Decimal, w_unit: str) -> list[Decimal] | None:
    """렌치 최대 토크에 대응하는 지정 5점(내림차순). 없으면 None → 퍼센트(5분할) 사용."""
    p = config.CONFIG_DIR / "special_points.json"
    if not p.exists():
        return None
    table = json.loads(p.read_text(encoding="utf-8")).get(w_unit, {})
    key = format(w_max.normalize(), "f")
    pts = table.get(key)
    return [Decimal(str(x)) for x in pts] if pts else None


def get_profile(key: str) -> dict:
    profiles = load_profiles()
    if key not in profiles:
        raise KeyError(key)
    return profiles[key]
