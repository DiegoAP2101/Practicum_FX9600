import hmac
import os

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
    if not epc or len(epc) > 128:
        return jsonify(error='Indica el EPC completo'), 400
    with database() as conn:
        rows = conn.execute("""
            SELECT pc_time, antenna, rssi_dbm, reads, reader_id
            FROM rfid_readings WHERE epc = %s ORDER BY pc_time DESC LIMIT 100
        """, (epc,)).fetchall()
    return jsonify(rows=[[ts.isoformat(), antenna, rssi, reads, reader]
                         for ts, antenna, rssi, reads, reader in rows])
