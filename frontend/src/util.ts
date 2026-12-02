import type { DeviceSnap } from "./types";

export type Tone = "idle" | "run" | "warn" | "bad" | "done" | "pause";
export function stateInfo(s: DeviceSnap): { text: string; tone: Tone } {
  if (!s.device.connected) return { text: "연결 장애", tone: "bad" };
  const st = s.session?.status;
  if (!st) return { text: "대기 중", tone: "idle" };
  switch (st) {
    case "MEASURING": return { text: "측정 중", tone: "run" };
    case "STAGE_REVIEW": return { text: "단계 확인 대기", tone: "warn" };
    case "FINAL_REVIEW": return { text: "최종 검토", tone: "warn" };
    case "PAUSED": return { text: s.session!.pause_reason === "connection" ? "일시정지(연결 장애)" : "일시정지", tone: "pause" };
    case "APPROVED": return { text: "승인 완료", tone: "done" };
    case "ABORTED": return { text: "대기 중", tone: "idle" };
  }
  return { text: st, tone: "idle" };
}
export const isActive = (s: DeviceSnap) => !!s.session && !["APPROVED", "ABORTED"].includes(s.session.status);
export const stageLabel = (kind: string, ord: number) => (kind === "preload" ? "사전부하" : `${ord}점`);
export function kst(iso?: string | null) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("ko-KR", { timeZone: "Asia/Seoul", hour12: false });
}
export const reviewCount = (s: DeviceSnap) => s.queue.length + s.unassigned.length;
