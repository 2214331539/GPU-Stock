import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFileSync} from 'node:fs';
const source=name=>readFileSync(new URL('../collector/extension/'+name,import.meta.url),'utf8');

function harness(){
  const data={},stages=[],uploads=[],reloads=[];
  const tabs=new Map([[4,{id:4,url:'https://autodl.com/market'}],[9,{id:9,url:'https://gpu-stock-ten.vercel.app/'}]]);
  let listener,executeError=false;
  const sandbox={URL,AbortSignal,Date,Number,Set,Error,setTimeout,clearTimeout,fetch:async(url,opts)=>{
    if(!opts)return {json:async()=>({endpoint:'https://gpu-stock-ten.vercel.app/api/browser-stock',token:'fixture-upload-only'})};
    uploads.push(JSON.parse(opts.body));return {ok:true,json:async()=>({accepted:2})};
  },chrome:{runtime:{getURL:p=>p,onMessage:{addListener:f=>listener=f}},storage:{local:{get:async key=>({[key]:data[key]}),set:async value=>{Object.assign(data,value);if(value.last)stages.push(value.last.stage);}}},action:{setBadgeText:async()=>{},setBadgeBackgroundColor:async()=>{}},tabs:{get:async id=>tabs.get(id),query:async()=>[tabs.get(9)],reload:async id=>reloads.push(id),update:async()=>{},onUpdated:{addListener:()=>{}}},scripting:{executeScript:async()=>{if(executeError)throw Error('permission denied');return [{result:{provider:'autodl',rows:[{stock:1},{stock:2}],page_age_seconds:1}}];}},alarms:{create:async()=>{},clear:async()=>{},onAlarm:{addListener:()=>{}}}}};
  const context=vm.createContext(sandbox);sandbox.importScripts=name=>vm.runInContext(source(name),context);
  vm.runInContext(source('background.js'),context);
  return {data,stages,uploads,reloads,context,deny:()=>executeError=true,message:message=>new Promise(resolve=>listener(message,{},resolve))};
}
test('official aliases and root market route are accepted; other routes rejected',()=>{
  const h=harness();const detect=url=>vm.runInContext(`GpuStockPlatform.providerFor(${JSON.stringify(url)})`,h.context);
  for(const url of ['https://autodl.com/market','https://www.autodl.com/market/list','https://api.autodl.com/market/list'])assert.equal(detect(url),'autodl');
  assert.equal(detect('https://scnet.cn/ui/mall/search/resource'),'scnet');
  for(const url of ['https://autodl.com/console/instance','https://autodl.com.evil.test/market/list','https://api.autodl.com.evil.test/market/list','http://autodl.com/market'])assert.equal(detect(url),null);
});
test('start uses popup-selected tab instead of unrelated active worker window',async()=>{
  const h=harness();const result=await h.message({action:'start',tabId:4});
  assert.equal(result.ok,true);assert.deepEqual(h.stages,['reading','uploading','synced']);
  assert.equal(h.data.last.count,2);assert.equal(h.uploads.length,1);assert.equal(h.reloads.length,0);
});
test('permission failure cannot report successful sync or publish empty stock',async()=>{
  const h=harness();h.deny();const result=await h.message({action:'start',tabId:4});
  assert.equal(result.ok,false);assert.equal(h.data.last.stage,'error');assert.equal(h.uploads.length,0);
});
test('diagnostics never display query parameters or fragments',()=>{
  const h=harness();assert.equal(vm.runInContext("GpuStockPlatform.safePath('https://autodl.com/market/list?token=secret#private')",h.context),'autodl.com/market/list');
});
