import json
import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch
from types import SimpleNamespace
from urllib.parse import urlsplit, parse_qs
from lib import sources


def response(data=None, text=''):
    return SimpleNamespace(text=text, json=lambda: data)


class SourceSemantics(unittest.TestCase):
    def test_same_s4000_model_has_one_canonical_name(self):
        for name in ['摩尔线程S4000','摩尔线程 S4000','摩尔线程 MTT S4000']:
            self.assertEqual(sources.normalize_name(name),'摩尔线程 S4000')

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

    def test_gongji_inventory_keeps_resource_units_and_converts_original_price(self):
        data={'code':'0000','data':{'results':[{'gpu_name':'H20','gpu_count':8,'gpu_memory':786432,'regions':[{'region':'test-1','region_name':'测试机房','mark':{'resource':{'gpu_name':'H20','gpu_count':8,'gpu_memory':786432},'mark':'opaque-signature'},'inventory':2,'price':16416}]}]}}
        result=sources.gongji_inventory(data)
        self.assertEqual(result[0]['stock'],2)
        self.assertEqual(result[0]['gpu_count_per_unit'],8)
        self.assertEqual(result[0]['vram'],96)
        self.assertEqual(result[0]['stock_kind'],'resource_units')
        self.assertAlmostEqual(result[0]['price'],7.3872)
        self.assertAlmostEqual(result[0]['resource_hour_price'],59.0976)
        self.assertNotIn('opaque-signature',json.dumps(result))

    def test_gongji_uses_public_original_price_not_private_discount(self):
        data={'code':'0000','data':{'results':[{'gpu_name':'4090','gpu_count':8,'gpu_memory':196608,'regions':[{'inventory':1,'price':4400,'discount_price':2200}]}]}}
        row=sources.gongji_inventory(data)[0]
        self.assertEqual(row['price'],1.98)
        self.assertEqual(row['resource_hour_price'],15.84)
        self.assertIn('8 卡/单元',row['service_label'])
        self.assertTrue(row['url'].endswith('/serverless/create'))

    def test_gongji_missing_price_remains_unknown(self):
        data={'code':'0000','data':{'results':[{'gpu_name':'4090','gpu_count':1,'gpu_memory':24576,'regions':[{'inventory':1}]}]}}
        self.assertIsNone(sources.gongji_inventory(data)[0]['price'])

    def test_private_inventory_failure_never_exposes_credentials_or_promotes_catalog(self):
        catalog=[sources.product('gongji','RTX 4090',24,1.98)]
        logs=io.StringIO()
        with redirect_stdout(logs),patch.dict('os.environ',{'GONGJI_API_TOKEN':'test-secret-not-a-real-token'}),patch.object(sources,'gongji_catalog',return_value=catalog),patch.object(sources,'inventory_request',side_effect=ValueError('test-secret-not-a-real-token')):
            result=sources.gongji()
        self.assertEqual(result.metadata['inventory_mode'],'inventory_error')
        self.assertEqual(result[0]['status'],'unknown')
        self.assertNotIn('test-secret',json.dumps(dict(metadata=result.metadata,rows=result)))
        self.assertNotIn('test-secret',logs.getvalue())

    def test_transport_failure_retries_and_does_not_report_an_expired_token(self):
        with patch.object(sources.requests,'request',side_effect=sources.requests.ReadTimeout('private-token')),patch.object(sources.time,'sleep'):
            with self.assertRaises(sources.InventoryQueryError) as raised:
                sources.inventory_request('https://openapi.suanli.cn/api/deployment/resource/search','private-token',gongji=True)
        self.assertEqual(raised.exception.kind,'timeout')
        self.assertNotIn('private-token',str(raised.exception))

    def test_explicit_authorization_rejection_is_not_retried(self):
        with patch.object(sources.requests,'request',return_value=SimpleNamespace(status_code=401)) as query:
            with self.assertRaises(sources.InventoryQueryError) as raised:
                sources.inventory_request('https://openapi.suanli.cn/api/deployment/resource/search','private-token',gongji=True)
        self.assertEqual(raised.exception.kind,'auth')
        self.assertEqual(query.call_count,1)

    def test_broken_price_page_does_not_remove_verified_gongji_inventory(self):
        data={'code':'0000','data':{'results':[{'gpu_name':'H20','gpu_count':1,'gpu_memory':98304,'regions':[{'inventory':2}]}]}}
        with patch.dict('os.environ',{'GONGJI_API_TOKEN':'test-only'}),patch.object(sources,'gongji_catalog',side_effect=ValueError('price page changed')),patch.object(sources,'inventory_request',return_value=data):
            rows=sources.gongji()
        self.assertEqual(rows.metadata['inventory_mode'],'live')
        self.assertTrue(rows.metadata['inventory_ok'])
        self.assertFalse(rows.metadata['catalog_ok'])
        self.assertEqual(rows[0]['stock'],2)

    def test_autodl_elastic_inventory_is_not_ordinary_vm_price_or_stock(self):
        catalog=[sources.product('autodl','RTX 4090',24,1.98)]
        data={'code':'Success','data':[{'RTX 4090':{'idle_gpu_num':3,'total_gpu_num':100}}]}
        with patch.dict('os.environ',{'AUTODL_API_TOKEN':'test-only','AUTODL_STOCK_REGIONS':'westDC2'}),patch.object(sources,'autodl_catalog',return_value=catalog),patch.object(sources,'inventory_request',return_value=data) as query:
            result=sources.autodl()
        self.assertEqual(result.metadata['inventory_mode'],'live')
        self.assertEqual(result[0]['status'],'unknown')
        self.assertEqual(result[1]['stock_kind'],'elastic_count')
        self.assertEqual(result[1]['stock'],3)
        self.assertIsNone(result[1]['price'])
        self.assertEqual(query.call_args.kwargs['method'],'POST')
        self.assertTrue(query.call_args.args[0].endswith('/machine/region/gpu_stock'))


if __name__ == '__main__':
    unittest.main()
