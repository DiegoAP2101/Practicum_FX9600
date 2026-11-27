"""Integration: RFID_DATABASE_URL points to a migrated DB; all test rows roll back."""
import base64
import contextlib
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'remote'))
import app as server


def auth(user, password):
    return {'Authorization': 'Basic ' + base64.b64encode(f'{user}:{password}'.encode()).decode()}


@unittest.skipUnless(os.environ.get('RFID_DATABASE_URL'), 'Requires migrated PostgreSQL')
class AssetTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, RFID_ADMIN_PASSWORD='test-admin', RFID_VIEW_PASSWORD='test-viewer')
        self.env.start()
        self.conn = psycopg.connect(os.environ['RFID_DATABASE_URL'])
        self.conn.execute('BEGIN')
        @contextlib.contextmanager
        def database():
            with self.conn.transaction():
                yield self.conn
        # install() receives a function that looks up psycopg.connect at runtime.
        @contextlib.contextmanager
        def connect(*args, **kwargs):
            with database() as conn:
                yield conn
        self.mock = patch.object(server.psycopg, 'connect', connect)
        self.mock.start()
        self.client = server.app.test_client()
        self.admin = auth('admin', 'test-admin')
        self.viewer = auth('viewer', 'test-viewer')
        import uuid
        self.prefix = 'TEST-' + uuid.uuid4().hex
        self.epc = uuid.uuid4().hex.upper()

    def tearDown(self):
        self.mock.stop()
        self.conn.rollback()
        self.conn.close()
        self.env.stop()

    def create(self, suffix='', epc=None):
        return self.client.post('/api/assets', headers=self.admin, json={
            'inventory_code': self.prefix+suffix, 'name': 'Objeto de prueba',
            'description': '', 'epc': self.epc if epc is None else epc})

    def edit(self, asset, **changes):
        body = {k: asset[k] or '' for k in ('inventory_code','name','description','epc')}
        body.update(version=asset['updated_at'], **changes)
        return self.client.put('/api/assets/'+str(asset['id']), headers=self.admin, json=body)

    def test_permissions_and_validation(self):
        self.assertEqual(self.client.post('/api/assets',headers=self.viewer,json={}).status_code,403)
        self.assertEqual(self.client.post('/api/assets',headers=self.admin,json=[]).status_code,400)
        self.assertEqual(self.create(epc='NOT HEX').status_code,400)
        headers=dict(self.admin, Origin='https://other.example')
        self.assertEqual(self.client.post('/api/assets',headers=headers,json={}).status_code,403)
        self.assertEqual(self.client.get('/api/assets',headers=self.viewer).status_code,200)

    def test_conflict_rolls_back_edit(self):
        first=self.create().get_json()['asset']
        second=self.create('-2', epc='').get_json()['asset']
        conflict=self.edit(second,epc=self.epc,name='No debe persistir')
        self.assertEqual(conflict.status_code,409)
        row=self.conn.execute('SELECT name FROM public.assets WHERE id=%s',(second['id'],)).fetchone()
        self.assertEqual(row[0],second['name'])
        self.assertEqual(self.create().status_code,409)

    def test_reassignment_deactivation_and_stale_edit(self):
        asset=self.create().get_json()['asset']
        changed=self.edit(asset,epc=self.epc+'AA').get_json()['asset']
        self.assertEqual(self.edit(asset,name='Edicion vieja').status_code,409)
        history=self.client.get(f"/api/assets/{asset['id']}/tags",headers=self.viewer).get_json()['tags']
        self.assertEqual(len(history),2)
        self.assertIsNotNone(history[1]['unassigned_at'])
        self.assertEqual(history[1]['unassigned_at'],history[0]['assigned_at'])
        res=self.client.post(f"/api/assets/{asset['id']}/deactivate",headers=self.admin,json={'version':changed['updated_at']})
        self.assertEqual(res.status_code,204)
        self.assertEqual(self.edit(changed,name='No').status_code,409)
        self.assertEqual(self.create('-reuse',epc=self.epc+'AA').status_code,200)
        count=self.conn.execute('SELECT count(*) FROM public.asset_tags WHERE asset_id=%s',(asset['id'],)).fetchone()[0]
        self.assertEqual(count,2)

    def test_remove_tag(self):
        asset=self.create().get_json()['asset']
        res=self.edit(asset,epc='')
        self.assertEqual(res.status_code,200)
        self.assertIsNone(res.get_json()['asset']['epc'])

    def test_history_query_remains_compatible(self):
        from datetime import datetime, timedelta, timezone
        now = datetime.now(timezone.utc)
        response = self.client.get('/api/history', headers=self.viewer, query_string={
            'from': (now-timedelta(hours=1)).isoformat(), 'to': now.isoformat(), 'epc': self.epc})
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(len(data['rows']), len(data['asset_names']))
