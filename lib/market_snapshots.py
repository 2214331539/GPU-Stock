"""Last results per provider and commodity deltas, with original freshness clocks."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from lib.browser_stock import read_json_blob, write_json_blob, configured, timestamp, age

ROW_CLOCKS = {'checked_at', 'inventory_checked_at'}
PROVIDER_CLOCKS = {'checked_at', 'inventory_checked_at', 'attempted_at', 'query_ms'}


def semantic(value, clocks):
    return {key: item for key, item in value.items() if key not in clocks}


def read_record(provider):
    try:
        data = read_json_blob(f'market-stock/{provider}.json')
        return data if data and data.get('provider', {}).get('id') == provider else None
    except Exception as error:
        print(json.dumps({'event': 'market_snapshot_read_failed', 'provider': provider, 'error_type': type(error).__name__}), flush=True)
        return None


def make_record(provider, rows, previous=None):
    failed = provider.get('ok') is False or provider.get('inventory_ok') is False
    merged = {row['id']: dict(row, source_ok=False) for row in (previous or {}).get('products', [])} if failed else {}
    merged.update({row['id']: dict(row, source_ok=True) for row in rows})
    products = list(merged.values())
    identity = {'provider': semantic(provider, PROVIDER_CLOCKS),
                'products': sorted((semantic(row, ROW_CLOCKS) for row in products), key=lambda row: row['id'])}
    revision = hashlib.sha256(json.dumps(identity, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]
    return {'provider': provider, 'products': products, 'revision': revision, 'saved_at': timestamp()}


def save_record(record, previous=None):
    if not configured():
        return
    if previous and previous.get('revision') == record['revision'] and age(previous.get('saved_at')) < 30:
        return
    try:
        write_json_blob(f"market-stock/{record['provider']['id']}.json", record)
    except Exception as error:
        print(json.dumps({'event': 'market_snapshot_write_failed', 'provider': record['provider']['id'], 'error_type': type(error).__name__}), flush=True)


def envelope(record, previous=None, since=None):
    provider = record['provider']
    result = {'version': 2, 'generated_at': provider.get('checked_at') or provider.get('attempted_at') or record['saved_at'],
              'providers': [provider], 'provider_revisions': {provider['id']: record['revision']},
              'fresh_for_seconds': 180, 'poll_seconds': 60}
    if not previous or not since or previous.get('revision') != since:
        return dict(result, products=record['products'])
    old = {row['id']: row for row in previous['products']}
    new = {row['id']: row for row in record['products']}
    upsert = [row for key, row in new.items() if key not in old or semantic(row, ROW_CLOCKS) != semantic(old[key], ROW_CLOCKS)]
    groups = {}
    for row in record['products']:
        clock = (row.get('checked_at'), row.get('inventory_checked_at'))
        groups.setdefault(clock, []).append(row['id'])
    return dict(result, delta={'provider': provider['id'], 'base_revision': since, 'revision': record['revision'],
                              'upsert': upsert, 'remove': [key for key in old if key not in new],
                              'clocks': [{'ids': ids, 'checked_at': clock[0], 'inventory_checked_at': clock[1]} for clock, ids in groups.items()]})


def cached_market(definitions):
    with ThreadPoolExecutor(max_workers=7) as pool:
        records = list(pool.map(lambda p: read_record(p['id']), definitions))
    providers, rows, revisions, times = [], [], {}, []
    for definition, record in zip(definitions, records):
        if record:
            providers.append(record['provider'])
            rows.extend(record['products'])
            revisions[definition['id']] = record['revision']
            times.append(record['saved_at'])
        else:
            providers.append(dict(definition, pending=True))
    return {'version': 2, 'providers': providers, 'products': rows, 'provider_revisions': revisions,
            'generated_at': max(times) if times else None, 'fresh_for_seconds': 180, 'snapshot': True}
