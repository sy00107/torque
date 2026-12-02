import { useEffect } from "react";
import type { DeviceSnap, QueueItem, User } from "../types";
import { isActive, kst, stageLabel, stateInfo } from "../util";
import { SlotTable } from "./SlotTable";

export interface Ops {
  start(id: string): void;
  next(s: DeviceSnap): void;
  undo(s: DeviceSnap): void;
  pause(s: DeviceSnap): void;
  resume(s: DeviceSnap): void;
  abort(s: DeviceSnap): void;
  approve(s: DeviceSnap): void;
  reopen(s: DeviceSnap): void;
  handover(s: DeviceSnap): void;
  accept(q: { id: number }): void;
  exclude(q: { id: number }): void;
  replace(s: DeviceSnap, q: QueueItem): void;
}

const QLABEL: Record<string, string> = { review: "검토 필요", excess: "초과", queued: "보관(미할당)" };

export function Zoom({ snap, ops, user, onClose }: { snap: DeviceSnap; ops: Ops; user: User | null; onClose: () => void }) {
  const d = snap.device, s = snap.session;
  const info = stateInfo(snap);
  const active = isActive(snap);
  const mine = !!user && !!s && (user.role !== "operator" || user.id === s.user_id);
  const priv = user && user.role !== "operator";
  const curStage = s && snap.stages[s.current_stage];
  const pct = snap.progress.total ? (snap.progress.done / snap.progress.total) * 100 : 0;

  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);

  const stop = (e: React.MouseEvent) => e.stopPropagation();
  return (
    <div className={"zoom tone-" + info.tone} onDoubleClick={onClose}>
      <div className="z-top" onDoubleClick={onClose}>
        <button onClick={onClose} onDoubleClick={stop}>← 전체 보기 (ESC)</button>
        <h2>{d.id} · {d.capacity} {d.unit} <small>{d.model}</small></h2>
        <div className={"state big " + info.tone}><i />{info.text}</div>
      </div>
      <div className="z-body">
        <div className="z-main">
          <div className="z-big">
            <div>
              <span>{s?.status === "MEASURING" && curStage ? `현재 목표 (${stageLabel(curStage.kind, curStage.ord)}${snap.current?.slot ? ` · ${snap.current.slot}/${curStage.required}회` : ""})` : "현재 목표"}</span>
              <strong>{s?.status === "MEASURING" && curStage ? curStage.target : "—"}<small> {d.unit}</small></strong>
              {s?.status === "MEASURING" && curStage?.target_wrench && s.wrench.unit !== d.unit && (
                <em className="wr-set">렌치 설정값 {curStage.target_wrench} {s.wrench.unit}</em>
              )}
            </div>
            <div>
              <span>최근 측정값</span>
              <strong className="lv">{snap.last_value?.value ?? "—"}<small> {snap.last_value ? d.unit : ""}</small></strong>
            </div>
          </div>
          <div className="z-table" onDoubleClick={stop}><SlotTable snap={snap} big /></div>
          <div className="prog">
            <div className="prog-text"><span>전체 진행률 {snap.progress.done}/{snap.progress.total || 23}</span>
              {s && <span>사전부하 3 + 본측정 20 · 완료색은 합격 의미가 아님</span>}</div>
            <div className="bar"><div style={{ width: `${pct}%` }} /></div>
          </div>
        </div>
        <aside className="z-side" onDoubleClick={stop}>
          <h4>작업 정보</h4>
          {s ? (
            <dl>
              <dt>작업자</dt><dd>{s.user_name}</dd>
              <dt>렌치 관리번호</dt><dd>{s.wrench.asset_number || "—"}</dd>
              <dt>제조사</dt><dd>{s.wrench.manufacturer || "—"}</dd>
              <dt>모델명</dt><dd>{s.wrench.model || "—"}</dd>
              <dt>기기번호</dt><dd>{s.wrench.serial_number || "—"}</dd>
              <dt>이전 성적서</dt><dd>{s.wrench.prev_report_number || "—"}</dd>
              <dt>종류</dt><dd>{s.wrench.wrench_type || "—"}{s.wrench.wrench_style ? ` · ${s.wrench.wrench_style}` : ""}</dd>
              <dt>최대 토크</dt><dd>{s.wrench.max_torque} {s.wrench.unit}</dd>
              <dt>최소눈금</dt><dd>{s.wrench.min_scale ? `${s.wrench.min_scale} ${s.wrench.unit}` : "—"}</dd>
              <dt>분해능</dt><dd>{s.wrench.resolution ? `${s.wrench.resolution} ${s.wrench.unit}` : "—"}</dd>
              <dt>방향</dt><dd>{s.direction ?? "—"}</dd>
              <dt>시작</dt><dd>{kst(s.started_at)}</dd>
              {s.report_revision && <><dt>승인 개정</dt><dd>rev.{s.report_revision}</dd></>}
            </dl>
          ) : <p className="muted">진행 중인 교정이 없습니다.</p>}

          <h4>검토 큐 {snap.queue.length > 0 && <span className="badge-rev">{snap.queue.length}</span>}</h4>
          {snap.queue.length === 0 && <p className="muted">검토 대기 값 없음</p>}
          {snap.queue.map((q) => (
            <div key={q.id} className={"q-item " + q.status}>
              <div><b>{q.value} {d.unit}</b> <em>{QLABEL[q.status]}</em></div>
              <small>{q.reason} · {kst(q.created_at)}</small>
              {mine && (
                <div className="q-btns">
                  <button onClick={() => ops.accept(q)}>채택</button>
                  <button onClick={() => ops.exclude(q)}>제외</button>
                  <button onClick={() => ops.replace(snap, q)} disabled={!snap.stages[s!.current_stage]?.slots.some(Boolean)}>교체</button>
                </div>
              )}
            </div>
          ))}
          {snap.unassigned.length > 0 && (
            <>
              <h4>미할당 수신 <span className="badge-rev">{snap.unassigned.length}</span></h4>
              {snap.unassigned.map((q) => (
                <div key={q.id} className="q-item queued">
                  <div><b>{q.value} {d.unit}</b> <em>세션 없음</em></div>
                  <small>{kst(q.created_at)}</small>
                  {user && <div className="q-btns"><button onClick={() => ops.exclude(q)}>제외 처리</button></div>}
                </div>
              ))}
            </>
          )}

          <h4>작업</h4>
          <div className="z-actions">
            {!active && <button className="primary" onClick={() => ops.start(d.id)} disabled={!d.connected}>새 교정 시작</button>}
            {active && mine && s!.status === "STAGE_REVIEW" && <button className="primary" onClick={() => ops.next(snap)}>다음 단계 확정</button>}
            {active && mine && (s!.status === "MEASURING" || s!.status === "STAGE_REVIEW" || s!.status === "FINAL_REVIEW") && snap.progress.done > 0 && <button onClick={() => ops.undo(snap)}>최근 기록 취소</button>}
            {active && mine && s!.status === "MEASURING" && <button onClick={() => ops.pause(snap)}>일시정지</button>}
            {active && mine && s!.status === "PAUSED" && <button className="primary" onClick={() => ops.resume(snap)}>재개</button>}
            {active && priv && s!.status === "FINAL_REVIEW" && <button className="primary" onClick={() => ops.approve(snap)}>최종 승인</button>}
            {active && !priv && s!.status === "FINAL_REVIEW" && <p className="muted">승인은 검토자/관리자가 수행합니다.</p>}
            {active && mine && <button className="danger" onClick={() => ops.abort(snap)}>교정 중단</button>}
            {active && priv && <button onClick={() => ops.handover(snap)}>작업자 인수인계</button>}
            {s?.status === "APPROVED" && priv && <button onClick={() => ops.reopen(snap)}>개정 열기</button>}
            {s && <a className="btn" href={`/api/sessions/${s.id}/report`}>작업용 기록 Excel</a>}
            {!user && <p className="muted">조작하려면 상단에서 작업자를 선택하세요.</p>}
            {user && s && !mine && <p className="muted">다른 작업자({s.user_name})의 세션입니다. 조회만 가능합니다.</p>}
          </div>
          <p className="muted small">상태는 서버 기준으로 실시간 갱신됩니다. 확대/복귀는 화면만 바꾸며 기록·수신에 영향이 없습니다.</p>
        </aside>
      </div>
    </div>
  );
}
