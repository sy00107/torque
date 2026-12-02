import type { DeviceSnap } from "../types";
import { stageLabel } from "../util";

/** 사전부하 3회 + 본측정 5단계 x 4회 전체 슬롯. 빈 슬롯은 —, 실제 수신값만 채운다. */
export function SlotTable({ snap, big = false }: { snap: DeviceSnap; big?: boolean }) {
  const cur = snap.session?.status === "MEASURING" ? snap.current : null;
  const hasReview = (ord: number) => snap.queue.some((q) => q.stage_ord === ord && q.status === "review");
  return (
    <table className={"slots" + (big ? " big" : "")}>
      <thead>
        <tr>
          <th className="lbl">단계</th>
          <th>목표</th>
          {[1, 2, 3, 4].map((n) => <th key={n}>{n}</th>)}
        </tr>
      </thead>
      <tbody>
        {snap.stages.length === 0 && ["사전부하", "1점", "2점", "3점", "4점", "5점"].map((l) => (
          <tr key={l}>
            <td className="lbl">{l}</td><td className="tg">—</td>
            {[1, 2, 3, 4].map((n) => <td key={n} className="cell">—</td>)}
          </tr>
        ))}
        {snap.stages.map((st) => {
          const isCur = cur?.stage_ord === st.ord;
          return (
            <tr key={st.id} className={(isCur ? "cur " : "") + (hasReview(st.ord) ? "rev " : "")}>
              <td className="lbl">{stageLabel(st.kind, st.ord)}</td>
              <td className="tg">{st.target}</td>
              {[1, 2, 3, 4].map((n) => {
                if (n > st.required) return <td key={n} className="cell na">{big ? "해당 없음" : "·"}</td>;
                const slot = st.slots[n - 1];
                const isNext = isCur && cur?.slot === n;
                return (
                  <td key={n} className={"cell " + (slot ? "done" : "") + (isNext ? " next" : "")}>
                    {slot ? slot.value : "—"}
                  </td>
                );
              })}
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
