import json
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from urllib.parse import urlsplit, parse_qs
from lib import sources


def response(data=None, text=''):
    return SimpleNamespace(text=text, json=lambda: data)


class SourceSemantics(unittest.TestCase):
    def test_sellable_flag_does_not_invent_a_quantity(self):
        rows = [dict(productName='RTX 4090 / 24GB', price=138, soldOut=False, cpuPerGpu=12, memPerGpu='50'), dict(productName='T4 / 16GB', price=78, soldOut=True, cpuPerGpu=8, memPerGpu='40')]
        with patch.object(sources, 'fetch', return_value=response({'code':200, 'data':{'resources':rows}})):
            result = sources.gpufree()
        self.assertEqual(result[0]['price'], 1.38)
        self.assertIsNone(result[0]['stock'])
        self.assertEqual(result[0]['status'], 'available')
        self.assertEqual(result[1]['status'], 'soldout')

    def test_rentable_units_not_physical_free_gpus(self):
        base = dict(name='RTX 4090', gpuType='RTX 4090', gpuMemory=25200000000, status='online', unitPrice=1.87, unitCpuCount=14, unitMemory=60000000000, availableGpuCount=8)
        hosts = [dict(base,id='host-a',availableUnitCount=0), dict(base,id='host-b',availableUnitCount=1), dict(base,id='host-b',availableUnitCount=1)]
        html = '<script id="__NEXT_DATA__" type="application/json">'+json.dumps({'props':{'pageProps':{'ihosts':hosts}}})+'</script>'
        with patch.object(sources, 'fetch', return_value=response(text=html)):
            rows = sources.featurize()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['stock'], 1)
        self.assertEqual(rows[0]['vram'], 24)
        self.assertNotIn('host-b', json.dumps(rows))

    def test_matpool_driver_stock_is_not_added_and_animated_digits_are_cleaned(self):
        def row(stock):
            cells = ['<span>RTX 4090</span><span>13区</span>','24GB','8核 CPU','62GB 内存','200GB 硬盘','560 驱动','<span>¥<span aria-hidden="true">0</span>2.<span aria-hidden="true">0</span>2<span aria-hidden="true">0</span>0/小时</span>',f'最多 {stock} 卡 可用','1卡']
            return '<div role="button" aria-disabled="false">'+''.join('<div>'+c+'</div>' for c in cells)+'</div>'
        with patch.object(sources, 'fetch', return_value=response(text=row(2)+row(3))):
            rows = sources.matpool()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['price'], 2.2)
        self.assertEqual(rows[0]['stock'], 3)
        self.assertEqual(rows[0]['stock_kind'], 'max')

    def test_autodl_uses_normal_price_and_does_not_list_performance_only_gpu(self):
        snippets = ['<script src="/assets/index-entry.js"></script>', 'name:"home",component:()=>import("./home.js")', 'const H={4090:{name:"NVIDIA RTX 4090",vram:"24GB",computingPower:"x",originalPrice:1.98},A100:{name:"NVIDIA A100",vram:"80GB",computingPower:"x",originalPrice:7.03}},M={normal_user:[{name:"4090",discount:1}]}']
        with patch.object(sources, 'fetch', side_effect=[response(text=s) for s in snippets]):
            rows = sources.autodl()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['price'], 1.98)
        self.assertEqual(rows[0]['member_price'], 1.88)
        self.assertEqual(rows[0]['status'], 'unknown')

    def test_scnet_monthly_machine_package_is_not_an_hourly_gpu_quote(self):
        base = dict(goodsResourceType='gpu', display=True, goodsName='NVIDIA A800 显存80GB', centerName='华东四区', specifications={}, goodsId='123', availableCluster=[{'clusterId':'1'}], stockLevel=None)
        records = [dict(base, goodsType='contract', price=140544), dict(base, goodsType='share', price=6.9)]
        with patch.object(sources,'fetch',return_value=response({'code':'0','data':records})):
            rows = sources.scnet()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['price'], 6.9)
        self.assertEqual(rows[0]['status'], 'unknown')
        self.assertIsNone(rows[0]['inventory_checked_at'])
        query = parse_qs(urlsplit(rows[0]['url']).query)
        self.assertEqual(query['type'], ['base'])
        self.assertEqual(query['goodsId'], ['123'])
        self.assertEqual(query['id'], ['123'])
        self.assertEqual(query['goodsType'], ['SHARE'])

    def test_partial_outage_does_not_create_new_inventory_timestamps(self):
        def fail():
            raise ConnectionError('upstream unavailable')
        adapters = {p['id']:(lambda p=p:[sources.product(p['id'],'RTX 4090',24,1.98)]) for p in sources.PROVIDERS}
        adapters['featurize'] = fail
        with patch.object(sources,'ADAPTERS',adapters):
            data = sources.collect()
        featurize = next(p for p in data['providers'] if p['id']=='featurize')
        self.assertFalse(featurize['ok'])
        self.assertIsNone(featurize['checked_at'])
        self.assertIsNone(featurize['inventory_checked_at'])
        self.assertFalse(any(p['provider']=='featurize' for p in data['products']))
        for p in data['products']:
            if p['provider'] in ['gongji','autodl','scnet','siliconflow']:
                self.assertIsNone(p['inventory_checked_at'])


if __name__ == '__main__':
    unittest.main()
