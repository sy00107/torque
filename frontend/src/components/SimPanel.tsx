import { useEffect, useState } from "react";
import type { DeviceSnap } from "../types";
import { get, post } from "../services/api";

export function SimPanel({ devices, onClose }: { devices: DeviceSnap[]; onClose: () => void }) {
  const [auto, setAuto] = useState<Record<string, boolean>>({});
  const [msg, setMsg] = useState("");
  const [manual, setManual] = useState<Record<string, string>>({});
  useEffect(() => { get("/api/sim/auto").then(setAuto).catch(() => {}); }, []);
  const call = async (path: string, body: any) => {
    try { setMsg(""); await post(path, body); } catch (e: any) { setMsg(e.message); }
  };
  return (
    <div className="sim">
      <div className="sim-head"><b>SIMULATION 제어</b><button onClick={onClose}>닫기</button></div>
      <p className="muted small">가상 장비 전용. 실제 성적서와 무관한 시뮬레이션 데이터입니다.</p>
      {msg && <p className="err">{msg}</p>}
      <table>
        <tbody>
          {devices.map((d) => {
            const id = d.device.id;
            return (
              <tr key={id}>
                <td><b>{id}</b></td>
                <td className="sim-btns">
                  <button onClick={() => call("/api/sim/emit", { device_id: id, kind: "normal" })}>정상</button>
                  <button onClick={() => call("/api/sim/emit", { device_id: id, kind: "normal", split: true })} title="프레임 분할 수신">분할</button>
                  <button onClick={() => call("/api/sim/emit", { device_id: id, kind: "bad" })}>큰 오차</button>
                  <button onClick={() => call("/api/sim/emit", { device_id: id, kind: "dup" })}>동일값</button>
                  <button className={auto[id] ? "primary" : ""} onClick={async () => { const on = !auto[id]; await call("/api/sim/auto", { device_id: id, on }); setAuto({ ...auto, [id]: on }); }}>자동</button>
                  <button className={d.device.connected ? "" : "danger"} onClick={() => call("/api/sim/connect", { device_id: id, connected: !d.device.connected })}>{d.device.connected ? "연결 끊기" : "재연결"}</button>
                  <input placeholder="값" value={manual[id] ?? ""} onChange={(e) => setManual({ ...manual, [id]: e.target.value })} />
                  <button onClick={() => call("/api/sim/emit", { device_id: id, value: manual[id] })}>전송</button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
