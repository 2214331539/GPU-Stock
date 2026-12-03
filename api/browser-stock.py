from http.server import BaseHTTPRequestHandler
import json
import os
from pathlib import Path
import secrets
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib.browser_stock import accept_capture, configured


class handler(BaseHTTPRequestHandler):
    def reply(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        expected = os.environ.get('BROWSER_INGEST_TOKEN', '')
        supplied = self.headers.get('Authorization', '')
        if not expected or not secrets.compare_digest(supplied.encode(), ('Bearer ' + expected).encode()):
            return self.reply(401, {'error': 'unauthorized'})
        if not configured():
            return self.reply(503, {'error': 'storage_not_configured'})
        try:
            length = int(self.headers.get('Content-Length', 0))
            if not 0 < length <= 500000:
                return self.reply(413, {'error': 'invalid_size'})
            value = json.loads(self.rfile.read(length))
            if not isinstance(value, dict):
                raise ValueError('Invalid body')
            if value.get('action') == 'probe':
                from vercel.blob import sync as blob
                body = b'{"schema":1,"purpose":"connection-check"}'
                blob.put_blob('browser-stock/health.json', body, access='private', allow_overwrite=True,
                              content_type='application/json', cache_control_max_age=60)
                read = blob.get_blob('browser-stock/health.json', access='private')
                return self.reply(200, {'ok': read.body == body, 'inventory_published': False})
            return self.reply(200, accept_capture(value))
        except (ValueError, TypeError, KeyError):
            return self.reply(400, {'error': 'invalid_capture'})
        except Exception as error:
            print(json.dumps({'event': 'browser_stock_write_failed', 'error_type': type(error).__name__}), flush=True)
            return self.reply(503, {'error': 'storage_unavailable'})

    def do_GET(self):
        return self.reply(405, {'error': 'method_not_allowed'})
