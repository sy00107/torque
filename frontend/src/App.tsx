import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { DeviceSnap, LiveEvent, QueueItem, User } from "./types";
import { ApiError, get, getToken, post, setToken } from "./services/api";
import { useLive } from "./services/live";
import { announce, setSpeech } from "./services/speech";
import { isActive, reviewCount } from "./util";
import { Panel, type Actions } from "./components/Panel";
import { Zoom, type Ops } from "./components/Zoom";
import { LoginModal, Modal, ReasonModal, ReplaceModal, ResumeModal, StartModal } from "./components/Modal";
import { SimPanel } from "./components/SimPanel";
import { Settings } from "./pages/Settings";

type ModalState =
  | { t: "login"; then?: () => void }
  | { t: "start"; id: string }
  | { t: "resume"; id: string }
  | { t: "reason"; title: string; hint?: string; chips?: string[]; required?: boolean; submit: (r: string) => void }
  | { t: "replace"; id: string; cand: number }
  | { t: "handover"; sid: number; version: number }
  | null;

function useHash() {
  const [h, setH] = useState(location.hash);
  useEffect(() => { const f = () => setH(location.hash); window.addEventListener("hashchange", f); return () => window.removeEventListener("hashchange", f); }, []);
  return h;
}

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [mode, setMode] = useState<{ simulation: boolean }>({ simulation: false });
  const [modal, setModal] = useState<ModalState>(null);
  const [toast, setToast] = useState<{ text: string; kind: "err" | "ok" } | null>(null);
  const [showSim, setShowSim] = useState(false);
  const [voice, setVoice] = useState(false);
  const [useFs, setUseFs] = useState(false);
  const [scale, setScale] = useState(() => Number(localStorage.getItem("scale") ?? 1));
  const hash = useHash();
  const userRef = useRef<User | null>(null);
  userRef.current = user;
  const zoomId = hash.startsWith("#/device/") ? hash.slice(9) : null;
  const zoomRef = useRef<string | null>(null);
  zoomRef.current = zoomId;
  const page = hash === "#/settings" ? "settings" : "main";

  const onEvent = useCallback((snap: DeviceSnap, ev: LiveEvent) => {
    announce(snap, ev, userRef.current?.id ?? null, zoomRef.current);
  }, []);
  const { devices, online, refresh } = useLive(onEvent);

  useEffect(() => { get("/api/mode").then(setMode).catch(() => {}); }, []);
  useEffect(() => {
    if (getToken()) get<User>("/api/auth/me").then(setUser).catch(() => setUser(null));
  }, []);
  useEffect(() => { document.documentElement.style.setProperty("--scale", String(scale)); localStorage.setItem("scale", String(scale)); }, [scale]);
  useEffect(() => { if (toast) { const t = setTimeout(() => setToast(null), 4500); return () => clearTimeout(t); } }, [toast]);

  const open = (id: string) => {
    location.hash = `#/device/${id}`;
    if (useFs && !document.fullscreenElement) document.documentElement.requestFullscreen?.().catch(() => { /* 앱 내부 확대 유지 */ });
  };
  const close = () => {
    location.hash = "";
    if (document.fullscreenElement) document.exitFullscreen?.().catch(() => {});
  };

  const withUser = (fn: () => void) => { if (user) fn(); else setModal({ t: "login", then: fn }); };
  const run = async (p: Promise<any>, ok?: string) => {
    try { await p; if (ok) setToast({ text: ok, kind: "ok" }); }
    catch (e) {
      const err = e as ApiError;
      if (err.status === 401) { setUser(null); setToast({ text: "로그인이 필요합니다.", kind: "err" }); }
      else setToast({ text: err.message, kind: "err" });
      refresh();
    }
  };
  const ver = (s: DeviceSnap) => ({ version: s.session!.version });

  const ops: Ops & Actions = useMemo(() => ({
    start: (id) => withUser(() => setModal({ t: "start", id })),
    next: (s) => withUser(() => run(post(`/api/sessions/${s.session!.id}/next-stage`, ver(s)))),
    undo: (s) => withUser(() => setModal({ t: "reason", title: "최근 기록 취소", hint: "원본은 삭제되지 않고 제외 상태로 보존됩니다. 슬롯이 비워지면 재측정합니다.", required: false,
      submit: (r) => run(post(`/api/sessions/${s.session!.id}/undo`, ver(s))) })),
    pause: (s) => withUser(() => run(post(`/api/sessions/${s.session!.id}/pause`, { ...ver(s), reason: "작업자 일시정지" }))),
    resume: (s) => withUser(() => setModal({ t: "resume", id: s.device.id })),
    abort: (s) => withUser(() => setModal({ t: "reason", title: "교정 중단", hint: "중단 사유가 기록됩니다. 측정 기록은 보존됩니다.", chips: ["렌치 이상", "장비 이상", "작업 취소"],
      submit: (r) => run(post(`/api/sessions/${s.session!.id}/abort`, { ...ver(s), reason: r })) })),
    approve: (s) => withUser(() => run(post(`/api/sessions/${s.session!.id}/approve`, ver(s)), "승인되었습니다.")),
    reopen: (s) => withUser(() => setModal({ t: "reason", title: "개정 열기", hint: "승인본은 덮어쓰지 않고 재승인 시 새 개정본이 생성됩니다.",
      submit: (r) => run(post(`/api/sessions/${s.session!.id}/reopen`, { reason: r })) })),
    handover: (s) => withUser(() => setModal({ t: "handover", sid: s.session!.id, version: s.session!.version })),
    accept: (q) => withUser(() => run(post(`/api/measurements/${q.id}/accept`, {}))),
    exclude: (q) => withUser(() => setModal({ t: "reason", title: "측정값 제외", hint: "제외 사유가 필요합니다. 원본은 보존됩니다.", chips: ["초과 측정", "오조작", "렌치 미작동", "재측정"],
      submit: (r) => run(post(`/api/measurements/${q.id}/exclude`, { reason: r })) })),
    replace: (s: DeviceSnap, q: QueueItem) => withUser(() => setModal({ t: "replace", id: s.device.id, cand: q.id })),
    open,
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }), [user, useFs]);

  const sum = useMemo(() => ({
    conn: devices.filter((d) => d.device.connected).length,
    run: devices.filter((d) => d.session?.status === "MEASURING").length,
    idle: devices.filter((d) => !isActive(d)).length,
    bad: devices.filter((d) => !d.device.connected).length,
    review: devices.filter((d) => reviewCount(d) > 0).length,
  }), [devices]);

  const zoomSnap = zoomId ? devices.find((d) => d.device.id === zoomId) : undefined;
  const modalSnap = modal && "id" in modal ? devices.find((d) => d.device.id === modal.id) : undefined;

  return (
    <div className="app">
      <header className="top">
        <h1>토크렌치 교정 통합 시스템</h1>
        {mode.simulation && <span className="sim-badge">SIMULATION</span>}
        <div className="sum">
          <span>연결 <b>{sum.conn}/{devices.length || 8}</b></span>
          <span>측정 중 <b className="c-run">{sum.run}</b></span>
          <span>대기 <b>{sum.idle}</b></span>
          <span className={sum.bad ? "alert" : ""}>연결 장애 <b className={sum.bad ? "c-bad" : ""}>{sum.bad}</b></span>
          <span className={sum.review ? "alert" : ""}>검토 필요 <b className={sum.review ? "c-warn" : ""}>{sum.review}</b></span>
          {!online && <span className="alert"><b className="c-bad">서버 연결 끊김 — 재접속 중</b></span>}
        </div>
        <div className="tools">
          <button onClick={() => setScale(Math.max(0.7, +(scale - 0.1).toFixed(1)))} title="글자 축소">A−</button>
          <button onClick={() => setScale(Math.min(1.6, +(scale + 0.1).toFixed(1)))} title="글자 확대">A+</button>
          <button className={voice ? "primary" : ""} onClick={() => { setVoice(!voice); setSpeech(!voice); }} title="음성 안내(작업자 단말)">🔊 음성 {voice ? "켬" : "끔"}</button>
          <label className="check small" title="확대 시 브라우저 전체화면 API 사용(지원되는 환경)"><input type="checkbox" checked={useFs} onChange={(e) => setUseFs(e.target.checked)} />전체화면</label>
          {mode.simulation && <button onClick={() => setShowSim(!showSim)}>시뮬레이터</button>}
          <button onClick={() => (location.hash = page === "settings" ? "" : "#/settings")}>설정</button>
          {user ? (
            <button className="user" onClick={() => { setToken(null); setUser(null); }} title="클릭하면 로그아웃">{user.name} ✕</button>
          ) : <button className="primary" onClick={() => setModal({ t: "login" })}>작업자 선택</button>}
        </div>
      </header>

      {page === "settings" ? (
        <Settings devices={devices} isAdmin={user?.role === "admin"} onBack={() => (location.hash = "")} refresh={refresh} />
      ) : (
        <main className="grid">
          {devices.map((d) => <Panel key={d.device.id} snap={d} act={ops} selected={!!user && d.session?.user_id === user.id && isActive(d)} />)}
        </main>
      )}

      {zoomSnap && <Zoom snap={zoomSnap} ops={ops} user={user} onClose={close} />}
      {showSim && mode.simulation && <SimPanel devices={devices} onClose={() => setShowSim(false)} />}
      {toast && <div className={"toast " + toast.kind}>{toast.text}</div>}

      {modal?.t === "login" && <LoginModal onClose={() => setModal(null)} onDone={(u) => { setUser(u); const then = modal.then; setModal(null); then?.(); }} />}
      {modal?.t === "start" && modalSnap && (
        <StartModal snap={modalSnap} onClose={() => setModal(null)}
          onSubmit={async (body) => { await post("/api/sessions", body); setModal(null); }} />
      )}
      {modal?.t === "resume" && modalSnap && (
        <ResumeModal snap={modalSnap} onClose={() => setModal(null)}
          onSubmit={(c) => { setModal(null); run(post(`/api/sessions/${modalSnap.session!.id}/resume`, { ...ver(modalSnap), device_confirmed: c })); }} />
      )}
      {modal?.t === "reason" && (
        <ReasonModal title={modal.title} hint={modal.hint} chips={modal.chips} required={modal.required} onClose={() => setModal(null)}
          onSubmit={(r) => { const f = modal.submit; setModal(null); f(r); }} />
      )}
      {modal?.t === "replace" && modalSnap && (
        <ReplaceModal snap={modalSnap} candidateId={modal.cand} onClose={() => setModal(null)}
          onSubmit={(target, reason) => { setModal(null); run(post(`/api/measurements/${modal.cand}/replace`, { target_id: target, reason })); }} />
      )}
      {modal?.t === "handover" && <HandoverModal sid={modal.sid} version={modal.version} onClose={() => setModal(null)} run={run} />}
    </div>
  );
}

function HandoverModal({ sid, version, onClose, run }: { sid: number; version: number; onClose: () => void; run: (p: Promise<any>, ok?: string) => void }) {
  const [users, setUsers] = useState<User[]>([]);
  useEffect(() => { get("/api/users").then(setUsers); }, []);
  return (
    <Modal title="작업자 인수인계" onClose={onClose}>
      <div className="user-grid">
        {users.filter((u) => u.role === "operator").map((u) => (
          <button key={u.id} onClick={() => { onClose(); run(post(`/api/sessions/${sid}/handover`, { user_id: u.id, version }), `${u.name}에게 인수인계했습니다.`); }}>{u.name}</button>
        ))}
      </div>
    </Modal>
  );
}
