import json
import hmac
import os
from datetime import datetime, timedelta
from urllib.parse import urlsplit
from assets import install
from automatic_history import samples, persist_live

import psycopg
from flask import Flask, Response, jsonify, request, send_from_directory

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
        if request.path.startswith('/api/assets') and request.method not in ('GET', 'HEAD', 'OPTIONS'):
            origin = request.headers.get('Origin')
            if origin and urlsplit(origin).netloc != request.host:
                return jsonify(error='Origen no permitido'), 403
            credentials = request.authorization
            if not os.environ.get('RFID_ADMIN_PASSWORD'):
                return jsonify(error='Administracion pendiente de configurar'), 503
            if not credentials or credentials.type != 'basic' or credentials.username != 'admin' or not matches(
                    credentials.password or '', 'RFID_ADMIN_PASSWORD'):
                return jsonify(error='Se requiere la contraseña de administrador'), 403
            return None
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


install(app, database)


@app.post('/api/assets/unlock')
def unlock_assets():
    return '', 204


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
        try:
            rows = samples(payload)
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            return jsonify(error='Formato de lecturas inválido'), 400
        with database() as conn:
            persist_live(conn, payload, rows)
        return '', 204
    with database() as conn:
        row = conn.execute('SELECT payload, received_at, now() - received_at > interval \'10 seconds\' FROM rfid_live WHERE id=1').fetchone()
    if row is None:
        return jsonify(snapshot=None, received_at=None, stale=True)
    return jsonify(snapshot=row[0], received_at=row[1].isoformat(), stale=row[2])


@app.get('/api/history')
def history():
    epc = request.args.get('epc', '').strip().upper()
    query = request.args.get('q', '').strip()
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
    if len(query) > 128:
        return jsonify(error='Búsqueda demasiado larga'), 400
    if len(epc) > 128:
        return jsonify(error='EPC demasiado largo'), 400

    filters = 'WHERE pc_time >= %s AND pc_time < %s'
    params = (start, end)
    if epc:
        filters += ' AND epc = %s'
        params += (epc,)
    if query:
        filters += ''' AND (strpos(lower(r.epc), lower(%s)) > 0 OR EXISTS (
            SELECT 1 FROM public.asset_tags t JOIN public.assets a ON a.id=t.asset_id
            WHERE t.epc=r.epc AND t.assigned_at<=r.pc_time
              AND (t.unassigned_at IS NULL OR t.unassigned_at>r.pc_time)
              AND strpos(lower(a.name), lower(%s)) > 0))'''
        params += (query, query)
    with database() as conn:
        candidates = conn.execute(f'''
            SELECT r.epc, max(assigned.name)
            FROM public.rfid_readings r
            LEFT JOIN LATERAL (
                SELECT a.name FROM public.asset_tags t JOIN public.assets a ON a.id=t.asset_id
                WHERE t.epc=r.epc AND t.assigned_at<=r.pc_time
                  AND (t.unassigned_at IS NULL OR t.unassigned_at>r.pc_time)
                ORDER BY t.assigned_at DESC LIMIT 1
            ) assigned ON true
            {filters} GROUP BY r.epc ORDER BY r.epc LIMIT 201
        ''', params).fetchall()
        rows = conn.execute(f"""
            SELECT pc_time, epc, antenna, rssi_dbm, reads, reader_id, assigned.name, r.state
            FROM public.rfid_readings r
            LEFT JOIN LATERAL (
                SELECT a.name FROM public.asset_tags t JOIN public.assets a ON a.id=t.asset_id
                WHERE t.epc=r.epc AND t.assigned_at<=r.pc_time
                  AND (t.unassigned_at IS NULL OR t.unassigned_at>r.pc_time)
                ORDER BY t.assigned_at DESC LIMIT 1
            ) assigned ON true
            {filters}
            ORDER BY pc_time DESC, event_id DESC LIMIT 101 OFFSET %s
        """, (*params, page * 100)).fetchall()
        asset_names = [row[6] for row in rows[:100]]
        route = []
        events = []
        if epc and page == 0:
            events = conn.execute("""
                (SELECT pc_time, state, antenna, reader_id, session_id FROM public.rfid_readings
                 WHERE epc=%s AND pc_time >= %s AND pc_time < %s
                   AND state LIKE 'ZoneEvent:%%' ORDER BY pc_time, event_id LIMIT 502)
                UNION ALL
                (SELECT pc_time, state, antenna, reader_id, session_id FROM public.rfid_readings
                 WHERE epc=%s AND pc_time < %s AND state LIKE 'ZoneEvent:%%'
                 ORDER BY pc_time DESC, event_id DESC LIMIT 1)
                ORDER BY pc_time
            """, (epc, start, end, epc, start)).fetchall()
            route = conn.execute(f"""
                WITH strongest AS (
                    SELECT DISTINCT ON (reader_id, session_id, bucket)
                        reader_id, session_id, bucket, pc_time, antenna, rssi_dbm
                    FROM (
                        SELECT *, date_bin('3 seconds', pc_time, '1970-01-01 UTC'::timestamptz) AS bucket
                        FROM public.rfid_readings r {filters}
                          AND antenna BETWEEN 1 AND 8 AND rssi_dbm >= -70
                          AND state NOT LIKE 'ZoneEvent:%%'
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
        rows=[[row[0].isoformat(), *row[1:6]] for row in rows[:100]],
        asset_names=asset_names,
        states=[row[7] for row in rows[:100]],
        zone_events=[dict(time=ts.isoformat(), antenna=antenna, reader=reader,
                         session=str(session), baseline=ts < start, **json.loads(state[len('ZoneEvent:'):]))
                     for ts, state, antenna, reader, session in events[:501]],
        zone_events_truncated=len(events) > 501,
        candidates=[dict(epc=row[0], name=row[1]) for row in candidates[:200]],
        candidates_truncated=len(candidates) > 200,
        more=len(rows) > 100,
        route=[[ts.isoformat(), antenna, reader, str(session), gap]
               for ts, antenna, reader, session, gap in route[:500]],
        route_truncated=len(route) > 500,
    )
