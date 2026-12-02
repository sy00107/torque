export interface Slot { index: number; value: string; measurement_id: number }
export interface Stage {
  id: number; ord: number; kind: "preload" | "main"; pct: string; target: string; target_wrench: string | null;
  required: number; status: string; slots: (Slot | null)[];
}
export interface QueueItem {
  id: number; value: string; status: "review" | "excess" | "queued"; reason: string | null;
  stage_ord: number | null; created_at: string;
}
export interface Wrench {
  asset_number: string | null; manufacturer: string | null; model: string | null;
  serial_number: string | null; prev_report_number: string | null; min_scale: string | null; resolution: string | null; wrench_type: string | null; wrench_style: string | null; max_torque: string; unit: string;
}
export interface Session {
  id: number; status: string; prev_status: string | null; pause_reason: string | null; version: number;
  user_id: number; user_name: string; direction: string | null; standard_name: string | null;
  started_at: string; completed_at: string | null; current_stage: number; report_revision: number | null;
  wrench: Wrench;
}
export interface DeviceSnap {
  device: {
    id: string; model: string; capacity: string; unit: string; connected: boolean;
    connection_detail: string; port: string | null; review_threshold_pct: string | null;
    calibration_due: string | null;
  };
  session: Session | null;
  stages: Stage[];
  last_value: { value: string; unit: string; received_at: string } | null;
  progress: { done: number; total: number };
  queue: QueueItem[];
  unassigned: { id: number; value: string; reason: string; created_at: string }[];
  current: { stage_ord: number; slot: number | null } | null;
}
export interface User { id: number; name: string; role: "operator" | "reviewer" | "admin" }
export interface LiveEvent {
  kind: string; session_id?: number; slot?: number; required?: number; value?: string;
  target?: string; unit?: string; stage_ord?: number; stage_kind?: string; stage_event?: LiveEvent; system?: boolean;
}
