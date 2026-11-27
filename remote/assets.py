"""Catalogo compartido. Las asignaciones cerradas se conservan para el historico."""
import re
import psycopg
from psycopg.rows import dict_row
from flask import Blueprint, jsonify, request

assets = Blueprint('assets', __name__)


def install(app, database):
    def listing(conn, asset_id=None):
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''SELECT a.*, t.epc FROM public.assets a
                LEFT JOIN public.asset_tags t ON t.asset_id=a.id AND t.unassigned_at IS NULL
                WHERE (%s::bigint IS NULL OR a.id=%s) ORDER BY a.name, a.id''', (asset_id, asset_id))
            return [dict(row, created_at=row['created_at'].isoformat(),
                         updated_at=row['updated_at'].isoformat()) for row in cur.fetchall()]

    @assets.get('/api/assets')
    def list_assets():
        with database() as conn:
            return jsonify(assets=listing(conn))

    @assets.get('/api/assets/<int:asset_id>/tags')
    def tag_history(asset_id):
        with database() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''SELECT epc, assigned_at, unassigned_at FROM public.asset_tags
                WHERE asset_id=%s ORDER BY assigned_at DESC, id DESC''', (asset_id,))
            return jsonify(tags=[{k: v.isoformat() if hasattr(v, 'isoformat') else v
                                  for k, v in row.items()} for row in cur.fetchall()])

    @assets.post('/api/assets')
    @assets.put('/api/assets/<int:asset_id>')
    def save_asset(asset_id=None):
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error='Datos de objeto invalidos'), 400
        values = {}
        for key, limit in [('inventory_code', 80), ('name', 120), ('description', 2000), ('epc', 128)]:
            value = data.get(key, '')
            if not isinstance(value, str) or len(value.strip()) > limit:
                return jsonify(error='Campo invalido: ' + key), 400
            values[key] = value.strip()
        values['epc'] = values['epc'].upper()
        if not values['name'] or not values['inventory_code']:
            return jsonify(error='Indica codigo de inventario y nombre'), 400
        if values['epc'] and not re.fullmatch('[0-9A-F]+', values['epc']):
            return jsonify(error='El EPC debe contener solo caracteres hexadecimales'), 400
        if asset_id is not None and not isinstance(data.get('version'), str):
            return jsonify(error='Recarga el objeto antes de editarlo'), 400
        try:
            with database() as conn:
                # Serializa cambios de asignacion, incluso entre objetos diferentes.
                conn.execute('SELECT pg_advisory_xact_lock(9600, 1)')
                if asset_id is None:
                    asset_id = conn.execute('''INSERT INTO public.assets (inventory_code,name,description)
                        VALUES (%s,%s,%s) RETURNING id''',
                        (values['inventory_code'], values['name'], values['description'])).fetchone()[0]
                else:
                    old = conn.execute('SELECT active, updated_at FROM public.assets WHERE id=%s FOR UPDATE', (asset_id,)).fetchone()
                    if old is None:
                        return jsonify(error='Objeto no encontrado'), 404
                    if not old[0]:
                        return jsonify(error='El objeto esta dado de baja'), 409
                    if old[1].isoformat() != data['version']:
                        return jsonify(error='Otro usuario modifico este objeto. Recarga antes de guardar.'), 409
                now = conn.execute('SELECT clock_timestamp()').fetchone()[0]
                conn.execute('''UPDATE public.assets SET inventory_code=%s,name=%s,description=%s,
                    updated_at=%s WHERE id=%s''',
                    (values['inventory_code'], values['name'], values['description'], now, asset_id))
                current = conn.execute('SELECT epc FROM public.asset_tags WHERE asset_id=%s AND unassigned_at IS NULL', (asset_id,)).fetchone()
                if (current[0] if current else '') != values['epc']:
                    conn.execute('UPDATE public.asset_tags SET unassigned_at=%s WHERE asset_id=%s AND unassigned_at IS NULL', (now, asset_id))
                    if values['epc']:
                        conn.execute('INSERT INTO public.asset_tags (asset_id,epc,assigned_at) VALUES (%s,%s,%s)',
                                     (asset_id, values['epc'], now))
                result = listing(conn, asset_id)[0]
            return jsonify(asset=result)
        except psycopg.errors.UniqueViolation:
            return jsonify(error='El codigo de inventario o EPC ya esta asignado a otro objeto.'), 409

    @assets.post('/api/assets/<int:asset_id>/deactivate')
    def deactivate(asset_id):
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not isinstance(data.get('version'), str):
            return jsonify(error='Recarga el objeto antes de darlo de baja'), 400
        with database() as conn:
            conn.execute('SELECT pg_advisory_xact_lock(9600, 1)')
            old = conn.execute('SELECT updated_at FROM public.assets WHERE id=%s FOR UPDATE', (asset_id,)).fetchone()
            if old is None:
                return jsonify(error='Objeto no encontrado'), 404
            if old[0].isoformat() != data['version']:
                return jsonify(error='Otro usuario modifico este objeto. Recarga antes de continuar.'), 409
            now = conn.execute('SELECT clock_timestamp()').fetchone()[0]
            conn.execute('UPDATE public.asset_tags SET unassigned_at=%s WHERE asset_id=%s AND unassigned_at IS NULL', (now, asset_id))
            conn.execute('UPDATE public.assets SET active=false,updated_at=%s WHERE id=%s', (now, asset_id))
        return '', 204

    app.register_blueprint(assets)
