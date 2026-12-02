import { useEffect, useState } from "react";
import type { DeviceSnap, User } from "../types";
import { get, login } from "../services/api";
import { stageLabel } from "../util";

export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); onClose(); } };
    window.addEventListener("keydown", h, true);
    return () => window.removeEventListener("keydown", h, true);
  }, [onClose]);
  return (
    <div className="modal-bg" onMouseDown={onClose} onDoubleClick={(e) => e.stopPropagation()}>
      <div className="modal" onMouseDown={(e) => e.stopPropagation()}>
        <h3>{title}</h3>
        {children}
      </div>
    </div>
  );
}

export function LoginModal({ onDone, onClose }: { onDone: (u: User) => void; onClose: () => void }) {
  const [users, setUsers] = useState<(User & { has_pin: boolean })[]>([]);
  const [uid, setUid] = useState<number | null>(null);
  const [pin, setPin] = useState("");
  const [err, setErr] = useState("");
  useEffect(() => { get("/api/users").then(setUsers); }, []);
  const u = users.find((x) => x.id === uid);
  const go = async () => {
    try { onDone(await login(uid!, pin || undefined)); } catch (e: any) { setErr(e.message); }
  };
  return (
    <Modal title="작업자 확인" onClose={onClose}>
      <div className="user-grid">
        {users.map((x) => (
          <button key={x.id} className={uid === x.id ? "primary" : ""} onClick={() => { setUid(x.id); setErr(""); }}>
            {x.name}<small>{x.role === "admin" ? "관리자" : x.role === "reviewer" ? "검토자" : "작업자"}</small>
          </button>
        ))}
      </div>
      {u?.has_pin && <input type="password" placeholder="PIN" value={pin} autoFocus onChange={(e) => setPin(e.target.value)} onKeyDown={(e) => e.key === "Enter" && go()} />}
      {err && <p className="err">{err}</p>}
      <div className="m-actions"><button onClick={onClose}>취소</button><button className="primary" disabled={uid === null} onClick={go}>확인</button></div>
    </Modal>
  );
}

export function ReasonModal({ title, hint, chips, required = true, onSubmit, onClose }: {
  title: string; hint?: string; chips?: string[]; required?: boolean; onSubmit: (reason: string) => void; onClose: () => void;
}) {
  const [r, setR] = useState("");
  return (
    <Modal title={title} onClose={onClose}>
      {hint && <p className="hint">{hint}</p>}
      {chips && <div className="chips">{chips.map((c) => <button key={c} onClick={() => setR(c)}>{c}</button>)}</div>}
      <textarea rows={3} autoFocus placeholder="사유 입력" value={r} onChange={(e) => setR(e.target.value)} />
      <div className="m-actions">
        <button onClick={onClose}>취소</button>
        <button className="primary" disabled={required && !r.trim()} onClick={() => onSubmit(r.trim())}>확인</button>
      </div>
    </Modal>
  );
}

export function ReplaceModal({ snap, candidateId, onSubmit, onClose }: {
  snap: DeviceSnap; candidateId: number; onSubmit: (targetId: number, reason: string) => void; onClose: () => void;
}) {
  const cand = snap.queue.find((q) => q.id === candidateId)!;
  const curOrd = snap.session!.current_stage;
  const options = snap.stages.filter((s) => s.ord === curOrd).flatMap((s) =>
    s.slots.filter(Boolean).map((x) => ({ id: x!.measurement_id, label: `${stageLabel(s.kind, s.ord)} ${x!.index}회 (${x!.value})` })));
  const [t, setT] = useState<number | null>(options[0]?.id ?? null);
  const [r, setR] = useState("");
  return (
    <Modal title={`${cand.value} 값으로 기존 기록 교체`} onClose={onClose}>
      <p className="hint">결과가 좋은 값만 고르는 용도가 아닙니다. 교체 사유가 감사 이력에 남고 기존 값은 제외 상태로 보존됩니다.</p>
      <select value={t ?? ""} onChange={(e) => setT(Number(e.target.value))}>
        {options.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
      </select>
      <textarea rows={3} placeholder="교체 사유 (필수)" value={r} onChange={(e) => setR(e.target.value)} />
      <div className="m-actions">
        <button onClick={onClose}>취소</button>
        <button className="primary" disabled={!t || !r.trim()} onClick={() => onSubmit(t!, r.trim())}>교체</button>
      </div>
    </Modal>
  );
}

export function ResumeModal({ snap, onSubmit, onClose }: { snap: DeviceSnap; onSubmit: (confirmed: boolean) => void; onClose: () => void }) {
  const conn = snap.session?.pause_reason === "connection";
  const [ok, setOk] = useState(false);
  return (
    <Modal title={`${snap.device.id} 재개`} onClose={onClose}>
      {conn ? (
        <>
          <p className="hint">연결이 끊겼다 복구된 장비입니다. 이 포트에 연결된 장비가 <b>{snap.device.id} ({snap.device.model})</b> 가 맞는지 확인하세요.</p>
          <label className="check"><input type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} /> 장비 식별을 확인했습니다</label>
        </>
      ) : <p className="hint">측정을 재개합니다.</p>}
      <div className="m-actions"><button onClick={onClose}>취소</button>
        <button className="primary" disabled={conn && !ok} onClick={() => onSubmit(ok)}>재개</button></div>
    </Modal>
  );
}

