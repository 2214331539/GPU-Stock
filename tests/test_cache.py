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
