import unittest
from api.stock import cache_policy


class CachePolicy(unittest.TestCase):
    def test_total_inventory_outage_cannot_poison_the_shared_cache(self):
        self.assertEqual(cache_policy({'providers':[{'inventory_mode':'live','ok':False} for _ in range(3)]}),'no-store')

    def test_successful_query_with_no_stock_is_still_a_valid_cache_entry(self):
        data={'providers':[{'inventory_mode':'live','ok':True} for _ in range(3)],'products':[]}
        self.assertIn('s-maxage=45',cache_policy(data))

    def test_partial_inventory_outage_uses_a_short_recovery_window(self):
        data={'providers':[{'inventory_mode':'live','ok':True},{'inventory_mode':'live','ok':False}]}
        self.assertIn('s-maxage=10',cache_policy(data))

    def test_authenticated_inventory_error_does_not_disappear_from_cache_health(self):
        failure={'inventory_mode':'inventory_error','ok':True,'auth_configured':True,'inventory_ok':False}
        healthy={'inventory_mode':'live','ok':True}
        self.assertEqual(cache_policy({'providers':[failure]}),'no-store')
        self.assertIn('s-maxage=10',cache_policy({'providers':[failure,healthy]}))

    def test_browser_capture_has_a_short_shared_cache(self):
        self.assertIn('s-maxage=10',cache_policy({'providers':[{'inventory_mode':'live','ok':True,'browser_capture':True}]}))
