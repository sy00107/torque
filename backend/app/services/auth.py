import hashlib
import hmac
import secrets

from ..calibration.machine import CalibrationError, now


def hash_pin(pin: str) -> str:
    salt = secrets.token_hex(8)
    h = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(), 100_000).hex()
    return f"{salt}${h}"


def verify_pin(stored: str | None, pin: str | None) -> bool:
    if not stored:
        return True  # PIN 미설정 사용자
    if not pin:
        return False
    salt, h = stored.split("$")
    cand = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(), 100_000).hex()
    return hmac.compare_digest(cand, h)


def login(conn, user_id: int, pin: str | None) -> str:
    u = conn.execute("SELECT * FROM users WHERE id=? AND active=1", (user_id,)).fetchone()
    if not u or not verify_pin(u["pin_hash"], pin):
        raise CalibrationError("auth_failed", "사용자 또는 PIN이 올바르지 않습니다.", 401)
    token = secrets.token_urlsafe(24)
    conn.execute("INSERT INTO auth_tokens(token,user_id,created_at) VALUES(?,?,?)", (token, u["id"], now()))
    return token


def user_for_token(conn, token: str | None):
    if not token:
        return None
    return conn.execute(
        "SELECT u.id,u.name,u.role FROM auth_tokens t JOIN users u ON u.id=t.user_id WHERE t.token=? AND u.active=1",
        (token,)).fetchone()
