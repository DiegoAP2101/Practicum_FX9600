CREATE TABLE IF NOT EXISTS rfid_readings (
    event_id uuid PRIMARY KEY,
    session_id uuid NOT NULL,
    reader_id text NOT NULL,
    pc_time timestamptz NOT NULL,
    epc text NOT NULL,
    state text NOT NULL,
    antenna smallint NOT NULL,
    reads bigint NOT NULL,
    rssi_dbm smallint NOT NULL,
    phase_deg double precision,
    channel smallint NOT NULL,
    pc text,
    crc text,
    xpc_w1 text,
    xpc_w2 text,
    reader_first_seen_utc timestamptz,
    reader_last_seen_utc timestamptz
);
CREATE INDEX IF NOT EXISTS rfid_readings_epc_time_idx ON rfid_readings (epc, pc_time DESC);

CREATE TABLE IF NOT EXISTS rfid_live (
    id smallint PRIMARY KEY CHECK (id = 1),
    payload jsonb NOT NULL,
    received_at timestamptz NOT NULL
);

CREATE INDEX IF NOT EXISTS rfid_readings_time_event_idx
    ON public.rfid_readings (pc_time DESC, event_id DESC);