const MAKERS = ["Tohnichi", "Kanon", "Hazet", "Snap-on", "Stahlwille", "Gedore", "Torqueworld", "Tone", "CDI", "Sturtevant Richmont"];
const WRENCH_TYPES = ["토크렌치", "토크드라이버"];
const WRENCH_STYLES = ["Click", "Dial", "Digital", "단능형", "Plate"];
const OTHER = "__other__";
// 렌치 단위(렌치 눈금 기준). 측정기 표시 단위는 장비 단위(N·m / N·cm)로 고정.
const WRENCH_UNITS = ["kgf·cm", "kgf·m", "N·m", "N·cm", "lbf·ft", "lbf·in", "gf·cm", "ozf·in"];
const TO_NM: Record<string, number> = {
  "N·m": 1, "N·cm": 0.01, "kgf·m": 9.80665, "kgf·cm": 0.0980665, "gf·cm": 0.0000980665,
  "lbf·in": 0.1129848290276167, "lbf·ft": 1.3558179483314004, "ozf·in": 0.0070615518216,
};

export function StartModal({ snap, onSubmit, onClose }: {
  snap: DeviceSnap; onSubmit: (body: any) => Promise<void>; onClose: () => void;
}) {
  const d = snap.device;
  const [maker, setMaker] = useState(MAKERS[0]);
  const [makerOther, setMakerOther] = useState("");
  const [f, setF] = useState({ model: "", serial_number: "", asset_number: "", prev_report_number: "", max_torque: "", unit: WRENCH_UNITS[2],
    min_scale: "", resolution: "", wrench_type: WRENCH_TYPES[0], wrench_style: WRENCH_STYLES[0], direction: "시계방향(CW)", profile: "default" });
  const [profiles, setProfiles] = useState<Record<string, { name: string }>>({});
  const [err, setErr] = useState("");
  const [warn, setWarn] = useState<string[] | null>(null);
  useEffect(() => { get("/api/profiles").then(setProfiles); }, []);
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  const manufacturer = maker === OTHER ? makerOther.trim() : maker;
  const m = Number(f.max_torque);
  const inDev = m > 0 ? (m * TO_NM[f.unit]) / TO_NM[d.unit] : null;
  // 서버 규칙(최대 토크별 지정 5점 / 5분할)과 동일한 5점을 미리보기로 받아온다
  const [pts, setPts] = useState<{ special: boolean; points: string[]; recommended_device: { id: string; capacity: string; unit: string } | null } | null>(null);
  useEffect(() => {
    if (!(m > 0)) { setPts(null); return; }
    const t = setTimeout(() => {
      get(`/api/profiles/points?max_torque=${encodeURIComponent(f.max_torque)}&unit=${encodeURIComponent(f.unit)}`).then(setPts).catch(() => setPts(null));
    }, 250);
    return () => clearTimeout(t);
  }, [f.max_torque, f.unit]);
  const submit = async (confirm: boolean) => {
    try {
      setErr("");
      await onSubmit({ device_id: d.id, direction: f.direction, profile: f.profile, confirm_warnings: confirm,
        wrench: { manufacturer, model: f.model.trim(), serial_number: f.serial_number.trim(), asset_number: f.asset_number.trim(),
          prev_report_number: f.prev_report_number.trim(), min_scale: f.min_scale.trim(), resolution: f.resolution.trim(),
          wrench_type: f.wrench_type, wrench_style: f.wrench_style, max_torque: f.max_torque, unit: f.unit } });
    } catch (e: any) {
      if (e.code === "needs_confirm") setWarn(e.data?.warnings ?? [e.message]); else setErr(e.message);
    }
  };
  return (
    <Modal title={`${d.id} 교정 시작 — 측정기 ${d.capacity} ${d.unit} (${d.model})`} onClose={onClose}>
      <div className="form-grid">
        <label>제조사
          <select value={maker} onChange={(e) => setMaker(e.target.value)}>
            {MAKERS.map((x) => <option key={x} value={x}>{x}</option>)}
            <option value={OTHER}>기타 (직접 입력)</option>
          </select>
        </label>
        <label>{maker === OTHER ? "제조사 직접 입력 *" : "\u00a0"}
          {maker === OTHER ? <input value={makerOther} autoFocus onChange={(e) => setMakerOther(e.target.value)} placeholder="제조사명" /> : <span />}
        </label>
        <label>종류<select value={f.wrench_type} onChange={set("wrench_type")}>{WRENCH_TYPES.map((x) => <option key={x}>{x}</option>)}</select></label>
        <label>방식<select value={f.wrench_style} onChange={set("wrench_style")}>{WRENCH_STYLES.map((x) => <option key={x}>{x}</option>)}</select></label>
        <label>모델명<input value={f.model} onChange={set("model")} /></label>
        <label>기기번호<input value={f.serial_number} onChange={set("serial_number")} /></label>
        <label>관리번호<input value={f.asset_number} onChange={set("asset_number")} /></label>
        <label>이전 성적서 번호<input value={f.prev_report_number} onChange={set("prev_report_number")} /></label>
        <label>렌치 최대 토크 *<input inputMode="decimal" value={f.max_torque} onChange={set("max_torque")} /></label>
        <label>렌치 단위<select value={f.unit} onChange={set("unit")}>{WRENCH_UNITS.map((u) => <option key={u}>{u}</option>)}</select></label>
        <label>최소눈금 ({f.unit})<input inputMode="decimal" value={f.min_scale} onChange={set("min_scale")} /></label>
        <label>분해능 ({f.unit})<input inputMode="decimal" value={f.resolution} onChange={set("resolution")} /></label>
        <label className="wide">방향<select value={f.direction} onChange={set("direction")}><option>시계방향(CW)</option><option>반시계방향(CCW)</option><option>양방향</option></select></label>
        {Object.keys(profiles).length > 1 && (
          <label className="wide">교정 프로파일<select value={f.profile} onChange={set("profile")}>
            {Object.entries(profiles).map(([k, v]) => <option key={k} value={k}>{v.name}</option>)}</select></label>
        )}
      </div>
      {inDev !== null && (
        <p className="hint">
          {pts && <>렌치 설정 5점({f.unit}){pts.special ? " — 지정 5점" : " — 5분할"}: <b>{pts.points.join(" → ")}</b>
            {f.unit !== d.unit && <><br />측정기({d.unit}) 목표: {pts.points.map((x) => +((Number(x) * TO_NM[f.unit]) / TO_NM[d.unit]).toPrecision(6)).join(" → ")}</>}</>}
          <br />측정기 정격 {d.capacity} {d.unit}{inDev > Number(d.capacity) && <b className="err"> · 렌치 최대 토크가 정격 초과</b>}
        </p>
      )}
      {pts?.recommended_device && pts.recommended_device.id !== d.id && (
        <p className="warn-box">⚠ 이 렌치는 <b>{pts.recommended_device.id} ({pts.recommended_device.capacity} {pts.recommended_device.unit})</b>에서 측정하는 것이 적절합니다. {d.id}는 범위가 더 커서 상대 정확도가 떨어질 수 있습니다.</p>
      )}
      {warn && <div className="warn-box">{warn.map((w) => <p key={w}>⚠ {w}</p>)}<button onClick={() => submit(true)}>경고를 확인하고 시작</button></div>}
      {err && <p className="err">{err}</p>}
      <div className="m-actions"><button onClick={onClose}>취소</button>
        <button className="primary" disabled={!f.max_torque || (maker === OTHER && !makerOther.trim())} onClick={() => submit(false)}>교정 시작</button></div>
    </Modal>
  );
}
