SCHEMA = """
CREATE TABLE IF NOT EXISTS devices(
  id TEXT PRIMARY KEY, model TEXT NOT NULL, capacity TEXT NOT NULL, unit TEXT NOT NULL,
  serial_number TEXT, port TEXT, usb_serial TEXT, serial_config TEXT NOT NULL DEFAULT '{}',
  calibration_due TEXT, review_threshold_pct TEXT, min_range TEXT, sort_order INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
  role TEXT NOT NULL CHECK(role IN ('operator','reviewer','admin')),
  pin_hash TEXT, active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS auth_tokens(
  token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS wrenches(
  id INTEGER PRIMARY KEY AUTOINCREMENT, manufacturer TEXT, model TEXT, serial_number TEXT,
  asset_number TEXT, max_torque TEXT NOT NULL, unit TEXT NOT NULL, prev_report_number TEXT,
  min_scale TEXT, resolution TEXT, wrench_type TEXT, wrench_style TEXT
);
CREATE TABLE IF NOT EXISTS sessions(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  device_id TEXT NOT NULL REFERENCES devices(id),
  user_id INTEGER NOT NULL REFERENCES users(id),
  wrench_id INTEGER NOT NULL REFERENCES wrenches(id),
  status TEXT NOT NULL, prev_status TEXT, pause_reason TEXT,
  direction TEXT, standard_name TEXT, profile_name TEXT, profile_snapshot TEXT,
  current_stage INTEGER NOT NULL DEFAULT 0,
  started_at TEXT NOT NULL, completed_at TEXT, version INTEGER NOT NULL DEFAULT 1
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_session_per_device
  ON sessions(device_id) WHERE status NOT IN ('APPROVED','ABORTED');
CREATE TABLE IF NOT EXISTS stages(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id INTEGER NOT NULL REFERENCES sessions(id),
  ord INTEGER NOT NULL, kind TEXT NOT NULL, pct TEXT NOT NULL, target TEXT NOT NULL, target_wrench TEXT,
  required_count INTEGER NOT NULL, status TEXT NOT NULL,
  UNIQUE(session_id, ord)
);
CREATE TABLE IF NOT EXISTS raw_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  device_id TEXT NOT NULL REFERENCES devices(id),
  session_id INTEGER REFERENCES sessions(id),
  received_at TEXT NOT NULL, mono_ns INTEGER,
  raw_hex TEXT NOT NULL, parsed_value TEXT, unit TEXT, parse_status TEXT NOT NULL, source TEXT
);
CREATE TABLE IF NOT EXISTS measurements(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  raw_event_id INTEGER NOT NULL UNIQUE REFERENCES raw_events(id),
  device_id TEXT NOT NULL REFERENCES devices(id),
  session_id INTEGER REFERENCES sessions(id),
  stage_id INTEGER REFERENCES stages(id), slot_index INTEGER,
  value TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('accepted','review','excess','queued','excluded')),
  reason TEXT, decided_by INTEGER REFERENCES users(id), decided_at TEXT, created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS one_accepted_per_slot
  ON measurements(stage_id, slot_index) WHERE status='accepted';
CREATE INDEX IF NOT EXISTS meas_session ON measurements(session_id, status);
CREATE TABLE IF NOT EXISTS audit_logs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, session_id INTEGER, actor_id INTEGER,
  action TEXT NOT NULL, before TEXT, after TEXT, reason TEXT, timestamp TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reports(
  id INTEGER PRIMARY KEY AUTOINCREMENT, session_id INTEGER NOT NULL REFERENCES sessions(id),
  revision INTEGER NOT NULL, template_version TEXT, file_path TEXT, status TEXT NOT NULL,
  approved_by INTEGER REFERENCES users(id), created_at TEXT NOT NULL,
  UNIQUE(session_id, revision)
);
CREATE TABLE IF NOT EXISTS idempotency(
  key TEXT PRIMARY KEY, response TEXT NOT NULL, created_at TEXT NOT NULL
);
-- 원본과 감사 로그는 삭제/수정 불가
CREATE TRIGGER IF NOT EXISTS raw_events_no_update BEFORE UPDATE ON raw_events
  BEGIN SELECT RAISE(ABORT,'raw_events is append-only'); END;
CREATE TRIGGER IF NOT EXISTS raw_events_no_delete BEFORE DELETE ON raw_events
  BEGIN SELECT RAISE(ABORT,'raw_events is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_logs
  BEGIN SELECT RAISE(ABORT,'audit_logs is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_logs
  BEGIN SELECT RAISE(ABORT,'audit_logs is append-only'); END;
CREATE TRIGGER IF NOT EXISTS meas_no_delete BEFORE DELETE ON measurements
  BEGIN SELECT RAISE(ABORT,'measurements are never deleted'); END;
"""
