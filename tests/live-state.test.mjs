import test from 'node:test';
import assert from 'node:assert/strict';
import {mergeProviderUpdate} from '../public/live-state.mjs';
const state=()=>({providers:[{id:'a',ok:true},{id:'b',ok:true}],products:[{id:'a1',provider:'a',stock:2},{id:'a2',provider:'a'},{id:'b1',provider:'b',stock:8}],revisions:{a:'r1',b:'b1'}});

test('provider deltas apply independently and leave other providers untouched',()=>{
  const before=state();
  const after=mergeProviderUpdate(before,{providers:[{id:'a',ok:true}],provider_revisions:{a:'r2'},delta:{provider:'a',base_revision:'r1',remove:['a2'],upsert:[{id:'a1',provider:'a',stock:1},{id:'a3',provider:'a',stock:9}],clocks:[{ids:['a1','a3'],checked_at:'new',inventory_checked_at:'actual'}]}});
  assert.equal(after.products.find(r=>r.id==='b1'),before.products[2]);
  assert.equal(after.products.find(r=>r.id==='a1').stock,1);
  assert.equal(after.products.find(r=>r.id==='a1').inventory_checked_at,'actual');
  assert(!after.products.some(r=>r.id==='a2'));assert.equal(after.revisions.a,'r2');
});
test('invalid delta base is rejected without mutating current state',()=>{
  const before=state();
  assert.throws(()=>mergeProviderUpdate(before,{providers:[{id:'a'}],delta:{provider:'a',base_revision:'wrong'}}),/delta_base_mismatch/);
  assert.equal(before.products[0].stock,2);
});
test('older hydration snapshot cannot overwrite completed live request',()=>{
  const before=state();before.providers[0].attempted_at='2026-12-03T02:00:00Z';
  const after=mergeProviderUpdate(before,{snapshot:true,providers:[{id:'a',attempted_at:'2026-12-03T01:00:00Z'}],products:[],provider_revisions:{a:'old'}});
  assert.equal(after.products.length,3);assert.equal(after.revisions.a,'r1');
});
test('failed provider retains only its own old products marked stale',()=>{
  const after=mergeProviderUpdate(state(),{providers:[{id:'a',ok:false}],products:[]});
  assert.equal(after.products.find(r=>r.id==='a1').source_ok,false);
  assert.equal(after.products.find(r=>r.id==='b1').stock,8);
});
test('successful empty stock removes previous products for that provider',()=>{
  const after=mergeProviderUpdate(state(),{providers:[{id:'a',ok:true}],products:[]});
  assert.deepEqual(after.products.map(r=>r.id),['b1']);
});
