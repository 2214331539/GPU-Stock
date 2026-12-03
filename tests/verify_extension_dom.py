"""Isolated fixtures only; never connects to or signs into vendor accounts."""
from pathlib import Path
import unittest
from playwright.sync_api import sync_playwright


SCRIPT=(Path(__file__).resolve().parents[1]/'collector/extension/capture-dom.js').read_text(encoding='utf-8')
PLATFORM=(Path(__file__).resolve().parents[1]/'collector/extension/platform.js').read_text(encoding='utf-8')


class ExtensionDOM(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runtime=sync_playwright().start()
        cls.browser=cls.runtime.chromium.launch(channel='msedge',headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close();cls.runtime.stop()

    def capture(self,url,html):
        page=self.browser.new_page()
        page.route('**/*',lambda route:route.fulfill(body=html,content_type='text/html; charset=utf-8'))
        page.goto(url)
        page.evaluate(PLATFORM)
        result=page.evaluate(SCRIPT)
        page.close()
        return result

    def test_autodl_public_original_price_and_visible_idle_count(self):
        html='<div class="list-item"><div class="gpu-name">NVIDIA RTX 4090 / 24 GB</div><div class="gpu-num">空闲/总量 <span>2 / 8</span></div><div class="machine-alias"><div>北京A区</div></div><span class="machine-id">fixture-1</span><div class="price"><span class="money"><span class="num">1.88</span></span><span class="unit">/时</span><span class="origin-price">￥1.98 /时</span></div></div>'
        value=self.capture('https://www.autodl.com/market/list',html)
        self.assertEqual(value['rows'][0]['price'],1.98)
        self.assertEqual(value['rows'][0]['stock'],2)

    def test_scnet_preserves_coarse_status_and_does_not_read_account_price(self):
        html='<article><a href="/ui/mall/detail/goods?goodsId=fixture-2">NVIDIA A800 显存80GB</a><span>华东一区</span><span>资源紧张</span><span>￥0.01</span></article>'
        value=self.capture('https://www.scnet.cn/ui/mall/search/resource',html)
        self.assertEqual(value['rows'][0]['stock_level'],'tight')
        self.assertEqual(value['rows'][0]['vram'],80)
        self.assertIsNone(value['rows'][0]['price'])

    def test_login_pages_cannot_be_captured(self):
        self.assertIn('error',self.capture('https://www.autodl.com/login','<p>请登录</p>'))

    def test_scnet_same_gpu_cards_keep_regions_and_separate_configuration(self):
        html='<main>'+''.join(f'<article><div>{region}</div><header><h3>NVIDIA A800 显存80GB</h3><span>{status}</span></header><div>处理器 {cpu} 32C ￥6.9/卡时</div></article>' for region,status,cpu in [('华东四区【山东】','即将售罄','7390'),('华东四区【山东】','已售罄','8358P'),('华南一区【广东】','资源充足','8358P')])+'</main>'
        value=self.capture('https://www.scnet.cn/ui/mall/search/resource',html)
        self.assertEqual(len(value['rows']),3)
        self.assertEqual(len({row['source_id'] for row in value['rows']}),3)
        self.assertIn('广东',value['rows'][2]['region'])
        self.assertEqual(value['rows'][2]['stock_level'],'sufficient')

    def test_bare_domain_and_screenshot_models(self):
        html=''.join(f'<div class="list-item"><h2 class="gpu-name">{gpu} / {vram} GB</h2><div>空闲/总量 1 / 8</div><div class="price"><span class="money"><span class="num">3.03</span></span><span class="unit">/时</span></div></div>' for gpu,vram in [('PRO 6000 Max-Q',96),('vGPU-48GB',48)])
        for url in ['https://autodl.com/market','https://api.autodl.com/market/list']:
            value=self.capture(url,html)
            self.assertEqual([r['gpu'] for r in value['rows']],['PRO 6000 Max-Q','vGPU-48GB'])
            self.assertEqual([r['stock'] for r in value['rows']],[1,1])

    def test_unrelated_and_spoofed_hosts_are_rejected(self):
        for url in ['https://www.autodl.com.evil.test/market/list','https://autodl.com/console/instance','https://scnet.cn/login']:
            self.assertIn('error',self.capture(url,'<p>resource</p>'))


if __name__=='__main__':unittest.main()
