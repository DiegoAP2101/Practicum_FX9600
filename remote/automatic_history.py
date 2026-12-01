"""Persist bounded samples of received snapshots in the existing history table."""
import os
import uuid
from datetime import datetime, timezone

INTERVAL_SECONDS = 5
INSERT = """INSERT INTO rfid_readings
    (event_id, session_id, reader_id, pc_time, epc, state, antenna, reads,
     rssi_dbm, channel)
    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    ON CONFLICT (event_id) DO NOTHING"""


def samples(payload):
    status = payload['status']
    if not status.get('connected') or not status.get('reading'):
        return []
    clock = status.get('serverTimeMs')
    if type(clock) is not int or clock <= 0:
        raise ValueError('Falta serverTimeMs del servidor local')
    reader = os.environ.get('RFID_READER_ID', 'fx9600-anahuac')
    rows = []
    if len(payload['tags']) > 5000:
        raise ValueError('Máximo 5000 tags por publicación')
    for tag in payload['tags']:
        if not isinstance(tag, dict) or not isinstance(tag.get('epc'), str):
            raise ValueError('Tag inválido')
        epc = tag['epc'].strip().upper()
        first, last = tag['firstSeenMs'], tag['lastSeenMs']
        antenna, reads, rssi = tag['antennaId'], tag['seenCount'], tag['peakRssi']
        channel = tag.get('channelIndex', 0)
        if not epc or len(epc) > 128 or any(type(v) is not int for v in
                (first, last, antenna, reads, rssi, channel)):
            raise ValueError('Lectura inválida')
        if not (0 < first <= last <= clock and 0 <= antenna <= 8 and
                0 <= reads < 2**63 and -32768 <= rssi <= 32767 and
                -32768 <= channel <= 32767):
            raise ValueError('Lectura fuera de rango')
        if clock - last > 10000 or tag.get('state') == 'Gone':
            continue
        # Stable across retries and Cloud Run restarts; no invented raw readings.
        session = uuid.uuid5(uuid.NAMESPACE_URL, f'rfid:auto:{reader}:{epc}:{first}')
        event = uuid.uuid5(session, str(last // (INTERVAL_SECONDS * 1000)))
        rows.append((event, session, reader, datetime.fromtimestamp(last / 1000,
                    timezone.utc), epc, 'AutoSnapshot', antenna, reads, rssi, channel))
    return rows


def persist_live(conn, payload, rows):
    # A transaction lock also serializes different Cloud Run instances. The
    # checkpoint lives with the existing single-reader live row and rolls back
    # together with history on any failure.
    conn.execute('SELECT pg_advisory_xact_lock(7264349600)')
    now, previous = conn.execute("SELECT now(), (SELECT payload FROM rfid_live WHERE id=1)").fetchone()
    checkpoint = (previous or {}).get('_history_saved_at')
    due = checkpoint is None or (now - datetime.fromisoformat(checkpoint)).total_seconds() >= INTERVAL_SECONDS
    payload = dict(payload)
    payload.pop('_history_saved_at', None)
    if due and rows:
        with conn.cursor() as cursor:
            cursor.executemany(INSERT, rows)
        checkpoint = now.isoformat()
    payload['_history_saved_at'] = checkpoint
    from psycopg.types.json import Jsonb
    conn.execute("""INSERT INTO rfid_live (id, payload, received_at) VALUES (1,%s,%s)
        ON CONFLICT (id) DO UPDATE SET payload=excluded.payload,
        received_at=excluded.received_at""", (Jsonb(payload), now))
