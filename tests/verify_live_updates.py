"""Browser integration checks with isolated upstream fixtures, never production stock."""
from datetime import datetime, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
import json
import unittest
from urllib.parse import urlsplit, parse_qs
from playwright.sync_api import sync_playwright

IDS=['gongji','scnet','siliconflow','autodl','gpufree','featurize','matpool']


class LiveUpdates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root=Path(__file__).resolve().parents[1]/'public'
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),partial(SimpleHTTPRequestHandler,directory=str(root)))
        Thread(target=cls.server.serve_forever,daemon=True).start()
        cls.origin=f'http://127.0.0.1:{cls.server.server_port}'
        cls.runtime=sync_playwright().start()
        cls.browser=cls.runtime.chromium.launch(channel='msedge',headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close();cls.runtime.stop();cls.server.shutdown()

    def setUp(self):
        self.context=self.browser.new_context(viewport={'width':1440,'height':900})
        self.page=self.context.new_page();self.errors=[];self.held=[];self.round=0;self.fail_next=False
        self.page.on('pageerror',lambda error:self.errors.append(str(error)))
        self.stamp=datetime.now(timezone.utc).isoformat()
        self.rows=[dict(id=f'auto-{n}',provider='autodl',gpu='RTX 4090',vram=24,stock=n+1,status='available',price=2+n/100,price_label='按量',region='北京',url='https://autodl.com/market/list',source_url='https://autodl.com/market/list',configuration='测试配置',note='fixture',checked_at=self.stamp,inventory_checked_at=self.stamp,currency='CNY',unit='卡时') for n in range(18)]
        self.page.route('**/api/stock?*',self.route)

    def tearDown(self):
        self.context.close()
        self.assertEqual(self.errors,[])

    def provider(self,id):
        return dict(id=id,name=id,url='https://example.com',ok=True,inventory_ok=True,inventory_mode='live',checked_at=self.stamp,attempted_at=self.stamp,inventory_checked_at=self.stamp)

    def respond(self,route,data):
        route.fulfill(json=data,headers={'Date':datetime.now(timezone.utc).strftime('%a, %d %b %Y %H:%M:%S GMT')})

    def route(self,route):
        q=parse_qs(urlsplit(route.request.url).query)
        if q.get('mode')==['snapshot']:
            self.respond(route,dict(snapshot=True,providers=[dict(id=id,pending=True) for id in IDS],products=[]));return
        id=q['provider'][0]
        if id=='autodl' and self.fail_next:
            self.fail_next=False;route.abort();return
        if id=='gongji':self.held.append(route);return
        result=dict(providers=[self.provider(id)],products=self.rows if id=='autodl' else [],provider_revisions={id:'r1'},generated_at=self.stamp)
        if id=='autodl' and q.get('since')==['r1']:
            self.round+=1
            row=dict(self.rows[8],price=2.085)
            result.pop('products');result['provider_revisions']={id:'r2'}
            result['delta']=dict(provider=id,base_revision='r1',revision='r2',upsert=[row],remove=[],clocks=[])
        self.respond(route,result)

    def test_fast_results_render_while_slow_source_is_pending(self):
        self.page.goto(self.origin)
        self.page.locator('.product').first.wait_for()
        self.assertGreater(len(self.held),0)
        self.assertIn('RTX 4090',self.page.locator('#results').inner_text())
        self.assertFalse(self.page.locator('.update-row').is_visible())

    def test_delta_preserves_page_details_focus_dom_and_scroll(self):
        self.page.goto(self.origin+'/?provider=autodl')
        self.page.locator('.product').first.wait_for()
        self.page.locator('#next-page').click()
        toggle=self.page.locator('[data-detail="auto-8"]');toggle.click();toggle.focus()
        self.page.evaluate("window.heldArticle=document.querySelector('[data-id=auto-8]');window.heldToggle=document.activeElement;window.scrollTo(0,300)")
        scroll=self.page.evaluate('window.scrollY')
        # Refresh without stealing focus, as a background timer does.
        self.page.evaluate("document.getElementById('refresh-button').click()")
        self.page.wait_for_function("document.querySelector('[data-id=auto-8] .product-price')?.textContent.includes('2.09')")
        self.assertEqual(self.page.locator('#page-label').inner_text(),'2 / 3')
        self.assertEqual(self.page.locator('#detail-auto-8').get_attribute('hidden'),None)
        self.assertTrue(self.page.evaluate("window.heldArticle===document.querySelector('[data-id=auto-8]') && window.heldToggle===document.activeElement"))
        self.assertEqual(self.page.evaluate('window.scrollY'),scroll)

    def test_reload_shows_local_snapshot_before_any_upstream_completes(self):
        self.page.goto(self.origin+'/?provider=autodl')
        self.page.locator('.product').first.wait_for()
        self.page.unroute('**/api/stock?*',self.route)
        self.page.route('**/api/stock?*',lambda route:self.held.append(route))
        self.page.reload(wait_until='domcontentloaded')
        self.page.locator('.product').first.wait_for(timeout=2000)
        self.assertIn('RTX 4090',self.page.locator('#results').inner_text())

    def test_network_failure_recovers_unchanged_inventory(self):
        self.page.goto(self.origin+'/?provider=autodl')
        self.page.locator('.product').first.wait_for()
        self.fail_next=True
        self.page.evaluate("document.getElementById('refresh-button').click()")
        self.page.wait_for_function("document.querySelector('[data-record-state=stale]')!==null")
        self.page.evaluate("document.getElementById('refresh-button').click()")
        self.page.wait_for_function("document.querySelector('[data-record-state=available]')!==null")

    def test_expired_stock_keeps_quantity_in_available_list(self):
        self.rows=self.rows[:3]
        self.rows[0].update(stock=2,inventory_checked_at='2026-01-01T00:00:00Z')
        self.rows[1].update(stock=0,status='soldout')
        self.rows[2].update(stock=None,status='unknown',inventory_checked_at=None)
        self.page.goto(self.origin)
        self.page.locator('.product').first.wait_for()
        self.assertEqual(self.page.locator('.product').count(),1)
        self.assertNotIn('上次库存',self.page.locator('#results').inner_text())
        self.assertNotIn('采集时间',self.page.locator('#results').inner_text())
        self.assertFalse(self.page.locator('.update-row').is_visible())
        self.assertIn('2 卡可租',self.page.locator('#results').inner_text())
        self.assertNotIn('更新延迟，待核实',self.page.locator('#results').inner_text())
        self.assertEqual(self.page.locator('.rent-link').first.get_attribute('href'),'https://autodl.com/market/list')


if __name__=='__main__':unittest.main()
