import unittest
from unittest.mock import patch
from lib import market_snapshots as snapshots
from api.stock import query_data


class MarketSnapshots(unittest.TestCase):
    def provider(self, **extra):
        return dict(id='autodl', ok=True, inventory_ok=True, inventory_mode='live',
                    checked_at='2026-12-03T01:00:00Z', attempted_at='2026-12-03T00:59:59Z', **extra)

    def row(self, id='one', **extra):
        return dict(id=id, provider='autodl', price=3, stock=2, status='available',
                    checked_at='2026-12-03T01:00:00Z', inventory_checked_at='2026-12-03T01:00:00Z', **extra)

    def test_delta_inserts_changes_and_deletions(self):
        previous=snapshots.make_record(self.provider(),[self.row(),self.row('removed')])
        changed=self.row();changed['stock']=1
        current=snapshots.make_record(self.provider(),[changed,self.row('new')],previous)
        delta=snapshots.envelope(current,previous,previous['revision'])['delta']
        self.assertEqual({r['id'] for r in delta['upsert']},{'one','new'})
        self.assertEqual(delta['remove'],['removed'])

    def test_unchanged_inventory_renews_clocks_without_resending_products(self):
        previous=snapshots.make_record(self.provider(),[self.row()])
        row=self.row();row.update(checked_at='2026-12-03T01:01:00Z',inventory_checked_at='2026-12-03T01:01:00Z')
        p=self.provider();p['checked_at']=row['checked_at']
        current=snapshots.make_record(p,[row],previous)
        self.assertEqual(previous['revision'],current['revision'])
        delta=snapshots.envelope(current,previous,previous['revision'])['delta']
        self.assertEqual(delta['upsert'],[])
        self.assertEqual(delta['clocks'][0]['inventory_checked_at'],row['inventory_checked_at'])

    def test_failed_inventory_retains_previous_rows_without_renewing_timestamps(self):
        previous=snapshots.make_record(self.provider(),[self.row()])
        p=self.provider();p.update(inventory_ok=False,inventory_mode='inventory_error')
        current=snapshots.make_record(p,[],previous)
        self.assertFalse(current['products'][0]['source_ok'])
        self.assertEqual(current['products'][0]['inventory_checked_at'],self.row()['inventory_checked_at'])

    def test_browser_clocks_are_not_promoted_to_provider_query_time(self):
        row=self.row();row.update(inventory_origin='browser',inventory_checked_at='2026-12-03T00:58:20Z')
        record=snapshots.make_record(self.provider(),[row])
        self.assertEqual(record['products'][0]['inventory_checked_at'],row['inventory_checked_at'])

    def test_revision_mismatch_returns_full_provider_snapshot(self):
        record=snapshots.make_record(self.provider(),[self.row()])
        result=snapshots.envelope(record,record,'unrecognized-revision')
        self.assertIn('products',result);self.assertNotIn('delta',result)

    def test_snapshot_loads_no_upstreams_and_tolerates_missing_provider(self):
        record=snapshots.make_record(self.provider(),[self.row()])
        with patch.object(snapshots,'read_record',side_effect=lambda id:record if id=='autodl' else None):
            result=snapshots.cached_market([{'id':'autodl'},{'id':'gongji'}])
        self.assertTrue(result['snapshot']);self.assertTrue(result['providers'][1]['pending'])
        self.assertEqual(len(result['products']),1)

    def test_storage_failure_does_not_block_live_results(self):
        record=snapshots.make_record(self.provider(),[self.row()])
        with patch.object(snapshots,'configured',return_value=True),patch.object(snapshots,'write_json_blob',side_effect=OSError):
            snapshots.save_record(record)
        self.assertEqual(len(snapshots.envelope(record)['products']),1)

    def test_provider_query_only_collects_selected_provider(self):
        with patch('api.stock.read_record',return_value=None),patch('api.stock.save_record'),patch('api.stock.collect',return_value={'providers':[self.provider()],'products':[self.row()]}) as collect:
            query_data({'provider':['autodl']})
        collect.assert_called_once_with(['autodl'])
        with self.assertRaises(ValueError):query_data({'provider':['https://not-a-provider']})


if __name__=='__main__':unittest.main()
