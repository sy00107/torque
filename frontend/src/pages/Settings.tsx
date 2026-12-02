import { useEffect, useState } from "react";
import type { DeviceSnap } from "../types";
import { get, post, api } from "../services/api";
import { kst } from "../util";

interface Port { device: string; description: string; vid: number | null; pid: number | null; serial_number: string | null; location: string | null }

export function Settings({ devices, isAdmin, onBack, refresh }: { devices: DeviceSnap[]; isAdmin: boolean; onBack: () => void; refresh: () => void }) {
  const [ports, setPorts] = useState<Port[]>([]);
  const [sel, setSel] = useState(devices[0]?.device.id ?? "M01");
  const [raw, setRaw] = useState<any[]>([]);
  const [test, setTest] = useState<any>(null);
  const [msg, setMsg] = useState("");
  const dev = devices.find((d) => d.device.id === sel)?.device;
  const [form, setForm] = useState<any>({});
  const [cfg, setCfg] = useState<any>({ baudrate: 9600, bytesize: 8, parity: "none", stopbits: 1, rtscts: false, xonxoff: false, delimiter: "\\r\\n", parser: "raw" });

  const loadPorts = () => get("/api/serial/ports").then(setPorts).catch((e) => setMsg(e.message));
  const loadRaw = () => get(`/api/devices/${sel}/raw-events?limit=100`).then(setRaw).catch((e) => setMsg(e.message));
  useEffect(() => { loadPorts(); }, []);
  useEffect(() => { loadRaw(); const t = setInterval(loadRaw, 3000); return () => clearInterval(t); }, [sel]);
  useEffect(() => {
    if (dev) setForm({ port: dev.port ?? "", review_threshold_pct: dev.review_threshold_pct ?? "", calibration_due: dev.calibration_due ?? "" });
  }, [sel, dev?.port]);

  const save = async () => {
    try {
      await api("PUT", `/api/devices/${sel}/config`, { port: form.port || null, usb_serial: form.usb_serial || null, serial_config: cfg,
        review_threshold_pct: form.review_threshold_pct || null, calibration_due: form.calibration_due || null, min_range: form.min_range || null });
      setMsg("저장되었습니다. (포트 변경은 수신기가 자동 재연결합니다)"); refresh();
    } catch (e: any) { setMsg(e.message); }
  };
  const runTest = async () => {
    setTest({ running: true });
    try { setTest(await post("/api/serial/test", { port: form.port, serial_config: cfg, seconds: 4 })); } catch (e: any) { setTest({ ok: false, error: e.message }); }
  };

  return (
    <div className="settings">
      <div className="z-top"><button onClick={onBack}>← 전체 보기</button><h2>시리얼 설정 · 원시 데이터 로그</h2></div>
      {!isAdmin && <p className="err">설정 변경은 관리자 로그인이 필요합니다. (로그 조회는 로그인 필요)</p>}
      {msg && <p className="hint">{msg}</p>}
      <div className="set-grid">
        <section>
          <h4>장비 선택</h4>
          <div className="chips">{devices.map((d) => <button key={d.device.id} className={d.device.id === sel ? "primary" : ""} onClick={() => setSel(d.device.id)}>{d.device.id}</button>)}</div>
          <p className="muted small">{dev?.model} · {dev?.capacity} {dev?.unit} · 상태: {dev?.connected ? "연결됨" : "연결 안 됨"} ({dev?.connection_detail})</p>
          <div className="form-grid">
            <label>포트<input value={form.port ?? ""} onChange={(e) => setForm({ ...form, port: e.target.value })} placeholder="/dev/ttyUSB0 또는 COM3" /></label>
            <label>USB 고유 시리얼(식별용)<input value={form.usb_serial ?? ""} onChange={(e) => setForm({ ...form, usb_serial: e.target.value })} /></label>
            <label>baud<input value={cfg.baudrate} onChange={(e) => setCfg({ ...cfg, baudrate: e.target.value })} /></label>
            <label>data bits<select value={cfg.bytesize} onChange={(e) => setCfg({ ...cfg, bytesize: e.target.value })}><option>7</option><option>8</option></select></label>
            <label>parity<select value={cfg.parity} onChange={(e) => setCfg({ ...cfg, parity: e.target.value })}><option>none</option><option>even</option><option>odd</option></select></label>
            <label>stop bits<select value={cfg.stopbits} onChange={(e) => setCfg({ ...cfg, stopbits: e.target.value })}><option>1</option><option>2</option></select></label>
            <label>줄 구분자<input value={cfg.delimiter} onChange={(e) => setCfg({ ...cfg, delimiter: e.target.value })} /></label>
            <label>파서<select value={cfg.parser} onChange={(e) => setCfg({ ...cfg, parser: e.target.value })}><option value="raw">raw (원본만 저장)</option><option value="sim">sim</option><option value="tonichi">tonichi (RE,번호,값)</option></select></label>
            <label className="check"><input type="checkbox" checked={cfg.rtscts} onChange={(e) => setCfg({ ...cfg, rtscts: e.target.checked })} />RTS/CTS</label>
            <label className="check"><input type="checkbox" checked={cfg.xonxoff} onChange={(e) => setCfg({ ...cfg, xonxoff: e.target.checked })} />XON/XOFF</label>
            <label>검토 후보 범위(%) <small>(비우면 미설정)</small><input value={form.review_threshold_pct ?? ""} onChange={(e) => setForm({ ...form, review_threshold_pct: e.target.value })} /></label>
            <label>측정기 유효 하한<input value={form.min_range ?? ""} placeholder="비우면 미설정" onChange={(e) => setForm({ ...form, min_range: e.target.value })} /></label>
            <label>측정기 교정 만료일<input type="date" value={form.calibration_due ?? ""} onChange={(e) => setForm({ ...form, calibration_due: e.target.value })} /></label>
          </div>
          <div className="m-actions"><button onClick={runTest} disabled={!isAdmin || !form.port}>연결 테스트(수신 4초)</button><button className="primary" onClick={save} disabled={!isAdmin}>저장</button></div>
          <p className="muted small">⚠ 아래 통신 설정은 실장비 확인 전 후보값입니다. 연결 테스트는 수신만 하며 장비로 아무것도 전송하지 않습니다.</p>
          {test && <pre className="rawbox">{test.running ? "수신 중…" : test.ok ? `수신 ${test.bytes} bytes\nHEX: ${test.hex}\nTEXT: ${JSON.stringify(test.text)}` : `실패: ${test.error}`}</pre>}
          <h4>감지된 시리얼 포트</h4>
          <button onClick={loadPorts}>새로고침</button>
          <table className="plain"><thead><tr><th>포트</th><th>설명</th><th>VID:PID</th><th>시리얼</th><th>위치</th></tr></thead>
            <tbody>{ports.map((p) => <tr key={p.device}><td>{p.device}</td><td>{p.description}</td><td>{p.vid?.toString(16)}:{p.pid?.toString(16)}</td><td>{p.serial_number}</td><td>{p.location}</td></tr>)}</tbody></table>
        </section>
        <section>
          <h4>{sel} 원시 수신 로그 (최근 100건)</h4>
          <table className="plain rawtbl"><thead><tr><th>시각(KST)</th><th>HEX</th><th>TEXT</th><th>값</th><th>상태</th></tr></thead>
            <tbody>{raw.map((r) => <tr key={r.id}><td>{kst(r.received_at)}</td><td className="mono">{r.raw_hex}</td><td className="mono">{JSON.stringify(r.text)}</td><td>{r.parsed_value ?? "—"}</td><td>{r.parse_status}</td></tr>)}</tbody></table>
        </section>
      </div>
    </div>
  );
}
