import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("bridge", ROOT / "bridge/llrp_bridge.py")
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


class BridgeTests(unittest.TestCase):
    def test_connection_error_preserved(self):
        from unittest.mock import Mock, patch
        reader = Mock()
        reader.connect.side_effect = TimeoutError("timed out")
        args = ["llrp_bridge.py", "192.168.10.20", "5084", "1", "20", "2"]
        with patch.object(sys, "argv", args), patch("sllurp.llrp.LLRPReaderClient", return_value=reader):
            with self.assertRaisesRegex(RuntimeError, "192.168.10.20:5084: timed out"):
                bridge.main()
        reader.disconnect.assert_not_called()
        reader.remove_disconnected_callback.assert_called_once()
        reader.hard_disconnect.assert_called_once()

    def test_fields(self):
        fields = bridge.tag_fields({"EPC": b"e2801234", "AntennaID": (2,),
                                   "TagSeenCount": 3, "PeakRSSI": -52,
                                   "FirstSeenTimestampUTC": 1_000_000, "C1G2PC": 0x3000})
        self.assertEqual(fields[1:5], ("E2801234", 2, 3, -52))
        self.assertEqual(fields[6], "1970-01-01 00:00:01.000")
        self.assertEqual(fields[8:], ("3000", ""))

    def test_invalid_epc(self):
        with self.assertRaises(ValueError):
            bridge.tag_fields({"EPC": b"bad\tdata"})

    def test_real_decoder(self):
        from sllurp.llrp_proto import decode_TagReportData
        import struct
        report, _ = decode_TagReportData(bytes([0x8d]) + bytes.fromhex("E28012340000000000000000")
                                        + bytes([0x81]) + struct.pack("!H", 2)
                                        + bytes([0x86]) + struct.pack("!b", -52))
        self.assertEqual(bridge.tag_fields(report)[1:5], ("E28012340000000000000000", 2, 1, -52))

    def run_java(self, failure=False):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            (work / "bridge").mkdir()
            config = (ROOT / "config.properties").read_text()
            config += "\nbridge.python=" + sys.executable + "\nreader.timeout.ms=1500\nreader.antennas=2,6\n"
            (work / "config.properties").write_text(config)
            script = 'print("ERROR\\tConexion rechazada", flush=True)\n' if failure else '''import sys
print("READY", flush=True)
for command in sys.stdin:
    if command.strip() == "START":
        print("TAG\\tE2801234\\t2\\t3\\t-52\\t4\\t\\t\\t3000\\t", flush=True)
        print("TAG\\tE2801234\\t6\\t3\\t-65\\t4\\t\\t\\t3000\\t", flush=True)
        print("STARTED", flush=True)
    elif command.strip() == "STOP":
        print("STOPPED", flush=True)
    elif command.strip() == "LEVELS":
        print("LEVELS\\t1000,2000,3000", flush=True)
    elif command.strip() == "POWERS":
        print("POWERS\\t-1,-1,2000,-1,-1,-1,2000", flush=True)
    elif command.startswith("POWER"):
        print("POWER\\t2000", flush=True)
    else:
        break
'''
            (work / "bridge/llrp_bridge.py").write_text(script)
            subprocess.run(["java", "-cp", str(ROOT / "out-linux"), "fx9600demo.LlrpSourceTest"]
                           + (["failure"] if failure else []), cwd=work, check=True, timeout=15)
            if not failure:
                import csv
                with next((work / "capturas").glob("*.csv")).open() as f:
                    rows = list(csv.DictReader(f))
                self.assertEqual(len(rows), 4)
                self.assertEqual(rows[0]["phase_deg"], "")
                self.assertEqual(rows[0]["epc"], "E2801234")

    def test_java_lifecycle_and_csv(self):
        self.run_java()

    def test_java_connection_failure(self):
        self.run_java(failure=True)


if __name__ == "__main__":
    unittest.main()
