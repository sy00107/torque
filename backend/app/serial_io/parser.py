"""프레임 분할 및 파서 어댑터.

토니치 실제 프로토콜은 원시 바이트 확보 전까지 확정하지 않는다.
- RawCaptureParser: 값 해석 없이 원본만 저장 (실장비 기본값)
- SimulationParser: 가상 장비 전용 포맷  'SIM,<장비ID>,<값>,<단위>\\r\\n'
실제 프로토콜 확정 후에는 같은 인터페이스로 어댑터를 추가한다.
"""
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from ..calibration.units import normalize_unit


class LineFramer:
    """바이트 스트림을 구분자 단위 프레임으로 분할. 분할/합쳐진 수신을 모두 처리한다."""

    def __init__(self, delimiter: bytes = b"\r\n", max_len: int = 4096):
        self.delimiter, self.max_len, self.buf = delimiter, max_len, b""

    def feed(self, data: bytes) -> list[bytes]:
        self.buf += data
        frames = []
        while True:
            i = self.buf.find(self.delimiter)
            if i < 0:
                break
            frame, self.buf = self.buf[:i], self.buf[i + len(self.delimiter):]
            if frame:
                frames.append(frame)
        if len(self.buf) > self.max_len:  # 구분자 없는 쓰레기 데이터 방어: 버리지 않고 하나의 프레임으로 내보냄
            frames.append(self.buf)
            self.buf = b""
        return frames


def decode_delimiter(text: str | None) -> bytes:
    if not text:
        return b"\r\n"
    return text.encode().decode("unicode_escape").encode("latin-1")


@dataclass
class ParseResult:
    status: str            # ok | unparsed | error
    value: Decimal | None = None
    unit: str | None = None
    detail: str | None = None


class RawCaptureParser:
    name = "raw"

    def parse(self, frame: bytes) -> ParseResult:
        return ParseResult("unparsed", detail="프로토콜 미확정: 원본만 저장")


_SIM = re.compile(r"^SIM,([A-Za-z0-9]+),([-+]?\d+(?:\.\d+)?),([^,\s]+)$")


class SimulationParser:
    name = "sim"

    def parse(self, frame: bytes) -> ParseResult:
        try:
            text = frame.decode("ascii").strip()
        except UnicodeDecodeError:
            return ParseResult("error", detail="ASCII 아님")
        m = _SIM.match(text)
        if not m:
            return ParseResult("error", detail="형식 불일치")
        try:
            val = Decimal(m.group(2))
        except InvalidOperation:
            return ParseResult("error", detail="숫자 오류")
        unit = normalize_unit(m.group(3))
        if unit is None:
            return ParseResult("error", detail=f"알 수 없는 단위 {m.group(3)}")
        return ParseResult("ok", val, unit)


# 토니치 실측(2026-12-01, 2400 8N1): 'RE,0446, 014.00,-,--'  → RE,<측정번호>,<값>,<?>,<?>
# 단위는 줄에 없으므로 None 으로 두고 장비 등록 단위를 따른다. 뒤 두 필드는 의미 미확인이라 무시한다.
_TONICHI = re.compile(r"^RE,\s*(\d+)\s*,\s*([-+]?\s*\d+(?:\.\d+)?)\s*(?:,.*)?$")


class TonichiParser:
    name = "tonichi"

    def parse(self, frame: bytes) -> ParseResult:
        try:
            text = frame.decode("ascii").strip()
        except UnicodeDecodeError:
            return ParseResult("error", detail="ASCII 아님")
        m = _TONICHI.match(text)
        if not m:
            return ParseResult("error", detail="형식 불일치")
        try:
            return ParseResult("ok", Decimal(re.sub(r"\s+", "", m.group(2))), None)
        except InvalidOperation:
            return ParseResult("error", detail="숫자 오류")


PARSERS = {"raw": RawCaptureParser(), "sim": SimulationParser(), "tonichi": TonichiParser()}


def get_parser(name: str | None):
    return PARSERS.get(name or "raw", PARSERS["raw"])
