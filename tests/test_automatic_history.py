import os
import sys
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'remote'))
from automatic_history import samples, persist_live
import app as server


def snapshot():
    return dict(status=dict(connected=True, reading=True, serverTimeMs=1700000002000),
                tags=[dict(epc='ABC123', firstSeenMs=1700000000000,
                           lastSeenMs=1700000001000, antennaId=1,
                           seenCount=20, peakRssi=-48, channelIndex=0)])


class AutomaticHistoryTests(unittest.TestCase):
    def test_ids_stable_across_retries_and_same_bucket(self):
        state = snapshot()
        first = samples(state)[0]
        state['tags'][0]['lastSeenMs'] += 500
        self.assertEqual(first[0], samples(state)[0][0])
        state['tags'][0]['lastSeenMs'] += 5000
        state['status']['serverTimeMs'] += 5000
        self.assertNotEqual(first[0], samples(state)[0][0])
        self.assertEqual(first[1], samples(state)[0][1])

    def test_stopped_gone_and_stale_are_not_new_readings(self):
        state = snapshot()
        state['status']['reading'] = False
        self.assertEqual(samples(state), [])
        state = snapshot(); state['tags'][0]['state'] = 'Gone'
        self.assertEqual(samples(state), [])
        state = snapshot(); state['status']['serverTimeMs'] += 10000
        self.assertEqual(samples(state), [])

    def test_database_checkpoint_throttles_and_ignores_client_checkpoint(self):
        now = datetime.now(timezone.utc)
        for age, expected in [(1, False), (5, True)]:
            conn = MagicMock()
            conn.execute.return_value.fetchone.return_value = (now, {'_history_saved_at': (now-timedelta(seconds=age)).isoformat()})
            state = snapshot(); state['_history_saved_at'] = 'forged'
            persist_live(conn, state, samples(state))
            self.assertEqual(conn.cursor.return_value.__enter__.return_value.executemany.called, expected)
            saved = conn.execute.call_args.args[1][0].obj
            self.assertNotEqual(saved['_history_saved_at'], 'forged')

    def test_history_failure_propagates_without_live_checkpoint_update(self):
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = (datetime.now(timezone.utc), None)
        conn.cursor.return_value.__enter__.return_value.executemany.side_effect = RuntimeError('db failure')
        with self.assertRaises(RuntimeError):
            persist_live(conn, snapshot(), samples(snapshot()))
        self.assertEqual(conn.execute.call_count, 2)

    def test_endpoint_requires_token_and_rejects_invalid_samples(self):
        with patch.dict(os.environ, RFID_PUBLISH_TOKEN='test'), patch.object(server, 'database') as db:
            client = server.app.test_client()
            self.assertEqual(client.post('/api/live', json=snapshot()).status_code, 401)
            state = snapshot(); state['tags'][0]['seenCount'] = -1
            self.assertEqual(client.post('/api/live', json=state, headers={'Authorization': 'Bearer test'}).status_code, 400)
            for invalid in [None, 123, {'epc': 1}]:
                state = snapshot(); state['tags'] = [invalid]
                self.assertEqual(client.post('/api/live', json=state, headers={'Authorization': 'Bearer test'}).status_code, 400)
            db.assert_not_called()


if __name__ == '__main__':
    unittest.main()
