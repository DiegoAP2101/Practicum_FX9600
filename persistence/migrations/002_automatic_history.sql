-- Apply as postgres/owner before deploying automatic snapshot history.
-- No existing rows or tables are changed.
GRANT INSERT ON TABLE public.rfid_readings TO rfid_web;
