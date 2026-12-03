"""Read-only adapters. Missing inventory is always unknown, never inferred from a catalog."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import os
import re
import time
from urllib.parse import urlencode
import requests
from bs4 import BeautifulSoup
from lib.browser_stock import browser_rows, configured as browser_configured

TIMEOUT = (4, 10)
PROVIDERS = [
    {"id": "gongji", "name": "共绩算力", "url": "https://console.suanli.cn/training", "source_url": "https://www.suanli.cn/price/", "inventory_mode": "key_required", "description": "云主机、弹性部署与分布式训练", "inventory_note": "官方库存接口需要 API 密钥。当前实时读取公开价格，空余卡数未接入。", "docs_url": "https://docs.suanli.cn/api-key/overview"},
    {"id": "scnet", "name": "中科曙光 / SCNet", "url": "https://www.scnet.cn/ui/mall/search/resource", "source_url": "https://www.scnet.cn/acx/market/goods/listed/withoutLogin?goodsResourceType=gpu", "inventory_mode": "unknown", "description": "超算互联网 GPU 计算资源", "inventory_note": "公开接口提供商品与价格，未返回可核实库存；上架和可选机房不等于有空余卡。"},
    {"id": "siliconflow", "name": "硅基流动", "url": "https://siliconflow.cn/reserved", "source_url": "https://siliconflow.cn/reserved", "inventory_mode": "not_applicable", "description": "模型 API 与预留推理实例", "inventory_note": "公开产品为模型推理服务，未公开面向训练的 GPU 空余库存。"},
    {"id": "autodl", "name": "AutoDL", "url": "https://www.autodl.com/market/list", "source_url": "https://www.autodl.com/", "inventory_mode": "login_required", "description": "科研 GPU 云服务器", "inventory_note": "公开价格实时查询；具体空余卡数需要登录官方算力市场核实。"},
    {"id": "gpufree", "name": "算力自由", "url": "https://www.gpufree.cn/market", "source_url": "https://www.gpufree.cn/api/v1/public/instance/resources", "inventory_mode": "live", "description": "GPU 云服务器", "inventory_note": "官方接口返回可售或售罄，未公开具体卡数。"},
    {"id": "featurize", "name": "Featurize", "url": "https://featurize.cn/vm/available", "source_url": "https://featurize.cn/vm/available", "inventory_mode": "live", "description": "机器学习在线实验室", "inventory_note": "按 availableUnitCount 统计可租单元，未使用物理空闲 GPU 数。"},
    {"id": "matpool", "name": "矩池云", "url": "https://www.matpool.com/host-market/gpu", "source_url": "https://www.matpool.com/host-market/gpu", "inventory_mode": "live", "description": "GPU 云服务器", "inventory_note": "显示单规格最多可租卡数，不累加可能复用同一硬件的驱动配置。"},
]
BY_ID = {p['id']: p for p in PROVIDERS}


class SourceResult(list):
    def __init__(self, rows, **metadata):
        super().__init__(rows)
        self.metadata = metadata


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def fetch(url, **kwargs):
    for attempt in range(2):
        try:
            r = requests.get(url, timeout=TIMEOUT, headers={"User-Agent": "GPU-Stock/1.0 (+https://github.com/2214331539/GPU-Stock)", "Accept": "text/html,application/json", "Cache-Control": "no-cache"}, **kwargs)
            r.raise_for_status()
            r.encoding = 'utf-8'
            return r
        except requests.ConnectionError:
            if attempt:
                raise
            time.sleep(.25)


def normalize_name(name):
    name = name.replace('NVIDIA ', '').replace('Tesla ', '').strip()
    name = name.replace('A800-80GB', 'A800').replace('3080Ti', '3080 Ti').replace('2080Ti', '2080 Ti')
    name = re.sub(r'摩尔线程\s*(?:MTT\s*)?S4000','摩尔线程 S4000',name)
    if name in ['4090', '5090', '3090']:
        name = 'RTX ' + name
    if name in ['PRO6000', 'PRO 6000']:
        name = 'RTX PRO 6000'
    if name == 'PRO6000D':
        name = 'RTX PRO 6000D'
    return name


def product(provider, gpu, vram, price, **overrides):
    price = float(price) if price is not None else None
    if price is not None and not 0 < price < 1000:
        raise ValueError('Invalid hourly GPU price')
    row = {"provider": provider, "gpu": normalize_name(gpu), "vram": int(vram), "price": price, "currency": "CNY", "price_label": "按量", "unit": "卡时", "status": "unknown", "stock": None, "stock_kind": "unknown", "region": "国内", "configuration": "", "note": "", "url": BY_ID[provider]['url'], "source_url": BY_ID[provider]['source_url'], "inventory_checked_at": None}
    row.update(overrides)
    row['id'] = provider + '-' + hashlib.sha256(json.dumps([row['gpu'], row['vram'], row['price'], row['region'],row.get('service_type'),row.get('gpu_count_per_unit')], ensure_ascii=False).encode()).hexdigest()[:12]
    return row


def gpufree():
    data = fetch(BY_ID['gpufree']['source_url']).json()
    if data.get('code') != 200 or not isinstance(data.get('data', {}).get('resources'), list):
        raise ValueError('Unexpected resource response')
    rows = []
    for r in data['data']['resources']:
        name, memory = re.split(r'\s*/\s*', r['productName'])
        if type(r['soldOut']) is not bool:
            raise ValueError('Missing sold-out flag')
        rows.append(product('gpufree', name, re.search(r'\d+', memory)[0], r['price']/100, status='soldout' if r['soldOut'] else 'available', stock_kind='boolean', price_label='起', configuration=f"{r['cpuPerGpu']} 核 CPU 起 · {r['memPerGpu']} GB 内存起", note='可售状态由官方接口返回；具体数量、机房及起步价适用配置需进入平台确认。'))
    return rows


def featurize():
    soup = BeautifulSoup(fetch(BY_ID['featurize']['source_url']).text, 'html.parser')
    script = soup.find('script', id='__NEXT_DATA__')
    if not script:
        raise ValueError('Instance page data not found')
    hosts = json.loads(script.string)['props']['pageProps']['ihosts']
    if not isinstance(hosts, list):
        raise ValueError('Invalid instance list')
    groups, seen = {}, set()
    for r in hosts:
        if r['id'] in seen or r.get('gpuType') == 'CPU' or r.get('status') != 'online':
            continue
        seen.add(r['id'])
        gpu = r['name'].replace('PRO 6000 96GB', 'RTX PRO 6000').replace(' 48G', '').replace(' 22G', '').replace(' 16G', '')
        mem = round(r['gpuMemory']/1e9)
        for needle, nominal in [('4090', 48 if '48G' in r['name'] else 24), ('3090', 24), ('2080', 22 if '22G' in r['name'] else 11), ('5090', 32), ('A4000', 16), ('V100', 16), ('A6000', 48), ('3060', 12), ('3080', 10)]:
            if needle in gpu:
                mem = nominal
                break
        key = (gpu, mem, r['unitPrice'])
        if key not in groups:
            groups[key] = product('featurize', gpu, mem, r['unitPrice'], stock=0, stock_kind='count', configuration=f"{r['unitCpuCount']} 核 CPU · {round(r['unitMemory']/1e9)} GB 内存", note='库存为可租单元数，显存按型号标称值归一。多卡是否同机需在平台核实。')
        stock = r['availableUnitCount']
        if type(stock) is not int or stock < 0:
            raise ValueError('Invalid rentable unit count')
        groups[key]['stock'] += stock
    for row in groups.values():
        row['status'] = 'available' if row['stock'] else 'soldout'
    return list(groups.values())


def matpool():
    soup = BeautifulSoup(fetch(BY_ID['matpool']['source_url']).text, 'html.parser')
    groups = {}
    for node in soup.select('[role="button"][aria-disabled]'):
        for hidden in node.select('[aria-hidden="true"]'):
            hidden.decompose()
        cells = node.find_all('div', recursive=False)
        if len(cells) != 9:
            continue
        texts = [c.get_text(' ', strip=True) for c in cells]
        if '可用' not in texts[7]:
            continue
        gpu = cells[0].select_one('span').get_text(strip=True)
        memory = int(re.search(r'\d+', texts[1])[0])
        price = float(re.search(r'[¥￥]([\d.]+)/小时', cells[6].get_text('', strip=True))[1])
        stock = int(re.search(r'最多\s*(\d+)\s*卡', texts[7])[1])
        key = (gpu, memory, price)
        region = cells[0].find_all('span')[-1].get_text(strip=True)
        if key not in groups:
            groups[key] = product('matpool', gpu, memory, price, stock=0, stock_kind='max', region=region, configuration=texts[2].replace(' 核心数', '')+' · '+texts[3].replace(' 系统内存', ''), note='单规格最多可租卡数，不累加不同驱动配置。具体配置以下单页为准。')
        if stock > groups[key]['stock']:
            groups[key].update(stock=stock, region=region, configuration=texts[2].replace(' 核心数', '')+' · '+texts[3].replace(' 系统内存', ''))
    if not groups:
        raise ValueError('Host-market layout not recognized')
    for row in groups.values():
        row['status'] = 'available' if row['stock'] else 'soldout'
    return list(groups.values())


def autodl_catalog():
    html = fetch(BY_ID['autodl']['source_url']).text
    entry = re.search(r'src="(/assets/index-[^"]+\.js)"', html)[1]
    bundle = fetch('https://www.autodl.com'+entry).text
    chunk = re.search(r'name:"home",.{0,180}?import\("\./([^"]+\.js)"', bundle)[1]
    code = fetch('https://www.autodl.com/assets/'+chunk).text
    names = re.findall(r'name:"([^"]+)"', re.search(r'normal_user:\[(.*?)\]', code)[1])
    rows = []
    for key in names:
        m = re.search(r'(?:"'+re.escape(key)+r'"|'+re.escape(key)+r'):\{name:"([^"]+)",vram:"(\d+)GB",computingPower:"[^"]*",originalPrice:([\d.]+)\}', code)
        if not m:
            raise ValueError('Listed GPU price not found')
        member = float((Decimal(m[3])*Decimal('.95')).quantize(Decimal('.01'), rounding=ROUND_HALF_UP))
        rows.append(product('autodl', m[1], m[2], m[3], price_label='普通用户', member_price=member, note=f'普通用户价格；炼丹会员 ¥{member:.2f}/卡时。具体库存需登录官方算力市场核实。'))
    if not rows:
        raise ValueError('Public price table not found')
    return rows


def gongji_catalog():
    soup = BeautifulSoup(fetch(BY_ID['gongji']['source_url']).text, 'html.parser')
    table = soup.find('table')
    if not table or 'GPU 卡型' not in table.get_text():
        raise ValueError('Official hourly price table not found')
    rows = []
    for tr in table.select('tbody tr'):
        cs = [c.get_text(' ', strip=True) for c in tr.find_all('td')]
        if len(cs) != 3:
            continue
        name = re.sub(r'-(?:80G|40G|96GB|141GB)$', '', cs[0])
        rows.append(product('gongji', name, re.search(r'\d+', cs[1])[0], re.search(r'[\d.]+', cs[2])[0], note='云主机与弹性部署公开按量价。官方资源库存 API 需要密钥，当前未核实空余数量。'))
    if not rows:
        raise ValueError('Hourly products not found')
    return rows


class InventoryQueryError(Exception):
    def __init__(self, kind, status_code=None):
        super().__init__(kind)
        self.kind = kind
        self.status_code = status_code


def inventory_failure(provider, error):
    """Report only fixed error categories; exception text can contain credentials."""
    kind = error.kind if isinstance(error, InventoryQueryError) else 'invalid_response'
    status = error.status_code if isinstance(error, InventoryQueryError) else None
    notes = {
        'auth': '官方接口拒绝授权，请检查 Token 权限与有效期。',
        'timeout': '连接官方库存接口超时，正在自动重试；并不表示售罄或 Token 失效。',
        'connection': '暂时无法连接官方库存接口，正在自动重试。',
        'rate_limit': '官方库存接口限制了查询频率，稍后自动重试。',
        'upstream': '官方库存接口暂时不可用，稍后自动重试。',
        'invalid_response': '官方库存响应未通过校验，库存暂待核实，稍后自动重试。',
    }
    print(json.dumps(dict(event='gpu_inventory_failed', provider=provider, error_kind=kind,
                          error_type=type(error).__name__, status_code=status)), flush=True)
    return dict(inventory_ok=False, inventory_mode='auth_error' if kind == 'auth' else 'inventory_error',
                inventory_error_kind=kind, inventory_http_status=status, inventory_note=notes[kind])


def inventory_request(url, token, *, method='GET', params=None, body=None, gongji=False):
    """Fixed read-only inventory endpoints; credentials stay in server memory."""
    headers = {'Content-Type':'application/json'}
    if not gongji:
        headers['Authorization'] = token
    # POST is only used for AutoDL's documented inventory query, never provisioning.
    for attempt in range(2):
        if gongji:
            headers.update(token=token, version='1.0.0', timestamp=str(int(time.time()*1000)))
        try:
            r = requests.request(method, url, headers=headers, params=params, json=body, timeout=(4, 12))
        except (requests.Timeout, requests.ConnectionError) as error:
            if attempt == 0:
                time.sleep(.25)
                continue
            raise InventoryQueryError('timeout' if isinstance(error, requests.Timeout) else 'connection') from None
        if r.status_code in (401, 403):
            raise InventoryQueryError('auth', r.status_code)
        if r.status_code == 429:
            raise InventoryQueryError('rate_limit', r.status_code)
        if r.status_code >= 500 and attempt == 0:
            time.sleep(.25)
            continue
        if r.status_code != 200:
            raise InventoryQueryError('upstream', r.status_code)
        try:
            data = r.json()
        except ValueError:
            raise InventoryQueryError('invalid_response') from None
        if not isinstance(data, dict):
            raise InventoryQueryError('invalid_response')
        return data


def gongji_inventory(data):
    if str(data.get('code')) != '0000' or not isinstance(data.get('data',{}).get('results'),list):
        raise ValueError('Inventory authorization or response rejected')
    rows=[]
    for item in data['data']['results']:
        for region in item.get('regions',[]):
            resource=(region.get('mark') or {}).get('resource') or item
            count=resource.get('gpu_count',item.get('gpu_count'))
            stock=region.get('inventory')
            if type(count) is not int or count<=0 or type(stock) is not int or stock<0:
                raise ValueError('Inventory unit is missing')
            gpu=resource.get('gpu_name') or item.get('gpu_name')
            memory=resource.get('gpu_memory',item.get('gpu_memory'))
            if not gpu or not isinstance(memory,(float,int)) or memory<=0:
                raise ValueError('GPU specification is missing')
            vram=round(memory/count/1024)
            # The official console converts per-second points to CNY/hour:
            # points / 1_000_000 * 3600. The resource price covers all GPUs in the unit.
            # Use the original price, never an account-specific discount, in public averages.
            points=region.get('price')
            unit_hour=None
            card_hour=None
            if type(points) in (int,float) and points>0:
                unit_hour=Decimal(str(points))*Decimal(3600)/Decimal(1000000)
                card_hour=float(unit_hour/count)
            price_note=f'该 {count} 卡规格原价 ¥{unit_hour:.4f}/资源单元时，除以 {count} 得到单卡小时价；实际按秒计费。' if card_hour is not None else '官方未返回可核实价格，暂不计入均价。'
            rows.append(product('gongji',gpu,vram,card_hour,status='available' if stock else 'soldout',stock=stock,stock_kind='resource_units',gpu_count_per_unit=count,resource_hour_price=float(unit_hour) if unit_hour is not None else None,service_type='deployment',service_label=f'弹性部署 · {count} 卡/单元',price_label='按量' if card_hour is not None else '价格需核实',region=region.get('region_name') or region.get('region') or '以平台为准',configuration=f'每个资源单元 {count} 张 GPU',url='https://console.suanli.cn/serverless/create',source_url='https://docs.suanli.cn/api-key/overview',note='库存为官方返回的资源单元数；不同卡数规格可能共享资源池，不累计为机器总数。'+price_note))
    return rows


def gongji():
    token=os.environ.get('GONGJI_API_TOKEN')
    metadata=dict(auth_configured=bool(token),credential_name='GONGJI_API_TOKEN',setup_url='https://console.suanli.cn/settings/key')
    if not token:
        return SourceResult(gongji_catalog(),**metadata)
    # Inventory must not wait for a slow or unavailable public price page.
    with ThreadPoolExecutor(max_workers=2) as pool:
        catalog_future=pool.submit(gongji_catalog)
        inventory_future=pool.submit(inventory_request,'https://openapi.suanli.cn/api/deployment/resource/search',token,gongji=True,params={'task_type':'Deployment','device_type':'GpuDevice'})
        try:
            rows=catalog_future.result()
            metadata['catalog_ok']=True
        except Exception:
            rows=[]
            metadata['catalog_ok']=False
        try:
            inventory=gongji_inventory(inventory_future.result())
            return SourceResult(rows+inventory,**metadata,inventory_ok=True,inventory_mode='live',inventory_note='已接入官方资源库存及原价；价格按官网计费单位换算为单卡小时价，库存按资源单元展示。')
        except Exception as error:
            return SourceResult(rows,**metadata,**inventory_failure('gongji',error))


AUTODL_REGIONS={'westDC2':'西北企业区','westDC3':'西北B区','beijingDC1':'北京A区','beijingDC2':'北京B区','beijingDC4':'L20专区','beijingDC3':'V100专区','neimengDC1':'内蒙A区','foshanDC1':'佛山区','chongqingDC1':'重庆A区','yangzhouDC1':'3090专区','neimengDC3':'内蒙B区'}


def autodl_inventory(data,region,catalog):
    if data.get('code')!='Success' or not isinstance(data.get('data'),list):
        raise ValueError('Inventory authorization or response rejected')
    rows=[]
    for item in data['data']:
        for gpu,counts in item.items():
            stock=counts.get('idle_gpu_num')
            if type(stock) is not int or stock<0:
                raise ValueError('Idle GPU count is missing')
            matches=[r for r in catalog if normalize_name(r['gpu'])==normalize_name(gpu)]
            sizes={r['vram'] for r in matches}
            vram=next(iter(sizes)) if len(sizes)==1 else 0
            rows.append(product('autodl',gpu,vram,None,status='available' if stock else 'soldout',stock=stock,stock_kind='elastic_count',service_type='elastic',service_label='弹性部署',price_label='价格需核实',region=AUTODL_REGIONS[region],source_url='https://www.autodl.com/docs/esd_api_doc/',note='仅为 AutoDL 弹性部署的可调度 GPU 数，不代表普通云服务器库存，可能分布在不同机器。显存按同型号公开标称匹配，未确认的显存留空。此接口没有返回成交价格，不套用普通云服务器价格，不计入均价。'))
    return rows


def autodl():
    token=os.environ.get('AUTODL_API_TOKEN')
    metadata=dict(auth_configured=bool(token),credential_name='AUTODL_API_TOKEN',docs_url='https://www.autodl.com/docs/esd_api_doc/')
    try:catalog=autodl_catalog()
    except Exception:
        if not token and not browser_configured():raise
        catalog=[]
    captured=browser_rows('autodl',catalog,product)
    if captured:
        rows,checked=captured
        return SourceResult(catalog+rows,**metadata,inventory_ok=True,inventory_mode='live',inventory_checked_at=checked,browser_capture=True,inventory_note='已接入普通浏览器内的租机库存及公开原价；仅覆盖最近同步的筛选结果，关闭浏览器后库存会过期。')
    if not token:
        return SourceResult(catalog,**metadata,browser_capture_configured=browser_configured(),inventory_note='普通云服务器库存等待普通浏览器同步；登录后在采集扩展中开启同步。关闭浏览器或超过 3 分钟未同步时，库存恢复为待核实。')
    regions=[v.strip() for v in os.environ.get('AUTODL_STOCK_REGIONS','westDC2').split(',') if v.strip()]
    if not regions or any(r not in AUTODL_REGIONS for r in regions):
        return SourceResult(catalog,**metadata,inventory_mode='auth_error',inventory_note='AUTODL_STOCK_REGIONS 地区配置无效，请使用官方地区标识。')
    def query(region):
        data=inventory_request('https://api.autodl.com/api/v1/dev/machine/region/gpu_stock',token,method='POST',body={'region_sign':region})
        return autodl_inventory(data,region,catalog)
    try:
        rows=query(regions[0])
        with ThreadPoolExecutor(max_workers=4) as pool:
            for part in pool.map(query,regions[1:]):rows.extend(part)
        return SourceResult(catalog+rows,**metadata,inventory_ok=True,inventory_mode='live',inventory_note='已接入所配置地区的官方弹性部署库存；不代表普通云服务器库存，不混用普通租机价格。')
    except Exception as error:
        return SourceResult(catalog,**metadata,**inventory_failure('autodl',error))


def scnet():
    data = fetch(BY_ID['scnet']['source_url']).json()
    if str(data.get('code')) != '0' or not isinstance(data.get('data'), list):
        raise ValueError('Unexpected SCNet market response')
    rows = []
    for r in data['data']:
        # Monthly whole-machine packages are deliberately not compared as single-GPU hourly rates.
        if r.get('goodsResourceType') != 'gpu' or r.get('goodsType') != 'share' or not r.get('display', False):
            continue
        mem = re.search(r'(\d+)\s*GB', r['goodsName'], re.I)
        if not mem or r.get('price') is None:
            continue
        gpu = re.sub(r'\s*显存.*', '', r['goodsName']).strip()
        gpu = re.sub(r'RTX\s*(\d+)', r'RTX \1', gpu)
        spec = r.get('specifications') or {}
        query = urlencode(dict(type='base', id=r.get('goodsDisplayId') or r['goodsId'], goodsId=r['goodsId'], goodsName=r['goodsName'], goodsResourceId=r.get('goodsResourceId') or '', resourceType='AI', goodsType='SHARE', goodsResourceType='GPU', purchasingOption=str(r.get('purchasingOption') or 'formal').upper(), clusterId=r.get('clusterId') or '', shopId=r.get('shopId') or '10001'))
        rows.append(product('scnet', gpu, mem[1], r['price'],source_id=str(r['goodsId']), region=r.get('centerName') or '以平台为准', price_label='平台当前价', configuration=' · '.join(str(spec[k]) for k in ['processor', 'memory', 'network'] if spec.get(k)), url='https://www.scnet.cn/ui/mall/detail/goods?'+query, note='官方公开商品接口当前价格；可选机房或已上架不代表库存。部分资源需要申请，价格适用条件以官方详情为准。'))
    captured=browser_rows('scnet',rows,product)
    if captured:
        inventory,checked=captured
        captured_ids={r['source_id'] for r in inventory}
        return SourceResult([r for r in rows if r.get('source_id') not in captured_ids]+inventory,inventory_ok=True,inventory_mode='live',inventory_checked_at=checked,browser_capture=True,inventory_note='已同步普通浏览器中的官方资源状态；资源充足、紧张及售罄分别展示，不推断未公开卡数。')
    return SourceResult(rows,browser_capture_configured=browser_configured(),inventory_note='登录后的官方页面可显示资源充足或紧张，等待普通浏览器采集扩展同步；未公开具体卡数。')


def siliconflow():
    soup = BeautifulSoup(fetch(BY_ID['siliconflow']['source_url']).text, 'html.parser')
    if '预留实例' not in soup.get_text():
        raise ValueError('Reserved inference service not found')
    # Model API and reserved inference pricing are not GPU rental inventory.
    return []


ADAPTERS = dict(gongji=gongji, scnet=scnet, siliconflow=siliconflow, autodl=autodl, gpufree=gpufree, featurize=featurize, matpool=matpool)


def collect(provider_ids=None):
    def run(definition):
        p = dict(definition)
        attempted = utc_now()
        started=time.monotonic()
        try:
            rows = ADAPTERS[p['id']]()
            if isinstance(rows,SourceResult):p.update(rows.metadata)
            checked = utc_now()
            live = p['inventory_mode'] == 'live'
            for row in rows:
                if row.get('inventory_origin')!='browser':
                    row.update(checked_at=checked, inventory_checked_at=checked if live and row['status']!='unknown' else None)
            inventory_checked=p.get('inventory_checked_at') or (checked if live else None)
            p.update(ok=True, checked_at=checked, attempted_at=attempted, inventory_checked_at=inventory_checked,query_ms=round((time.monotonic()-started)*1000))
            return p, rows
        except Exception as exc:
            # No previous snapshot is promoted to a new successful inventory check.
            error_type=type(exc).__name__
            status_code=getattr(getattr(exc,'response',None),'status_code',None)
            print(json.dumps(dict(event='gpu_source_failed',provider=p['id'],error_type=error_type,status_code=status_code)),flush=True)
            p.update(ok=False, checked_at=None, attempted_at=attempted, inventory_checked_at=None, error='暂时无法连接官方来源，稍后自动重试。',error_type=error_type,query_ms=round((time.monotonic()-started)*1000))
            return p, []
    providers, products = [], []
    with ThreadPoolExecutor(max_workers=7) as pool:
        definitions=PROVIDERS if provider_ids is None else [p for p in PROVIDERS if p['id'] in provider_ids]
        for p, rows in pool.map(run, definitions):
            providers.append(p)
            products.extend(rows)
    return {"version": 1, "generated_at": utc_now(), "poll_seconds": 60, "fresh_for_seconds": 180, "providers": providers, "products": products}
