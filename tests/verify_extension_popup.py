"""Exercise the real popup with mocked Chrome APIs; no vendor sessions or writes."""
import json
from pathlib import Path
import unittest
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]/'collector/extension'


class ExtensionPopup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runtime=sync_playwright().start()
        cls.browser=cls.runtime.chromium.launch(channel='msedge',headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close();cls.runtime.stop()

    def popup(self,url,old_worker=False):
        context=self.browser.new_context()
        context.add_init_script((ROOT/'platform.js').read_text(encoding='utf-8'))
        script='''globalThis.chrome={
          tabs:{query:async()=>[{id:4,url:URL_VALUE}]},
          runtime:{sendMessage:async()=>({platform:GpuStockPlatform.platformFor(URL_VALUE),path:GpuStockPlatform.safePath(URL_VALUE)})},
          storage:{local:{get:async()=>({targets:[4],last:{provider:'different-platform',message:'wrong-tab-error'},'last:4':{provider:'different-platform',message:'wrong-tab-error'}})},onChanged:{addListener:()=>{}}}
        };'''.replace('URL_VALUE',json.dumps(url))
        if old_worker:script=script.replace('platform:GpuStockPlatform.platformFor('+json.dumps(url)+'),','')
        context.add_init_script(script)
        page=context.new_page()
        def route(request):
            name=Path(urlsplit(request.request.url).path).name
            if name in {'popup.html','popup.css','popup.js','platform.js'}:request.fulfill(path=str(ROOT/name))
            else:request.abort()
        page.route('**/*',route)
        page.goto('https://extension-preview.test/popup.html')
        page.locator('#detected').get_by_text('已识别',exact=False).wait_for()
        return context,page

    def test_reported_featurize_and_gongji_urls_show_backend_mode(self):
        for url,name in [('https://featurize.cn/vm/available','Featurize'),('https://console.suanli.cn/serverless/create','共绩算力')]:
            context,page=self.popup(url)
            try:
                self.assertIn(name,page.locator('#detected').inner_text())
                self.assertEqual(page.locator('#start').inner_text(),'刷新该厂商数据')
                self.assertFalse(page.locator('#stop').is_visible())
                self.assertIn('后台任务自动更新',page.locator('#status').inner_text())
                self.assertNotIn('wrong-tab-error',page.locator('body').inner_text())
                self.assertNotIn('未识别为官方',page.locator('body').inner_text())
            finally:context.close()

    def test_browser_resource_page_keeps_capture_button_without_cross_tab_errors(self):
        context,page=self.popup('https://api.autodl.com/market/list')
        try:
            self.assertEqual(page.locator('#start').inner_text(),'开始同步当前标签页')
            self.assertTrue(page.locator('#stop').is_visible())
            self.assertNotIn('wrong-tab-error',page.locator('body').inner_text())
        finally:context.close()

    def test_updated_popup_recognizes_platform_before_old_worker_is_reloaded(self):
        context,page=self.popup('https://featurize.cn/vm/available',old_worker=True)
        try:
            self.assertIn('Featurize',page.locator('#detected').inner_text())
            self.assertTrue(page.locator('#start').is_disabled())
            self.assertIn('后台自动更新',page.locator('#status').inner_text())
            self.assertNotIn('未识别为官方',page.locator('body').inner_text())
        finally:context.close()


if __name__=='__main__':unittest.main()
