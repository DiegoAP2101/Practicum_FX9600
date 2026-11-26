"""Publica el estado de Java desde Windows."""
import json
import os
import time
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def main():
    endpoint = os.environ['RFID_REMOTE_URL'].rstrip('/')
    if urlsplit(endpoint).scheme != 'https':
        raise SystemExit('RFID_REMOTE_URL debe usar HTTPS')
    token = os.environ['RFID_PUBLISH_TOKEN']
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
