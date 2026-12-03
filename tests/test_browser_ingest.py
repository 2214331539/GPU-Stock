import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('browser_ingest',Path(__file__).resolve().parents[1]/'api/browser-stock.py')
endpoint=importlib.util.module_from_spec(spec)
spec.loader.exec_module(endpoint)


class BrowserIngest(unittest.TestCase):
    def request(self,authorization,body):
        handler=endpoint.handler.__new__(endpoint.handler)
        payload=json.dumps(body).encode()
        handler.headers={'Authorization':authorization,'Content-Length':str(len(payload))}
        handler.rfile=io.BytesIO(payload)
        result=[]
        handler.reply=lambda status,value:result.append((status,value))
        return handler,result

    def test_unauthorized_upload_cannot_touch_storage(self):
        handler,result=self.request('Bearer incorrect',{'provider':'autodl','rows':[]})
        with patch.dict('os.environ',{'BROWSER_INGEST_TOKEN':'test-owner-secret'}),patch.object(endpoint,'configured') as check,patch.object(endpoint,'accept_capture') as write:
            handler.do_POST()
        self.assertEqual(result[0][0],401)
        check.assert_not_called();write.assert_not_called()

    def test_non_ascii_authorization_is_rejected_without_crashing(self):
        handler,result=self.request('Bearer 无效',{})
        with patch.dict('os.environ',{'BROWSER_INGEST_TOKEN':'test-owner-secret'}):handler.do_POST()
        self.assertEqual(result[0][0],401)

    def test_owner_can_submit_to_validated_capture_pipeline(self):
        value={'provider':'autodl','page_age_seconds':1,'rows':[{'source_id':'one','gpu':'RTX 4090','vram':24,'price':1.98,'stock':1}]}
        handler,result=self.request('Bearer test-owner-secret',value)
        with patch.dict('os.environ',{'BROWSER_INGEST_TOKEN':'test-owner-secret'}),patch.object(endpoint,'configured',return_value=True),patch.object(endpoint,'accept_capture',return_value={'accepted':1}) as accept:
            handler.do_POST()
        self.assertEqual(result[0],(200,{'accepted':1}))
        accept.assert_called_once_with(value)


if __name__=='__main__':unittest.main()
