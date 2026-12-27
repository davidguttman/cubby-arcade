"""Read one support snapshot. Use a private prompt, not a URL or process argument."""
import datetime
import getpass
import http.client
import re
import json
from urllib.parse import urlsplit

from runtime.native.rg353v.diagnostics import ENDPOINT
from runtime.native.rg353v.diagnostic_schema import valid_snapshot


def main():
    key = ''.join(getpass.getpass('Private support code: ').split()).upper()
    if not re.fullmatch('[A-Z2-7]{20}', key):
        raise SystemExit('Expected five groups of four letters or digits.')
    url = urlsplit(ENDPOINT)
    conn = http.client.HTTPSConnection(url.hostname, timeout=10)
    try:
        conn.request('GET', url.path, headers={'Authorization': 'Bearer ' + key})
        response = conn.getresponse()
        if response.status != 200:
            raise SystemExit(f'No current snapshot (HTTP {response.status}).')
        report = json.loads(response.read(8192))
    finally:
        conn.close()
    if not valid_snapshot(report):
        raise SystemExit('Invalid snapshot.')
    print(report['model'], report['version'] or 'development')
    for when, event, area, free in report['events']:
        print(datetime.datetime.fromtimestamp(when, datetime.timezone.utc).isoformat(), area, event,
              '' if free is None else f'{free} MiB available')


if __name__ == '__main__':
    main()
