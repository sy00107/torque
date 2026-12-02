// 브라우저 TTS. 사용자 조작 후 활성화해야 동작하는 브라우저가 있어 토글 버튼으로 켠다.
import type { DeviceSnap, LiveEvent } from "../types";

let enabled = false;
export const speechEnabled = () => enabled;
export function setSpeech(on: boolean) {
  enabled = on;
  if (on) speak("음성 안내를 시작합니다");
  else window.speechSynthesis?.cancel();
}

export function speak(text: string) {
  if (!enabled || !("speechSynthesis" in window)) return;
  const u = new SpeechSynthesisUtterance(text);
  u.lang = "ko-KR";
  window.speechSynthesis.speak(u);
}

const unitKo = (u?: string) => (u === "N·cm" ? "뉴턴센티미터" : "뉴턴미터");
const stageLabel = (kind?: string) => (kind === "preload" ? "사전부하" : "본측정");

export function announce(snap: DeviceSnap, ev: LiveEvent, myUserId: number | null, focusDevice: string | null) {
  const mine = snap.session && myUserId !== null && snap.session.user_id === myUserId;
  if (!mine && snap.device.id !== focusDevice) return;
  const id = snap.device.id.replace("M0", "").replace("M", "");
  switch (ev.kind) {
    case "recorded":
      speak(`${ev.slot}회`);
      if (ev.stage_event) speak("단계 완료. 다음 단계를 승인하세요.");
      break;
    case "stage_start":
      speak(`${id}번 장비. ${stageLabel(ev.stage_kind)}. 목표 ${ev.target} ${unitKo(ev.unit)}. ${ev.required}회.`);
      break;
    case "final_review": speak("모든 단계가 끝났습니다. 최종 검토를 진행하세요."); break;
    case "excess": speak("초과 측정값입니다. 검토 대기에 보관했습니다."); break;
    case "review": speak("검토가 필요한 측정값입니다."); break;
    case "queued": speak("검토 큐에 보관된 측정값이 있습니다."); break;
    case "paused": if (ev.system) speak("장비 연결이 끊어져 일시정지했습니다."); break;
    case "undone": speak("최근 기록을 취소했습니다."); break;
  }
}
