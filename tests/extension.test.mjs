import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFileSync} from 'node:fs';
const source=name=>readFileSync(new URL('../collector/extension/'+name,import.meta.url),'utf8');

function harness({url='https://autodl.com/market',serverFailure=false}={}){
  const data={},stages=[],uploads=[],reloads=[],queries=[];let captures=0;
  const tabs=new Map([[4,{id:4,url}],[9,{id:9,url:'https://gpu-stock-ten.vercel.app/'}]]);
  let listener,executeError=false;
  const sandbox={URL,AbortSignal,Date,Number,Set,Error,setTimeout,clearTimeout,fetch:async(url,opts)=>{
    if(String(url).startsWith('https://gpu-stock-ten.vercel.app/api/stock?')){queries.push(url);const id=new URL(url).searchParams.get('provider');return {ok:true,json:async()=>({providers:[{id,ok:true,inventory_ok:!serverFailure,inventory_mode:'live'}],products:[{provider:id,status:'available',source_ok:true}]})};}
    if(!opts)return {json:async()=>({endpoint:'https://gpu-stock-ten.vercel.app/api/browser-stock',token:'fixture-upload-only'})};
    uploads.push(JSON.parse(opts.body));return {ok:true,json:async()=>({accepted:2})};
  },chrome:{runtime:{getURL:p=>p,onMessage:{addListener:f=>listener=f}},storage:{local:{get:async key=>({[key]:data[key]}),set:async value=>{Object.assign(data,value);if(value.last)stages.push(value.last.stage);}}},action:{setBadgeText:async()=>{},setBadgeBackgroundColor:async()=>{}},tabs:{get:async id=>tabs.get(id),query:async()=>[tabs.get(9)],reload:async id=>reloads.push(id),update:async()=>{},onUpdated:{addListener:()=>{}}},scripting:{executeScript:async()=>{captures++;if(executeError)throw Error('permission denied');return [{result:{provider:'autodl',rows:[{stock:1},{stock:2}],page_age_seconds:1}}];}},alarms:{create:async()=>{},clear:async()=>{},onAlarm:{addListener:()=>{}}}}};
  const context=vm.createContext(sandbox);sandbox.importScripts=name=>vm.runInContext(source(name),context);
  vm.runInContext(source('background.js'),context);
  return {data,stages,uploads,reloads,queries,get captures(){return captures;},context,deny:()=>executeError=true,message:message=>new Promise(resolve=>listener(message,{},resolve))};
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

test('all configured official platforms are recognized independently of DOM support',()=>{
  const h=harness();
  for(const [url,id,mode] of [
    ['https://featurize.cn/vm/available','featurize','server'],
    ['https://console.suanli.cn/serverless/create','gongji','server'],
    ['https://www.gpufree.cn/market','gpufree','server'],
    ['https://www.matpool.com/host-market/gpu','matpool','server'],
    ['https://siliconflow.cn/reserved','siliconflow','service']
  ]){
    const p=vm.runInContext(`GpuStockPlatform.platformFor(${JSON.stringify(url)})`,h.context);
    assert.equal(p.id,id);assert.equal(p.mode,mode);assert.equal(p.canCapture,false);
  }
  for(const url of ['https://featurize.cn.evil.test/vm/available','https://console.suanli.cn.evil.test/serverless/create','http://featurize.cn/vm/available']){
    assert.equal(vm.runInContext(`GpuStockPlatform.platformFor(${JSON.stringify(url)})`,h.context),null);
  }
});
test('Featurize and Gongji use backend refresh without DOM injection or uploading',async()=>{
  for(const url of ['https://featurize.cn/vm/available','https://console.suanli.cn/serverless/create']){
    const h=harness({url});const info=await h.message({action:'inspect',tabId:4});
    const result=await h.message({action:'start',tabId:4});
    assert.equal(info.platform.mode,'server');assert.equal(result.ok,true);
    assert.equal(h.captures,0);assert.equal(h.uploads.length,0);assert.equal(h.reloads.length,0);
    assert.equal(h.queries.length,1);assert.equal(h.data.targets,undefined);
    assert.equal(h.data['last:4'].stage,'queried');
  }
});
test('official API failure remains recognized and cannot be reported as successful inventory',async()=>{
  const h=harness({url:'https://console.suanli.cn/serverless/create',serverFailure:true});
  const result=await h.message({action:'start',tabId:4});
  assert.equal(result.ok,false);assert.equal(result.recognized,true);
  assert.equal(h.data['last:4'].ok,false);assert.equal(h.captures,0);
  assert(!result.message.includes('未识别为官方'));
});
test('known platform with the wrong browser page gets a resource-list link',async()=>{
  const h=harness({url:'https://autodl.com/console/instance'});
  const info=await h.message({action:'inspect',tabId:4});
  assert.equal(info.platform.id,'autodl');assert.equal(info.platform.canCapture,false);
  const result=await h.message({action:'start',tabId:4});
  assert.equal(result.ok,false);assert(result.message.includes('https://www.autodl.com/market/list'));
});
