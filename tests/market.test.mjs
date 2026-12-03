import test from 'node:test';
import assert from 'node:assert/strict';
import {inventoryState,hasAvailableRecord,buildPriceSummary,responseClockOffset,refreshDelay} from '../public/market.mjs';

const now = Date.parse('2026-12-02T12:00:00Z');
const row = (provider, price, extras={}) => ({provider,price,gpu:'RTX 4090',vram:24,currency:'CNY',unit:'卡时',price_label:'按量',status:'available',checked_at:new Date(now).toISOString(),inventory_checked_at:new Date(now).toISOString(),...extras});

test('one provider cannot outweigh others with many regions or driver variants',()=>{
  const summary=buildPriceSummary([row('a',2),row('a',3),row('a',4),row('b',6)],{now});
  assert.equal(summary[0].mean,4);
  assert.equal(summary[0].providerCount,2);
  assert.equal(summary[0].quoteCount,4);
  assert.equal(summary[0].min,2);assert.equal(summary[0].max,6);
});
test('model, single-GPU memory, and known variants stay separate',()=>{
  const result=buildPriceSummary([row('a',2),row('b',3,{vram:48}),row('c',4,{gpu:'RTX 4090D'})],{now});
  assert.equal(result.length,3);
});
test('available-only excludes unverified, sold-out and expired inventory',()=>{
  const rows=[row('a',2),row('b',3,{status:'unknown',inventory_checked_at:null}),row('c',4,{status:'soldout'}),row('d',5,{inventory_checked_at:new Date(now-181000).toISOString()})];
  assert.equal(buildPriceSummary(rows,{scope:'available',now})[0].providerCount,1);
  assert.equal(buildPriceSummary(rows,{now})[0].providerCount,4);
});
test('missing quotes, monthly machines, failed or old sources never enter hourly means',()=>{
  const rows=[row('a',2,{member_price:1}),row('b',null),row('c',900,{billing_type:'monthly'}),row('d',3,{source_ok:false}),row('e',4,{checked_at:new Date(now-181000).toISOString()}),row('f',0),row('g',5,{currency:'USD'})];
  const summary=buildPriceSummary(rows,{now});assert.equal(summary[0].mean,2);assert.equal(summary[0].providerCount,1);
  assert.deepEqual(buildPriceSummary(rows,{now,requestFailed:true}),[]);
});
test('starting prices are explicitly flagged and never weighted by unknown stock',()=>{
  const s=buildPriceSummary([row('a',1.38,{price_label:'起',stock:null}),row('b',2.2,{stock:100})],{now})[0];
  assert.equal(s.mean,1.79);assert(s.hasStartingPrice);
});
test('a wrong browser clock does not expire current server inventory',()=>{
  const wrongClock=now+5*60*60*1000;
  const offset=responseClockOffset(new Headers({Date:new Date(now-30000).toUTCString(),Age:'30'}),wrongClock);
  assert.equal(inventoryState(row('a',2),{now:wrongClock+offset}),'available');
  assert.equal(inventoryState(row('a',2),{now:wrongClock}),'stale');
});
test('inventory outages retry sooner than the ordinary one-minute refresh',()=>{
  assert.equal(refreshDelay([],true),10000);
  assert.equal(refreshDelay([{inventory_mode:'live',ok:false}]),10000);
  assert.equal(refreshDelay([{inventory_mode:'live',ok:false},{inventory_mode:'live',ok:true}]),20000);
  assert.equal(refreshDelay([{inventory_mode:'live',ok:true}]),60000);
});

test('a successful catalog cannot hide an authenticated inventory outage',()=>{
  const failed={inventory_mode:'inventory_error',auth_configured:true,ok:true,inventory_ok:false};
  assert.equal(refreshDelay([failed]),10000);
  assert.equal(refreshDelay([failed,{inventory_mode:'live',ok:true}]),20000);
});

test('browser snapshots are polled before the source snapshot can age out',()=>{
  assert.equal(refreshDelay([{inventory_mode:'live',ok:true,browser_capture:true}]),30000);
});

test('historical available stock remains displayable without becoming live inventory',()=>{
  const historical=row('autodl',2,{inventory_checked_at:new Date(now-3600000).toISOString(),source_ok:false});
  assert(hasAvailableRecord(historical));
  assert.equal(inventoryState(historical,{now}),'stale');
  assert(!hasAvailableRecord({...historical,status:'soldout',stock:0}));
  assert(!hasAvailableRecord({...historical,status:'unknown'}));
  assert(!hasAvailableRecord({...historical,inventory_checked_at:null}));
  assert.deepEqual(buildPriceSummary([historical],{scope:'available',now}),[]);
});
