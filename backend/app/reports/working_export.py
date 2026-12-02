"""작업용 기록 내보내기(.xlsx). 공식 성적서 서식이 아니다. 실제 Excel 양식 확보 후 셀 매핑 방식으로 교체한다."""
import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill


def build(detail: dict) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "작업용 기록"
    s, w, d = detail["session"], detail["wrench"], detail["device"]
    ws["A1"] = "작업용 교정 기록 (공식 성적서 아님 · 합격 판정 없음)"
    ws["A1"].font = Font(bold=True, size=13, color="C0392B")
    info = [("세션", s["id"]), ("상태", s["status"]), ("장비", f"{d['id']} {d['model']} ({d['capacity']} {d['unit']})"),
            ("렌치 관리번호", w["asset_number"]), ("제조사", w["manufacturer"]), ("모델명", w["model"]),
            ("기기번호", w["serial_number"]), ("이전 성적서 번호", w.get("prev_report_number")),
            ("종류", w.get("wrench_type")), ("방식", w.get("wrench_style")),
            ("최소눈금", w.get("min_scale")), ("분해능", w.get("resolution")),
            ("렌치 최대 토크", f"{w['max_torque']} {w['unit']}"), ("방향", s["direction"]),
            ("작업자", detail["user_name"]), ("시작(UTC)", s["started_at"]), ("개정(승인본)", detail.get("report_revision"))]
    for i, (k, v) in enumerate(info, start=3):
        ws.cell(i, 1, k).font = Font(bold=True)
        ws.cell(i, 2, v)
    r = 3 + len(info) + 1
    head = ["구분", "목표 (" + d["unit"] + ")", "1회", "2회", "3회", "4회"]
    for c, h in enumerate(head, start=1):
        cell = ws.cell(r, c, h)
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="DDE3EC")
        cell.alignment = Alignment(horizontal="center")
    for st in detail["stages"]:
        r += 1
        label = "사전부하" if st["kind"] == "preload" else f"{st['ord']}점"
        ws.cell(r, 1, label)
        ws.cell(r, 2, float(st["target"]))
        for i, slot in enumerate(st["slots"], start=3):
            ws.cell(r, i, float(slot["value"]) if slot else None)
    ws.column_dimensions["A"].width = 16
    ws.column_dimensions["B"].width = 34
    ws2 = wb.create_sheet("전체 이벤트")
    ws2.append(["측정ID", "수신(UTC)", "값", "상태", "단계", "슬롯", "사유"])
    for m in detail["measurements"]:
        ws2.append([m["id"], m["received_at"], float(m["value"]), m["status"], m["stage_ord"], m["slot_index"], m["reason"]])
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()
