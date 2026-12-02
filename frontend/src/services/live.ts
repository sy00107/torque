import { useCallback, useEffect, useRef, useState } from "react";
import type { DeviceSnap, LiveEvent } from "../types";
import { get } from "./api";

/** 서버 스냅샷 + WebSocket 실시간 갱신. 끊기면 재접속 후 서버 스냅샷으로 복구한다. */
export function useLive(onEvent?: (snap: DeviceSnap, ev: LiveEvent) => void) {
  const [devices, setDevices] = useState<DeviceSnap[]>([]);
  const [online, setOnline] = useState(false);
  const cb = useRef(onEvent);
  cb.current = onEvent;

  const refresh = useCallback(async () => {
    try { setDevices(await get<DeviceSnap[]>("/api/devices")); } catch { /* 다음 재시도 */ }
  }, []);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let stop = false;
    let retry = 0;
    const connect = () => {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${location.host}/ws`);
      ws.onopen = () => { retry = 0; setOnline(true); };
      ws.onmessage = (m) => {
        const msg = JSON.parse(m.data);
        if (msg.type === "snapshot") setDevices(msg.devices);
        else if (msg.type === "device") {
          const d: DeviceSnap = msg.device;
          setDevices((prev) => prev.map((p) => (p.device.id === d.device.id ? d : p)));
          if (msg.event) cb.current?.(d, msg.event);
        }
      };
      ws.onclose = () => {
        setOnline(false);
        if (!stop) setTimeout(connect, Math.min(5000, 500 * 2 ** retry++));
      };
    };
    refresh();
    connect();
    return () => { stop = true; ws?.close(); };
  }, [refresh]);

  return { devices, online, refresh };
}
