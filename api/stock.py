from http.server import BaseHTTPRequestHandler
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib.sources import collect, PROVIDERS, BY_ID
from lib.market_snapshots import read_record, make_record, save_record, envelope, cached_market


def query_data(query):
    if query.get('mode') == ['snapshot']:
        return cached_market(PROVIDERS)
    selected=query.get('provider', [None])[0]
    if selected is not None:
        if selected not in BY_ID:
            raise ValueError('Unknown provider')
        previous=read_record(selected)
        data=collect([selected])
        record=make_record(data['providers'][0], data['products'], previous)
        save_record(record, previous)
        return envelope(record, previous, query.get('since', [None])[0])
    return collect()


def cache_policy(data):
    if data.get('snapshot'):return 'public, max-age=0, s-maxage=10, stale-while-revalidate=5'
    live=[p for p in data['providers'] if p['inventory_mode']=='live' or p.get('auth_configured') is True]
    successful=sum(bool(p['ok']) and p.get('inventory_ok') is not False and p['inventory_mode']=='live' for p in live)
    if not live or not successful:return 'no-store'
    if successful<len(live):return 'public, max-age=0, s-maxage=10, stale-while-revalidate=5'
    if any(p.get('browser_capture') for p in live):return 'public, max-age=0, s-maxage=10, stale-while-revalidate=5'
    return 'public, max-age=0, s-maxage=45, stale-while-revalidate=15'


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            data=query_data(parse_qs(urlsplit(self.path).query))
            payload = json.dumps(data, ensure_ascii=False).encode('utf8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Cache-Control', cache_policy(data))
            self.send_header('Vercel-CDN-Cache-Control', cache_policy(data))
            self.send_header('Content-Length', str(len(payload)))
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(payload)
        except ValueError:
            payload=b'{"error":"invalid_provider"}'
            self.send_response(400)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(payload)
        except Exception:
            payload = b'{"error":"upstream_unavailable"}'
            self.send_response(503)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(payload)
