from http.server import BaseHTTPRequestHandler
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib.sources import collect


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            payload = json.dumps(collect(), ensure_ascii=False).encode('utf8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Cache-Control', 'public, max-age=0, s-maxage=45, stale-while-revalidate=15')
            self.send_header('Vercel-CDN-Cache-Control', 'public, s-maxage=45, stale-while-revalidate=15')
            self.send_header('Content-Length', str(len(payload)))
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(payload)
        except Exception:
            payload = b'{"error":"upstream_unavailable"}'
            self.send_response(503)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(payload)
