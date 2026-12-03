"""Allowlisted commodity snapshots from the owner's ordinary browser; no sessions."""
from datetime import datetime, timezone, timedelta
import hashlib
import json
import math
import os
import re
from urllib.parse import urlsplit
import requests

FRESH_SECONDS = 180
LEVELS = {'sufficient': ('available', '资源充足'), 'tight': ('unknown', '资源紧张'),
          'soonSoldOut': ('unknown', '即将售罄'), 'soldOut': ('soldout', '已售罄')}
PROVIDERS = {'autodl', 'scnet'}
_blob_urls = {}


def configured():
    return bool(os.environ.get('BLOB_READ_WRITE_TOKEN') or os.environ.get('BLOB_STORE_ID'))


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def age(stamp):
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(stamp)).total_seconds()
    except (ValueError, TypeError):
        return float('inf')


def read_json_blob(pathname):
    if not configured():
        return None
    from vercel.blob import sync as blob
    try:
        token = os.environ.get('BLOB_READ_WRITE_TOKEN')
        if not token:
            return json.loads(blob.get_blob(pathname, access='private').body)
        url = _blob_urls.get(pathname)
        if not url:
            url = blob.head_blob(pathname).url
            parsed = urlsplit(url)
            if parsed.scheme != 'https' or not re.fullmatch(r'[a-zA-Z0-9-]+\.private\.blob\.vercel-storage\.com', parsed.hostname or ''):
                raise ValueError('Unexpected private storage URL')
            _blob_urls[pathname] = url
        # The Python SDK lacks use_cache=False. Vercel documents cache=0 for
        # consistent private reads; otherwise new browser captures can lag 60s.
        response = requests.get(url, params={'cache': '0'}, headers={'Authorization': 'Bearer ' + token}, timeout=(3, 6))
        if response.status_code == 404:
            _blob_urls.pop(pathname, None)
            return None
        response.raise_for_status()
        return response.json()
    except blob.BlobNotFoundError:
        return None


def write_json_blob(pathname, value):
    from vercel.blob import sync as blob
    blob.put_blob(pathname, json.dumps(value, ensure_ascii=False).encode(),
                  access='private', content_type='application/json', allow_overwrite=True,
                  add_random_suffix=False, cache_control_max_age=60)


def read_snapshot(provider):
    if provider not in PROVIDERS:
        return None
    data = read_json_blob(f'browser-stock/{provider}.json')
    return data if data and data.get('provider') == provider else None


def write_snapshot(provider, value):
    write_json_blob(f'browser-stock/{provider}.json', value)


def validate_capture(value):
    """Rebuild every row from scalar fields. Never persist arbitrary browser JSON."""
    provider = value.get('provider')
    rows = value.get('rows')
    if provider not in PROVIDERS or not isinstance(rows, list) or not 1 <= len(rows) <= 1000:
        raise ValueError('Invalid snapshot')
    result = []
    for raw in rows:
        if not isinstance(raw, dict):
            raise ValueError('Invalid commodity')
        gpu = raw.get('gpu')
        vram = raw.get('vram')
        source_id = raw.get('source_id')
        if not isinstance(gpu, str) or not 1 <= len(gpu) <= 100 or not re.fullmatch(r'[\w .()/-]+', gpu):
            raise ValueError('Invalid GPU name')
        if type(vram) is not int or not 0 < vram <= 1024:
            raise ValueError('Invalid GPU memory')
        if not isinstance(source_id, str) or not re.fullmatch(r'[\w.-]{1,100}', source_id):
            raise ValueError('Invalid commodity identifier')
        price = raw.get('price')
        if price is not None and (type(price) not in (int, float) or not math.isfinite(price) or not 0 < price < 1000):
            raise ValueError('Invalid public hourly price')
        region = raw.get('region', '以平台为准')
        if not isinstance(region, str) or not 1 <= len(region) <= 100:
            raise ValueError('Invalid region')
        row = dict(gpu=gpu, vram=vram, source_id=source_id, price=price, region=region)
        if provider == 'autodl':
            stock = raw.get('stock')
            if type(stock) is not int or not 0 <= stock <= 100000:
                raise ValueError('Invalid free GPU quantity')
            row.update(stock=stock, status='available' if stock else 'soldout', stock_kind='count')
        else:
            level = raw.get('stock_level')
            if level not in LEVELS:
                raise ValueError('Unknown official resource status')
            state, label = LEVELS[level]
            row.update(stock=None, status=state, stock_kind='level', stock_label=label, stock_level=level)
        result.append(row)
    return provider, result


def accept_capture(value):
    provider, rows = validate_capture(value)
    page_age=value.get('page_age_seconds')
    if type(page_age) not in (int,float) or not math.isfinite(page_age) or not 0 <= page_age <= FRESH_SECONDS:
        raise ValueError('Refresh the source page before capture')
    # Reading an old DOM repeatedly must never renew inventory freshness.
    now = (datetime.now(timezone.utc)-timedelta(seconds=page_age)).isoformat(timespec='seconds')
    # This is the latest observed scope, not an assertion about the entire market.
    data = dict(schema=1, provider=provider, received_at=now, scope='普通浏览器当前筛选结果', rows=rows)
    write_snapshot(provider, data)
    return {'accepted': len(rows), 'received_at': now, 'provider': provider}


def browser_rows(provider, catalog, make_product):
    """Keep stock timestamps from capture time, never from dashboard refresh time."""
    if not configured():
        return None
    try:
        capture = read_snapshot(provider)
    except Exception as error:
        print(json.dumps({'event': 'browser_stock_read_failed', 'provider': provider, 'error_type': type(error).__name__}), flush=True)
        return None
    capture_age = age(capture.get('received_at')) if capture else float('inf')
    # Keep the last genuine record for display. It retains its original timestamp
    # and the UI still distinguishes it from freshly verified inventory.
    if not capture or not math.isfinite(capture_age) or capture_age < -30:
        return None
    _, validated = validate_capture({'provider': provider, 'rows': capture.get('rows')})
    quoted = {str(r.get('source_id')): r for r in catalog if r.get('source_id')}
    rows = []
    for raw in validated:
        price = raw['price']
        if provider == 'scnet':
            match = quoted.get(raw['source_id'])
            # Only a matching public commodity ID supplies a price; no account discount.
            price = match['price'] if match else None
        extra = {k: raw[k] for k in ('stock', 'stock_kind', 'status', 'region')}
        if raw.get('stock_label'):
            extra['stock_label'] = raw['stock_label']
        row = make_product(provider, raw['gpu'], raw['vram'], price, **extra,
                           source_id=raw['source_id'], inventory_origin='browser',
                           inventory_checked_at=capture['received_at'], checked_at=capture['received_at'],
                           service_label='普通云服务器' if provider == 'autodl' else '官方资源状态',
                           source_url='https://www.autodl.com/market/list' if provider == 'autodl' else 'https://www.scnet.cn/ui/mall/search/resource',
                           note='来自已登录普通浏览器的当前筛选结果，覆盖范围不代表全平台。' +
                           ('资源紧张或即将售罄不等于已售罄，具体余量以平台为准。' if provider == 'scnet' else '空闲 GPU 数已经计入页面的机器状态及实例数量限制；价格为普通公开原价。'))
        # Machine/goods identity survives price and stock changes.
        row['id'] = provider + '-browser-' + hashlib.sha256(raw['source_id'].encode()).hexdigest()[:16]
        if provider=='scnet' and match:
            row['url']=match['url']
        rows.append(row)
    return rows, capture['received_at']
