#!/usr/bin/env python3
"""서버 없이 터미널에서 시리얼 포트 수신값을 "측정기 화면처럼" 보여주는 스크립트.
줄바꿈(CR/LF) 단위로 묶어 큰 글씨로 보여주고, 그 아래에 원본 바이트를 번호 매겨 보여준다.
장비로 아무것도 전송하지 않는다(수신 전용).

사용법:
  python3 serial_probe.py /dev/ttyUSB0                 # 기본값 9600 8N1, 끝날 때까지(Ctrl+C) 계속 수신
  python3 serial_probe.py /dev/ttyUSB0 2400 7 N 1       # baud data parity stop 직접 지정
  python3 serial_probe.py /dev/ttyUSB0 9600 8 N 1 30    # 30초만 수신하고 종료

측정기 화면의 숫자와 여기 "표시값"이 다르면, 아래 번호 붙은 원본 바이트를 보고
몇 번째 바이트부터가 실제 숫자인지 저한테 알려주면 됩니다.
"""
import sys
import time

import serial

PARITY = {"N": serial.PARITY_NONE, "E": serial.PARITY_EVEN, "O": serial.PARITY_ODD}

if len(sys.argv) < 2:
    print(__doc__)
    sys.exit(1)

port = sys.argv[1]
baud = int(sys.argv[2]) if len(sys.argv) > 2 else 9600
bits = int(sys.argv[3]) if len(sys.argv) > 3 else 8
parity_c = sys.argv[4].upper() if len(sys.argv) > 4 else "N"
parity = PARITY[parity_c]
stop = float(sys.argv[5]) if len(sys.argv) > 5 else 1
seconds = float(sys.argv[6]) if len(sys.argv) > 6 else None  # 기본: Ctrl+C 로 종료

print(f"포트={port} baud={baud} data={bits} parity={parity_c} stop={stop}")
print("측정기에서 측정하세요. (Ctrl+C로 종료)\n")

idx = 0          # 전체 수신 기준 누적 바이트 번호
frame: list[int] = []
frame_start_idx = 0


def flush_frame():
    global frame, frame_start_idx
    if not frame:
        return
    text = "".join(chr(b) if 32 <= b < 127 else "" for b in frame)
    print(f"\n┌─ 표시값(해당 프레임을 글자로 읽은 것) ───────────")
    print(f"│  {text if text else '(출력 가능한 문자 없음)'}")
    print(f"└─ {frame_start_idx}번째~{idx-1}번째 바이트, 총 {len(frame)} bytes ──")
    for i, b in enumerate(frame):
        ch = chr(b) if 32 <= b < 127 else ("\\r" if b == 13 else "\\n" if b == 10 else ".")
        print(f"  [{frame_start_idx + i:>4}] HEX {b:02X}  DEC {b:>3}  {ch}")
    frame = []
    frame_start_idx = idx


try:
    with serial.Serial(port, baudrate=baud, bytesize=bits, parity=parity, stopbits=stop, timeout=0.5) as ser:
        end = time.time() + seconds if seconds else None
        total = 0
        while end is None or time.time() < end:
            chunk = ser.read(256)
            for b in chunk:
                frame.append(b)
                idx += 1
                total += 1
                if b in (13, 10):  # CR 또는 LF 에서 프레임 끊어 바로 보여줌
                    flush_frame()
        flush_frame()
        if total == 0:
            print("\n수신된 데이터가 없습니다. baud/parity/배선을 바꿔서 다시 시도하세요.")
except KeyboardInterrupt:
    flush_frame()
    print("\n종료합니다.")
except serial.SerialException as e:
    print(f"포트 오류: {e}")
    print("포트 이름이 맞는지(`ls /dev/ttyUSB*`), 권한이 있는지(`groups`에 dialout) 확인하세요.")
