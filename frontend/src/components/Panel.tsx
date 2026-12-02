import type { DeviceSnap } from "../types";
import { isActive, reviewCount, stateInfo } from "../util";
import { SlotTable } from "./SlotTable";

export interface Actions {
  start(deviceId: string): void;
  next(s: DeviceSnap): void;
  pause(s: DeviceSnap): void;
  resume(s: DeviceSnap): void;
  open(deviceId: string): void;
}

export function Panel({ snap, act, selected }: { snap: DeviceSnap; act: Actions; selected?: boolean }) {
  const d = snap.device, s = snap.session;
  const info = stateInfo(snap);
  const rc = reviewCount(snap);
  const pct = snap.progress.total ? (snap.progress.done / snap.progress.total) * 100 : 0;
  const stop = (e: React.MouseEvent) => e.stopPropagation(); // 버튼 더블클릭은 확대 이벤트로 전파하지 않는다
  const st = s?.status;

  let primary: [string, () => void] = ["교정 시작", () => act.start(d.id)];
  let secondary: [string, () => void] | null = null;
  if (s && isActive(snap)) {
    if (st === "MEASURING") { primary = ["상세 보기", () => act.open(d.id)]; secondary = ["일시정지", () => act.pause(snap)]; }
    else if (st === "STAGE_REVIEW") { primary = ["다음 단계", () => act.next(snap)]; secondary = ["상세 검토", () => act.open(d.id)]; }
    else if (st === "FINAL_REVIEW") { primary = ["최종 검토", () => act.open(d.id)]; }
    else if (st === "PAUSED") { primary = ["재개", () => act.resume(snap)]; secondary = ["상세 보기", () => act.open(d.id)]; }
  } else if (s && s.status === "APPROVED") {
    secondary = ["완료 기록 보기", () => act.open(d.id)];
  }
  // 중단된(ABORTED) 세션은 대기 중인 장비와 동일하게 "교정 시작"만 보여준다.
  // 과거 기록은 패널 더블클릭/⤢ 확대로는 계속 조회할 수 있다(감사 목적상 숨기지 않음).

  const cls = ["panel", "tone-" + info.tone, selected ? "sel" : "", rc ? "has-review" : ""].join(" ");
  return (
    <section className={cls} onDoubleClick={() => act.open(d.id)} title="더블클릭: 전체 화면 확대">
      <header className="p-head">
        <div className="p-title">
          <b>{d.capacity} {d.unit}</b>
          <span className="id">{d.id} · {d.model}</span>
        </div>
        <button className="icon" onClick={(e) => { stop(e); act.open(d.id); }} onDoubleClick={stop} aria-label="확대" title="확대">⤢</button>
      </header>
      <div className={"state " + info.tone}><i />{info.text}{rc > 0 && <span className="badge-rev">검토 {rc}</span>}</div>
      <div className="p-meta">
        <div><span>작업자</span><b>{s?.user_name ?? "—"}</b></div>
        <div><span>관리번호</span><b>{s?.wrench.asset_number ?? "—"}</b></div>
      </div>
      <div className="last">
        <span>최근 측정값</span>
        <strong>{snap.last_value ? snap.last_value.value : "—"}<small>{snap.last_value ? ` ${d.unit}` : ""}</small></strong>
      </div>
      <SlotTable snap={snap} />
      <div className="prog">
        <div className="prog-text">
          <span>진행률 {snap.progress.done}/{snap.progress.total || 23}</span>
          {s?.status === "MEASURING" && snap.current && snap.stages[snap.current.stage_ord] && (
            <span>다음: {snap.stages[snap.current.stage_ord].target} {d.unit}
              {s.wrench.unit !== d.unit && snap.stages[snap.current.stage_ord].target_wrench ? ` (렌치 ${snap.stages[snap.current.stage_ord].target_wrench} ${s.wrench.unit})` : ""} · {snap.current.slot}회</span>
          )}
        </div>
        <div className="bar"><div style={{ width: `${pct}%` }} /></div>
      </div>
      <footer className="p-actions" onDoubleClick={stop}>
        <button className="primary" onClick={(e) => { stop(e); primary[1](); }} disabled={!d.connected && primary[0] === "교정 시작"}>{primary[0]}</button>
        {secondary && <button onClick={(e) => { stop(e); secondary![1](); }}>{secondary[0]}</button>}
      </footer>
    </section>
  );
}
