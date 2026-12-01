"""Persist bounded samples of received snapshots in the existing history table."""
import json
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
        info = tag.get('zoneInfo')
        if info is not None and (not isinstance(info, dict) or
                type(info.get('zone')) is not int or info['zone'] not in (1, 2, 3) or
                type(info.get('ant')) is not int or not 1 <= info['ant'] <= 8 or
                type(info.get('rssi')) not in (int, float) or not -32768 <= info['rssi'] <= 32767):
            raise ValueError('Zona inválida')
        if clock - last > 10000 or tag.get('state') == 'Gone':
            continue
        # Stable across retries and Cloud Run restarts; no invented raw readings.
        session = uuid.uuid5(uuid.NAMESPACE_URL, f'rfid:auto:{reader}:{epc}:{first}')
        event = uuid.uuid5(session, str(last // (INTERVAL_SECONDS * 1000)))
        rows.append((event, session, reader, datetime.fromtimestamp(last / 1000,
                    timezone.utc), epc, 'AutoSnapshot', antenna, reads, rssi, channel))
    return rows


def zone_events(payload, rows, previous):
    """Capture server-assigned zone transitions independently of periodic samples.

    The JSON state is versioned by its prefix; no antenna-to-zone reconstruction.
    The checkpoint is committed atomically with events and survives restarts.
    """
    old = (previous or {}).get('_zone_states', {})
    clock = payload['status'].get('serverTimeMs')
    if type(clock) is not int or clock <= 0:
        return [], {}
    current = {}
    tags = {tag['epc'].strip().upper(): tag for tag in payload['tags'] if isinstance(tag, dict) and isinstance(tag.get('epc'), str)}
    for row in rows:
        tag = tags[row[4]]
        info = tag.get('zoneInfo')
        if info is not None:
            current[row[4]] = dict(zone=info['zone'], session=str(row[1]),
                reader=row[2], antenna=info['ant'], rssi=round(info['rssi']),
                reads=row[7], channel=row[9])
    events = []
    previous_clock = (previous or {}).get('status', {}).get('serverTimeMs', 0)
    interrupted = isinstance(previous_clock, int) and clock - previous_clock > 10000
    for epc in sorted(old.keys() | current.keys()):
        before, after = old.get(epc), current.get(epc)
        same_session = before and after and before['session'] == after['session'] and before['reader'] == after['reader']
        if before and after and same_session and not interrupted and before['zone'] == after['zone']:
            continue
        if after:
            origin = before['zone'] if same_session and not interrupted else None
            kind = 'change' if origin is not None else 'enter'
            target = after['zone']
        else:
            origin, target, kind = before['zone'], None, 'lost'
        reference = after or before
        state = 'ZoneEvent:' + json.dumps(dict(kind=kind, previous_zone=origin, zone=target), separators=(',', ':'))
        session = uuid.UUID(reference['session'])
        event = uuid.uuid5(session, f'zone:{clock}:{state}')
        events.append((event, session, reference['reader'], datetime.fromtimestamp(clock / 1000, timezone.utc),
                      epc, state, reference['antenna'] if after else 0,
                      reference['reads'], reference['rssi'], reference['channel']))
    return events, current


def persist_live(conn, payload, rows):
    # A transaction lock also serializes different Cloud Run instances. The
    # checkpoint lives with the existing single-reader live row and rolls back
    # together with history on any failure.
    conn.execute('SELECT pg_advisory_xact_lock(7264349600)')
    now, previous = conn.execute("SELECT now(), (SELECT payload FROM rfid_live WHERE id=1)").fetchone()
    clock = payload['status'].get('serverTimeMs')
    previous_clock = (previous or {}).get('status', {}).get('serverTimeMs')
    if type(clock) is int and type(previous_clock) is int and clock <= previous_clock:
        return  # Duplicate or out-of-order publication must not reverse a route.
    events, zone_state = zone_events(payload, rows, previous)
    checkpoint = (previous or {}).get('_history_saved_at')
    due = checkpoint is None or (now - datetime.fromisoformat(checkpoint)).total_seconds() >= INTERVAL_SECONDS
    payload = dict(payload)
    payload.pop('_history_saved_at', None)
    pending = events + (rows if due else [])
    if pending:
        with conn.cursor() as cursor:
            cursor.executemany(INSERT, pending)
    if due and rows:
        checkpoint = now.isoformat()
    payload['_zone_states'] = zone_state
    payload['_history_saved_at'] = checkpoint
    from psycopg.types.json import Jsonb
    conn.execute("""INSERT INTO rfid_live (id, payload, received_at) VALUES (1,%s,%s)
        ON CONFLICT (id) DO UPDATE SET payload=excluded.payload,
        received_at=excluded.received_at""", (Jsonb(payload), now))
