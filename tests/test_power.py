import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from test_bridge import bridge
from sllurp.llrp import LLRPClient, LLRPReaderConfig, LLRPReaderState as State


class PowerTests(unittest.TestCase):
    def reader(self, state):
        config = LLRPReaderConfig({'antennas': [2, 6], 'tx_power': {2: 1, 6: 2}})
        client = LLRPClient(config)
        client.tx_power_table = [0, 10, 20, 30]
        client.capabilities = {'RegulatoryCapabilities': {'UHFBandCapabilities': {
            'TransmitPowerLevelTableEntry': [
                {'Index': 1, 'TransmitPowerValue': 1000},
                {'Index': 2, 'TransmitPowerValue': 2000},
                {'Index': 3, 'TransmitPowerValue': 3000}]}}}
        client.state = state
        client.stopPolitely = Mock(side_effect=lambda onCompletion: onCompletion(state, True))
        client.setState = lambda value: setattr(client, 'state', value)
        client.getROSpec = Mock()
        client.startInventory = Mock()
        return SimpleNamespace(config=config, llrp=client)

    def test_active_power_change_waits_and_resumes(self):
        reader = self.reader(State.STATE_INVENTORYING)
        started = threading.Event()
        reader.llrp.startInventory.side_effect = started.set
        def wait(event):
            self.assertTrue(event.is_set())
        applied = bridge.set_power(reader, 2, 2150, started, wait, State)
        self.assertEqual(applied, 2000)
        self.assertEqual(bridge.antenna_powers(reader), [-1, -1, 2000, -1, -1, -1, 2000])
        reader.llrp.stopPolitely.assert_called_once()
        reader.llrp.getROSpec.assert_called_once_with(force_new=True)
        reader.llrp.startInventory.assert_called_once()

    def test_paused_change_does_not_start_inventory(self):
        reader = self.reader(State.STATE_PAUSED)
        bridge.set_power(reader, 6, 2900, threading.Event(), lambda event: self.assertTrue(event.is_set()), State)
        self.assertEqual(reader.config.tx_power[6], 3)
        reader.llrp.startInventory.assert_not_called()
        reader.llrp.getROSpec.assert_called_once_with(force_new=True)

    def test_disabled_antenna_rejected_without_mutation(self):
        reader = self.reader(State.STATE_INVENTORYING)
        with self.assertRaises(ValueError):
            bridge.set_power(reader, 1, 2000, threading.Event(), Mock(), State)
        reader.llrp.stopPolitely.assert_not_called()
