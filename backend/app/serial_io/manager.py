"""PySerial 수신기. 포트별 독립 스레드, 타임아웃/재연결/오류 로그.
실제 프로토콜은 원시 바이트 확보 후 파서 어댑터로 추가한다. (기본은 RawCaptureParser: 원본만 저장)
수신 전용: 장비에 어떤 명령도 전송하지 않는다."""
import json
import logging
import threading
import time

import serial
from serial.tools import list_ports

from ..database import db
from ..services import connections, ingest
from .parser import LineFramer, decode_delimiter

log = logging.getLogger("serial")
_threads: dict[str, "PortWorker"] = {}


def list_serial_ports() -> list[dict]:
    return [{"device": p.device, "description": p.description, "vid": p.vid, "pid": p.pid,
             "serial_number": p.serial_number, "location": p.location, "by_id_hwid": p.hwid}
            for p in list_ports.comports()]


def _open_kwargs(cfg: dict) -> dict:
    parity = {"none": serial.PARITY_NONE, "even": serial.PARITY_EVEN, "odd": serial.PARITY_ODD}[str(cfg.get("parity", "none")).lower()]
    return dict(baudrate=int(cfg.get("baudrate", 9600)), bytesize=int(cfg.get("bytesize", 8)), parity=parity,
                stopbits=float(cfg.get("stopbits", 1)), timeout=0.5,
                rtscts=bool(cfg.get("rtscts", False)), xonxoff=bool(cfg.get("xonxoff", False)))


class PortWorker(threading.Thread):
    def __init__(self, device_id: str):
        super().__init__(daemon=True, name=f"serial-{device_id}")
        self.device_id, self.stop_flag = device_id, threading.Event()

    def _load(self):
        with db.read() as conn:
            d = conn.execute("SELECT * FROM devices WHERE id=?", (self.device_id,)).fetchone()
        return d, json.loads(d["serial_config"] or "{}")

    def run(self):
        while not self.stop_flag.is_set():
            d, cfg = self._load()
            if not d["port"]:
                connections.set_connected(self.device_id, False, "포트 미설정")
                self.stop_flag.wait(2)
                continue
            try:
                # 장비 식별: 등록된 USB 고유 시리얼과 다르면 기록을 시작하지 않는다.
                if d["usb_serial"]:
                    match = [p for p in list_ports.comports() if p.device == d["port"]]
                    if not match or match[0].serial_number != d["usb_serial"]:
                        connections.set_connected(self.device_id, False, "USB 시리얼 불일치(장비 식별 확인 필요)")
                        self.stop_flag.wait(2)
                        continue
                with serial.Serial(d["port"], **_open_kwargs(cfg)) as ser:
                    connections.set_connected(self.device_id, True, d["port"])
                    framer = LineFramer(decode_delimiter(cfg.get("delimiter")))
                    while not self.stop_flag.is_set():
                        data = ser.read(256)  # 수신 전용
                        for f in framer.feed(data) if data else []:
                            try:
                                ingest.handle_frame(self.device_id, f, source="serial")
                            except Exception:  # 한 프레임 처리 실패가 수신 스레드를 죽이지 않게 한다.
                                log.exception("%s frame handling failed (raw=%s)", self.device_id, f.hex())
            except (serial.SerialException, OSError) as e:
                log.warning("%s serial error: %s", self.device_id, e)
                self._safe_disconnect(f"통신 오류: {e}")
                self.stop_flag.wait(2)
            except Exception as e:  # 설정 오류(KeyError 등) 등 예상 못 한 오류: 스레드를 살려 두고 재시도
                log.exception("%s worker error", self.device_id)
                self._safe_disconnect(f"내부 오류: {e}")
                self.stop_flag.wait(2)

    def _safe_disconnect(self, detail: str):
        try:
            connections.set_connected(self.device_id, False, detail)
        except Exception:
            log.exception("%s set_connected failed", self.device_id)


def start_all():
    with db.read() as conn:
        ids = [r["id"] for r in conn.execute("SELECT id FROM devices")]
    for i in ids:
        w = PortWorker(i)
        _threads[i] = w
        w.start()


def stop_all():
    for w in _threads.values():
        w.stop_flag.set()


def test_port(port: str, cfg: dict, seconds: float = 3.0) -> dict:
    """연결 테스트: 지정 시간 동안 수신한 원시 바이트만 반환 (아무것도 전송하지 않음)."""
    got = b""
    end = time.time() + min(max(seconds, 0.5), 15)
    try:
        with serial.Serial(port, **_open_kwargs(cfg)) as ser:
            while time.time() < end:
                got += ser.read(256)
    except (serial.SerialException, OSError, ValueError) as e:
        return {"ok": False, "error": str(e), "hex": got.hex()}
    return {"ok": True, "bytes": len(got), "hex": got.hex(), "text": got.decode("latin-1")}
