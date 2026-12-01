"""History search contract: temporal name lookup and individual EPC isolation."""
import base64
import os
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'remote'))
import app as server


class HistorySearchTests(unittest.TestCase):
    def request(self, query, results):
        conn = MagicMock()
        conn.execute.return_value.fetchall.side_effect = results
        with patch.dict(os.environ, RFID_VIEW_PASSWORD='test'), patch.object(server, 'database') as db:
            db.return_value.__enter__.return_value = conn
            response = server.app.test_client().get('/api/history', query_string={
                'from': '2026-12-01T10:00:00Z', 'to': '2026-12-01T11:00:00Z', **query
            }, headers={'Authorization': 'Basic ' + base64.b64encode(b'viewer:test').decode()})
        return response, conn

    def test_partial_name_and_literal_wildcards_are_bound_parameters(self):
        query = "Multímetro_%'"
        response, conn = self.request({'q': query}, [[('ABC', 'Multímetro')], []])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['candidates'], [{'epc': 'ABC', 'name': 'Multímetro'}])
        for call in conn.execute.call_args_list:
            sql, params = call.args
            self.assertNotIn(query, sql)
            self.assertIn('t.assigned_at<=r.pc_time', sql)
            self.assertIn('t.unassigned_at>r.pc_time', sql)
            self.assertIn('strpos(lower(a.name)', sql)
            self.assertIn(query, params)

    def test_individual_route_keeps_time_name_and_epc_filters(self):
        ts = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
        response, conn = self.request({'q': 'Multímetro', 'epc': 'abc'}, [
            [('ABC', 'Multímetro')], [(ts, 'ABC', 1, -50, 3, 'reader', 'Multímetro', 'AutoSnapshot')], [],
            [(ts, 1, 'reader', 'session', True)]])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['route'][0][1], 1)
        sql, params = conn.execute.call_args.args
        self.assertIn('FROM public.rfid_readings r WHERE', sql)
        self.assertIn('AND epc = %s', sql)
        self.assertEqual(params[2:], ('ABC', 'Multímetro', 'Multímetro'))

    def test_candidate_limit_is_explicit(self):
        response, _ = self.request({}, [[(str(i), None) for i in range(201)], []])
        self.assertTrue(response.json['candidates_truncated'])
        self.assertEqual(len(response.json['candidates']), 200)

    def test_invalid_input_does_not_query_database(self):
        for query in [{'q': 'x' * 129}, {'from': 'invalid'}, {'to': '2026-12-10T11:00:00Z'}]:
            response, conn = self.request(query, [])
            self.assertEqual(response.status_code, 400)
            conn.execute.assert_not_called()
