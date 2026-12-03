from datetime import datetime, timezone, timedelta
import json
import unittest
from unittest.mock import patch
from lib import browser_stock, sources


class BrowserStockTests(unittest.TestCase):
    def test_capture_keeps_only_commodity_fields(self):
        row={'source_id':'test-machine','gpu':'RTX 4090','vram':24,'stock':2,'price':1.98,'region':'北京A区','token':'private-must-not-be-written','cookies':['secret']}
        _,rows=browser_stock.validate_capture({'provider':'autodl','rows':[row],'password':'secret'})
        self.assertEqual(rows[0]['status'],'available')
        self.assertNotIn('private-must-not-be-written',json.dumps(rows))
        self.assertNotIn('cookies',rows[0])

    def test_tight_resources_do_not_become_sold_out_or_an_invented_quantity(self):
        row={'source_id':'goods-1','gpu':'A800','vram':80,'stock_level':'tight','price':None}
        _,rows=browser_stock.validate_capture({'provider':'scnet','rows':[row]})
        self.assertEqual(rows[0]['status'],'unknown')
        self.assertEqual(rows[0]['stock_label'],'资源紧张')
        self.assertIsNone(rows[0]['stock'])

    def test_missing_quantity_is_not_zero(self):
        row={'source_id':'test-machine','gpu':'RTX 4090','vram':24,'price':1.98}
        with self.assertRaises(ValueError):
            browser_stock.validate_capture({'provider':'autodl','rows':[row]})

    def test_repeated_reading_of_old_dom_cannot_renew_freshness(self):
        value={'provider':'autodl','page_age_seconds':181,'rows':[{'source_id':'test-machine','gpu':'RTX 4090','vram':24,'stock':2,'price':1.98}]}
        with patch.object(browser_stock,'write_snapshot') as write:
            with self.assertRaises(ValueError):browser_stock.accept_capture(value)
            write.assert_not_called()

    def test_browser_snapshot_keeps_its_capture_timestamp(self):
        checked=(datetime.now(timezone.utc)-timedelta(seconds=100)).isoformat()
        value={'provider':'autodl','received_at':checked,'rows':[{'source_id':'test-machine','gpu':'RTX 4090','vram':24,'stock':2,'price':1.98}]}
        with patch.object(browser_stock,'configured',return_value=True),patch.object(browser_stock,'read_snapshot',return_value=value):
            rows,stamp=browser_stock.browser_rows('autodl',[],sources.product)
        self.assertEqual(stamp,checked)
        self.assertEqual(rows[0]['inventory_checked_at'],checked)
        self.assertEqual(rows[0]['checked_at'],checked)

    def test_expired_snapshot_retains_original_stock_and_timestamp(self):
        stamp=(datetime.now(timezone.utc)-timedelta(hours=12)).isoformat()
        value={'provider':'autodl','received_at':stamp,'rows':[{'source_id':'test-machine','gpu':'RTX 4090','vram':24,'stock':2,'price':1.98}]}
        with patch.object(browser_stock,'configured',return_value=True),patch.object(browser_stock,'read_snapshot',return_value=value):
            rows,checked=browser_stock.browser_rows('autodl',[],sources.product)
        self.assertEqual(rows[0]['stock'],2)
        self.assertEqual(rows[0]['inventory_checked_at'],stamp)
        self.assertEqual(checked,stamp)

    def test_scnet_price_requires_same_public_commodity_id(self):
        checked=datetime.now(timezone.utc).isoformat()
        value={'provider':'scnet','received_at':checked,'rows':[{'source_id':'goods-1','gpu':'A800','vram':80,'stock_level':'sufficient','price':0.01}]}
        catalog=[sources.product('scnet','A800',80,6.9,source_id='goods-1',url='https://www.scnet.cn/ui/mall/detail/goods?goodsId=goods-1')]
        with patch.object(browser_stock,'configured',return_value=True),patch.object(browser_stock,'read_snapshot',return_value=value):
            rows,_=browser_stock.browser_rows('scnet',catalog,sources.product)
        self.assertEqual(rows[0]['price'],6.9)
        self.assertIn('goodsId=goods-1',rows[0]['url'])

    def test_browser_commodity_identity_survives_price_changes(self):
        value={'provider':'autodl','received_at':datetime.now(timezone.utc).isoformat(),'rows':[{'source_id':'same-machine','gpu':'RTX 4090','vram':24,'stock':2,'price':1.98}]}
        with patch.object(browser_stock,'configured',return_value=True),patch.object(browser_stock,'read_snapshot',return_value=value):
            original,_=browser_stock.browser_rows('autodl',[],sources.product)
            value['rows'][0].update(price=2.12,stock=1)
            updated,_=browser_stock.browser_rows('autodl',[],sources.product)
        self.assertEqual(original[0]['id'],updated[0]['id'])
        self.assertNotEqual(original[0]['price'],updated[0]['price'])


if __name__=='__main__':unittest.main()
