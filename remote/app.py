import hmac
import os
from datetime import datetime, timedelta

import psycopg
from flask import Flask, Response, jsonify, request, send_from_directory
from psycopg.types.json import Jsonb

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 2 * 1024 * 1024


def matches(value, key):
    return hmac.compare_digest(value.encode(), os.environ[key].encode())


@app.before_request
def authorize():
    if request.path == '/api/live' and request.method == 'POST':
        authorization = request.headers.get('Authorization', '')
        if not authorization.startswith('Bearer ') or not matches(authorization[7:],
                       'RFID_PUBLISH_TOKEN'):
            return '', 401
    else:
        credentials = request.authorization
        if not credentials or credentials.type != 'basic' or credentials.username != 'viewer' or not matches(
                credentials.password or '', 'RFID_VIEW_PASSWORD'):
            return Response(status=401, headers={'WWW-Authenticate': 'Basic realm="RFID"'})


@app.after_request
def no_cache(response):
    response.headers['Cache-Control'] = 'no-store'
    return response


def database():
    return psycopg.connect(os.environ['RFID_DATABASE_URL'], connect_timeout=5)


@app.get('/')
def index():
    return send_from_directory(app.root_path, 'index.html')


@app.get('/lab-plan.webp')
def lab_plan():
    return send_from_directory(app.root_path, 'lab-plan.webp')


@app.route('/api/live', methods=['GET', 'POST'])
def live():
    if request.method == 'POST':
        payload = request.get_json()
        if not isinstance(payload, dict) or not isinstance(payload.get('status'), dict) or not isinstance(payload.get('tags'), list):
            return '', 400
        with database() as conn:
            conn.execute("""
                INSERT INTO rfid_live (id, payload, received_at) VALUES (1, %s, now())
                ON CONFLICT (id) DO UPDATE SET payload = excluded.payload,
                    received_at = excluded.received_at
            """, (Jsonb(payload),))
        return '', 204
    with database() as conn:
        row = conn.execute('SELECT payload, received_at, now() - received_at > interval \'10 seconds\' FROM rfid_live WHERE id=1').fetchone()
    if row is None:
        return jsonify(snapshot=None, received_at=None, stale=True)
    return jsonify(snapshot=row[0], received_at=row[1].isoformat(), stale=row[2])


@app.get('/api/history')
def history():
    epc = request.args.get('epc', '').strip().upper()
    try:
        start = datetime.fromisoformat(request.args['from'])
        end = datetime.fromisoformat(request.args['to'])
        page = int(request.args.get('page', '0'))
        if start.utcoffset() is None or end.utcoffset() is None:
            raise ValueError
        if not timedelta(0) < end - start <= timedelta(days=7) or not 0 <= page <= 100000:
            raise ValueError
    except (KeyError, ValueError):
        return jsonify(error='Selecciona un intervalo válido de hasta 7 días'), 400
    if len(epc) > 128:
        return jsonify(error='EPC demasiado largo'), 400

    filters = 'WHERE pc_time >= %s AND pc_time < %s'
    params = (start, end)
    if epc:
        filters += ' AND epc = %s'
        params += (epc,)
    with database() as conn:
        rows = conn.execute(f"""
            SELECT pc_time, epc, antenna, rssi_dbm, reads, reader_id
            FROM public.rfid_readings {filters}
            ORDER BY pc_time DESC, event_id DESC LIMIT 101 OFFSET %s
        """, (*params, page * 100)).fetchall()
        route = []
        if epc and page == 0:
            route = conn.execute(f"""
                WITH strongest AS (
                    SELECT DISTINCT ON (reader_id, session_id, bucket)
                        reader_id, session_id, bucket, pc_time, antenna, rssi_dbm
                    FROM (
                        SELECT *, date_bin('3 seconds', pc_time, '1970-01-01 UTC'::timestamptz) AS bucket
                        FROM public.rfid_readings {filters}
                          AND antenna BETWEEN 1 AND 8 AND rssi_dbm >= -70
                    ) readings
                    ORDER BY reader_id, session_id, bucket, rssi_dbm DESC, antenna, pc_time
                ), transitions AS (
                    SELECT *, lag(antenna) OVER history AS previous_antenna,
                        lag(bucket) OVER history AS previous_bucket
                    FROM strongest
                    WINDOW history AS (PARTITION BY reader_id, session_id ORDER BY bucket)
                )
                SELECT pc_time, antenna, reader_id, session_id, previous_bucket IS NULL
                    OR bucket - previous_bucket > interval '3 seconds' AS gap
                FROM transitions
                WHERE previous_bucket IS NULL OR bucket - previous_bucket > interval '3 seconds'
                    OR (ARRAY[1,2,1,2,2,3,2,3])[antenna]
                       <> (ARRAY[1,2,1,2,2,3,2,3])[previous_antenna]
                ORDER BY pc_time, reader_id, session_id LIMIT 501
            """, params).fetchall()
    return jsonify(
        rows=[[ts.isoformat(), *rest] for ts, *rest in rows[:100]],
        more=len(rows) > 100,
        route=[[ts.isoformat(), antenna, reader, str(session), gap]
               for ts, antenna, reader, session, gap in route[:500]],
        route_truncated=len(route) > 500,
    )
