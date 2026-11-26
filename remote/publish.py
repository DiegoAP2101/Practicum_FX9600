"""Publica el estado de Java desde Windows."""
import json
import os
import time
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def publisher_config():
    path = Path(__file__).resolve().parents[1] / '.env'
    values = {}
    allowed = {'RFID_REMOTE_URL', 'RFID_PUBLISH_TOKEN', 'rfid-publish-token'}
    if path.is_file():
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            key, separator, value = line.partition('=')
            key = key.strip()
            if separator and key in allowed:
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                    value = value[1:-1]
                values[key] = value
    endpoint = os.environ.get('RFID_REMOTE_URL', values.get(
        'RFID_REMOTE_URL', 'https://rfid-web-453857844965.us-east1.run.app')).rstrip('/')
    token = os.environ.get('RFID_PUBLISH_TOKEN', values.get(
        'RFID_PUBLISH_TOKEN', values.get('rfid-publish-token', '')))
    if urlsplit(endpoint).scheme != 'https' or not urlsplit(endpoint).hostname:
        raise SystemExit('RFID_REMOTE_URL debe ser una URL HTTPS')
    if not token:
        raise SystemExit('Configura RFID_PUBLISH_TOKEN en .env; usa .env.example como plantilla')
    return endpoint, token


def main():
    endpoint, token = publisher_config()
    outbound = build_opener(NoRedirect())
    while True:
        try:
            with urlopen('http://127.0.0.1:8090/api/tags', timeout=3) as source:
                state = json.load(source)
            state['status'].pop('source', None)
            state['status'].pop('error', None)
            request = Request(endpoint + '/api/live', json.dumps(state).encode(),
                              {'Content-Type': 'application/json',
                               'Authorization': 'Bearer ' + token})
            with outbound.open(request, timeout=5):
                pass
        except (OSError, URLError, ValueError) as exc:
            print(f'Envío pendiente: {type(exc).__name__}', flush=True)
        time.sleep(1)


if __name__ == '__main__':
    main()
