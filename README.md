# 토크렌치 교정 자동화 시스템 (MVP: 가상 장비 기반)

명세: `docs/torque_calibration_system_v3.md` 기준. 실제 장비 통신/공식 성적서/판정은 **미구현(검증 후 활성화)**.

## 실행
```bash
python3 -m venv .venv && .venv/bin/pip install fastapi "uvicorn[standard]" pyserial openpyxl pytest httpx
cd frontend && npm install && npm run build && cd ..
./run.sh                       # http://localhost:8000  (기본: SIMULATION 모드, 가상 장비 8대)
TORQUE_MODE=serial ./run.sh    # 실장비 모드: 포트 설정 후 원본만 저장(RawCaptureParser)
```
개발용 UI: `cd frontend && npm run dev` (5173, /api·/ws 는 8000 으로 프록시).
테스트: `cd backend && PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONPATH=. ../.venv/bin/python -m pytest`

## 기본 계정 (내부망 전용)
관리자(PIN 기본 `0000`, `TORQUE_ADMIN_PIN` 으로 변경), 검토자, 작업자1~3 (PIN 없음). 운영 전 반드시 변경.

## 화면
- `/` 8개 성적서 패널(4×2). 패널 더블클릭/⤢ 버튼 → 전체 확대, 더블클릭·ESC·버튼으로 복귀.
- `/#/device/M03` 작업자 단말에서 해당 장비 확대 화면 직접 열기.
- `/#/settings` 시리얼 설정, 연결 테스트(수신만), 원시 로그.
- 시뮬레이터(상단 버튼): 정상/분할/큰 오차/동일값/자동/연결 끊기.

## 임시값 / 미구현
- 임시값: 시뮬레이션 모드에서만 검토 후보 범위 25%(실운영 기본은 미설정), 측정기 유효 하한 = 정격 10%(경고만, 설정 화면에서 수정).
- 미구현: Excel 공식 성적서 양식·계산, PDF, 토니치 실제 프로토콜 파서, QR, 풋페달.
