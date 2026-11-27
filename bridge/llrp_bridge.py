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


def power_entries(reader):
    entries = reader.llrp.capabilities["RegulatoryCapabilities"]["UHFBandCapabilities"]["TransmitPowerLevelTableEntry"]
    return sorted((int(e["TransmitPowerValue"]), int(e["Index"])) for e in entries)


def antenna_powers(reader):
    # -1 identifica puertos no habilitados, no una potencia fisica.
    powers = [-1] * (max(reader.config.antennas) + 1)
    for antenna, index in reader.config.tx_power.items():
        powers[antenna] = round(reader.llrp.tx_power_table[index] * 100)
    return powers


def set_power(reader, antenna, requested, started, wait, state):
    if antenna not in reader.config.antennas:
        raise ValueError("Antena no habilitada")
    applied, index = min(power_entries(reader), key=lambda item: abs(item[0] - requested))
    was_reading = reader.llrp.state == state.STATE_INVENTORYING
    if reader.llrp.state in (state.STATE_INVENTORYING, state.STATE_PAUSED):
        deleted = threading.Event()

        def removed(_state, success, *_):
            if success:
                reader.llrp.setState(state.STATE_CONNECTED)
                deleted.set()

        reader.llrp.stopPolitely(onCompletion=removed)
        wait(deleted)
    reader.llrp.setTxPower({antenna: index})
    reader.llrp.getROSpec(force_new=True)
    if was_reading:
        started.clear()
        reader.llrp.startInventory()
        wait(started)
    return applied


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
    transport_connected = False
    try:
        try:
            reader.connect()
            transport_connected = True
        except OSError as exc:
            raise RuntimeError(f"No se pudo conectar a {host}:{port}: {exc}") from exc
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
            elif command == "LEVELS":
                emit("LEVELS", ",".join(str(value) for value, _ in power_entries(reader)))
            elif command == "POWERS":
                emit("POWERS", ",".join(map(str, antenna_powers(reader))))
            elif command.startswith("POWER\t"):
                _, antenna, requested = command.split("\t")
                applied = set_power(reader, int(antenna), int(requested), started, wait, State)
                emit("POWER", applied)
            else:
                raise ValueError("Comando desconocido")
    finally:
        # El cierre intencional no debe ocultar el error original de conexion.
        reader.remove_disconnected_callback(disconnected)
        try:
            if transport_connected:
                reader.disconnect(timeout=2)
        finally:
            reader.hard_disconnect()


if __name__ == "__main__":
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
    try:
        main()
    except Exception as exc:
        emit("ERROR", str(exc).replace("\n", " ").replace("\t", " "))
        sys.exit(1)
