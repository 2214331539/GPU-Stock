const status=document.getElementById('status'),detected=document.getElementById('detected');
const start=document.getElementById('start'),stop=document.getElementById('stop');
const lead=document.getElementById('lead'),intro=document.getElementById('intro'),note=document.getElementById('mode-note'),resource=document.getElementById('resource-link');
let tabId,platform,needsReload=false;
async function show(){
  const data=await chrome.storage.local.get(['targets','last:'+tabId]);
  const last=data['last:'+tabId];
  if(!platform){status.textContent='此网站尚未接入，请从看板进入厂商官网。';return;}
  // Never display another tab's error or success on the current platform.
  const ownLast=last?.provider===platform.id?last:null;
  if(platform.mode==='server'){
    status.textContent=needsReload?'此平台由后台自动更新；重新加载扩展后可使用手动刷新按钮。':ownLast?ownLast.message:'此平台由后台任务自动更新，无需在资源页开启同步。';return;
  }
  if(platform.mode==='service'){status.textContent='该产品未公开 GPU 直租库存。';return;}
  if(!platform.canCapture){status.textContent='已识别官方平台，请先进入资源列表。';return;}
  status.textContent=!data.targets?.includes(tabId)?'当前资源页尚未开启同步。':ownLast?`${ownLast.message} · ${new Date(ownLast.at).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'})}`:'已开启，等待读取并上传商品。';
}
const ready=(async()=>{
  const [tab]=await chrome.tabs.query({active:true,lastFocusedWindow:true});tabId=tab?.id;
  const info=await chrome.runtime.sendMessage({action:'inspect',tabId});
  platform=info?.platform||globalThis.GpuStockPlatform.platformFor(tab?.url);
  needsReload=platform?.mode==='server'&&!Object.hasOwn(info||{},'platform');
  detected.textContent=platform?`已识别 ${platform.name} · ${info.path}`:`当前地址：${info?.path||'未获得标签页地址'}`;
  start.hidden=!platform||platform.mode==='service'||platform.mode==='browser'&&!platform.canCapture;
  stop.hidden=platform?.mode!=='browser';
  if(platform?.mode==='server'){
    lead.textContent=platform.name;intro.textContent='库存由后台自动查询。';
    start.textContent='刷新该厂商数据';note.textContent='后台持续刷新，无需保持这个标签页开启。';
  }else if(platform?.mode==='service'){
    lead.textContent=platform.name;intro.textContent='预留推理实例服务';note.textContent='具体配置与交付时间以厂商官网为准。';
  }else{
    lead.textContent='使用已登录的资源页';intro.textContent='AutoDL / SCNet 在资源列表开启网页采集。';
    start.textContent='开始同步当前标签页';note.textContent='开启后每分钟刷新资源页。仅采集商品字段，登录凭据保留在浏览器内。';
  }
  resource.hidden=!platform;
  if(platform){resource.href=platform.resourceUrl;resource.textContent=platform.mode==='browser'?'打开官方资源列表 ↗':'打开厂商官网 ↗';}
  start.disabled=needsReload;await show();
})().catch(()=>{detected.textContent='未能读取标签页，请重新打开扩展。';});
for(const action of ['start','stop','probe'])document.getElementById(action).addEventListener('click',async()=>{
  const button=document.getElementById(action);button.disabled=true;
  try{
    await ready;
    const result=await chrome.runtime.sendMessage({action,tabId});
    status.textContent=result?.message||(result?.ok?'服务端连接正常；未发布测试库存。':'操作未完成。');
  }catch{status.textContent='扩展暂未响应，请重新打开此面板。';}finally{button.disabled=false;}
});
chrome.storage.onChanged.addListener(()=>{if(platform)show();});
