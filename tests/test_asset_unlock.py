import base64
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'remote'))
import app as server

class UnlockTests(unittest.TestCase):
    def test_unlock_requires_admin_without_database_write(self):
        with patch.dict(os.environ, RFID_ADMIN_PASSWORD='correct'), patch.object(server.psycopg, 'connect') as database:
            client = server.app.test_client()
            for user, password, status in [('admin','wrong',403), ('viewer','correct',403), ('admin','correct',204)]:
                header = 'Basic ' + base64.b64encode(f'{user}:{password}'.encode()).decode()
                self.assertEqual(client.post('/api/assets/unlock', headers={'Authorization':header},json={}).status_code,status)
            database.assert_not_called()
