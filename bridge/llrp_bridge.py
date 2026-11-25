"""Protocolo local por stdin/stdout. Los logs van a stderr; no abre puertos locales."""
import logging
import sys
import threading
from datetime import datetime, timezone

_output_lock = threading.Lock()


def emit(*fields):
    with _output_lock:
        print("\t".join(map(str, fields)), flush=True)


def scalar(value):
    return value[0] if isinstance(value, (tuple, list)) else value


def utc(value):
    if not value:
        return ""
    return datetime.fromtimestamp(scalar(value) / 1_000_000, timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def tag_fields(tag):
    epc = tag.get("EPC", tag.get("EPC-96", b""))
    if isinstance(epc, bytes):
        epc = epc.decode("ascii")
    if not epc or any(c not in "0123456789abcdefABCDEF" for c in epc):
        raise ValueError("EPC invalido")
    return ("TAG", epc.upper(), scalar(tag.get("AntennaID", 0)),
            scalar(tag.get("TagSeenCount", 1)), scalar(tag.get("PeakRSSI", 0)),
            scalar(tag.get("ChannelIndex", 0)), utc(tag.get("FirstSeenTimestampUTC")),
            utc(tag.get("LastSeenTimestampUTC")),
            format(scalar(tag["C1G2PC"]), "X") if "C1G2PC" in tag else "",
            format(scalar(tag["C1G2CRC"]), "X") if "C1G2CRC" in tag else "")


def main():
    from sllurp.llrp import LLRPReaderClient, LLRPReaderConfig, LLRPReaderState as State
    host, port, antennas, power, timeout = sys.argv[1:]
    timeout = float(timeout)
    antennas = [int(a) for a in antennas.split(",")]
    if not antennas or any(a < 1 or a > 8 for a in antennas):
        raise ValueError("reader.antennas debe contener puertos entre 1 y 8")
    power = float(power)
    if not 0 < power <= 30:
        raise ValueError("reader.power.dbm debe estar entre 0 (exclusivo) y 30")
    config = LLRPReaderConfig({
        "start_inventory": False, "reset_on_connect": True, "reconnect": False,
        "antennas": antennas, "tx_power_dbm": power, "report_every_n_tags": 1,
        "keepalive_interval": 5000,
        "tag_content_selector": {
            "EnableROSpecID": False, "EnableSpecIndex": False,
            "EnableInventoryParameterSpecID": False, "EnableAntennaID": True,
            "EnableChannelIndex": True, "EnablePeakRSSI": True,
            "EnableFirstSeenTimestamp": True, "EnableLastSeenTimestamp": True,
            "EnableTagSeenCount": True, "EnableAccessSpecID": False,
            "C1G2EPCMemorySelector": {"EnableCRC": True, "EnablePCBits": True},
        },
    })
    reader = LLRPReaderClient(host, int(port), config)
    ready, started, stopped, lost = (threading.Event() for _ in range(4))
    connections = 0

    def connected(_reader, _state):
        nonlocal connections
        connections += 1
        # Primer CONNECTED: capacidades. Segundo: configuracion y limpieza completas.
        if connections == 2:
            ready.set()

    def reports(_reader, tags):
        try:
            for tag in tags:
                emit(*tag_fields(tag))
        except Exception as exc:
            emit("ERROR", str(exc).replace("\n", " "))
            lost.set()

    def disconnected(_reader):
        lost.set()
        emit("ERROR", "Conexion con la lectora perdida")

    def wait(event):
        if not event.wait(timeout) or lost.is_set():
            raise RuntimeError("La lectora no confirmo la operacion LLRP")

    reader.add_state_callback(State.STATE_CONNECTED, connected)
    reader.add_state_callback(State.STATE_INVENTORYING, lambda *_: started.set())
    reader.add_state_callback(State.STATE_PAUSED, lambda *_: stopped.set())
    reader.add_disconnected_callback(disconnected)
    reader.add_tag_report_callback(reports)
    try:
        reader.connect()
        wait(ready)
        emit("READY")
        for command in sys.stdin:
            command = command.strip()
            if command == "QUIT":
                break
            if command == "START":
                started.clear()
                reader.llrp.resume()
                wait(started)
                emit("STARTED")
            elif command == "STOP":
                stopped.clear()
                reader.llrp.pause()
                wait(stopped)
                emit("STOPPED")
            else:
                raise ValueError("Comando desconocido")
    finally:
        reader.disconnect(timeout=2)
        reader.hard_disconnect()


if __name__ == "__main__":
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
    try:
        main()
    except Exception as exc:
        emit("ERROR", str(exc).replace("\n", " ").replace("\t", " "))
        sys.exit(1)
