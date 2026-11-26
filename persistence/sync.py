"""Envía capturas cerradas a PostgreSQL. Los CSV permanecen en disco."""
import argparse
import csv
import os
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

COLUMNS = ('pc_time', 'epc', 'state', 'antenna', 'reads', 'rssi_dbm', 'phase_deg',
           'channel', 'pc', 'crc', 'xpc_w1', 'xpc_w2', 'reader_first_seen_utc',
           'reader_last_seen_utc')
INSERT = ('INSERT INTO rfid_readings (event_id, session_id, reader_id, '
          + ', '.join(COLUMNS) + ') VALUES (' + ', '.join(['%s'] * 17)
          + ') ON CONFLICT (event_id) DO NOTHING')


def timestamp(value, zone):
    return datetime.fromisoformat(value).replace(tzinfo=zone) if value else None


def upload(conn, path, reader, zone):
    session = uuid.uuid5(uuid.NAMESPACE_URL, f'{reader}/{path.name}')
    with path.open(encoding='utf-8', newline='') as source, conn.transaction():
        rows = csv.reader(source)
        if tuple(next(rows, ())) != COLUMNS:
            raise ValueError('encabezado inesperado')
        batch = []
        with conn.cursor() as cursor:
            for number, row in enumerate(rows, 1):
                pc_time, epc, state, ant, reads, rssi, phase, channel, pc, crc, x1, x2, first, last = row
                batch.append((uuid.uuid5(session, str(number)), session, reader,
                              timestamp(pc_time, zone), epc, state, int(ant), int(reads),
                              int(rssi), float(phase) if phase else None, int(channel),
                              pc or None, crc or None, x1 or None, x2 or None,
                              timestamp(first, timezone.utc), timestamp(last, timezone.utc)))
                if len(batch) == 500:
                    cursor.executemany(INSERT, batch)
                    batch.clear()
            if batch:
                cursor.executemany(INSERT, batch)


def main():
    import psycopg

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, default=Path('capturas'))
    parser.add_argument('--reader', required=True, help='ID estable y único de la lectora')
    parser.add_argument('--timezone', required=True, help='Zona horaria del reloj de captura')
    parser.add_argument('--watch', action='store_true')
    args = parser.parse_args()
    zone = ZoneInfo(args.timezone)
    dsn = os.environ.get('RFID_DATABASE_URL')
    if not dsn:
        parser.error('define RFID_DATABASE_URL')
    while True:
        failed = False
        for path in sorted(args.directory.glob('lecturas_*.csv')):
            marker = path.with_suffix('.csv.synced')
            if marker.exists():
                continue
            try:
                with psycopg.connect(dsn, connect_timeout=10) as conn:
                    upload(conn, path, args.reader, zone)
                marker.touch()
                print(f'[gcp] Sincronizado {path.name}', flush=True)
            except (psycopg.Error, ValueError, OSError) as exc:
                print(f'[gcp] Pendiente {path.name}: {type(exc).__name__}', file=sys.stderr)
                failed = True
                if isinstance(exc, psycopg.OperationalError):
                    break
        if not args.watch:
            return int(failed)
        time.sleep(10)


if __name__ == '__main__':
    sys.exit(main())
