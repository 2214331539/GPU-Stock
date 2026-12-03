importScripts('platform.js');
const ALARM='gpu-stock-capture';
const locks=new Set();
const {providerFor,safePath}=GpuStockPlatform;
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function settings(){
  const response=await fetch(chrome.runtime.getURL('bridge-config.json'));
  const config=await response.json();
  if(config.endpoint!=='https://gpu-stock-ten.vercel.app/api/browser-stock'||!config.token)throw Error('请使用本机已配置的扩展目录。');
  return config;
}
async function upload(value){
  const config=await settings();
  const response=await fetch(config.endpoint,{method:'POST',headers:{'Content-Type':'application/json',Authorization:'Bearer '+config.token},body:JSON.stringify(value),signal:AbortSignal.timeout(20000)});
  const data=await response.json();
  if(!response.ok)throw Error(response.status===401?'同步授权无效，请联系助手重新配置。':response.status===400?'页面数据暂不完整，请刷新官网资源页后重试。':'服务端暂不可用，稍后自动重试。');
  return data;
}
async function report(tab,stage,message,extra={}){
  const last={tabId:tab.id,path:safePath(tab.url),provider:providerFor(tab.url),stage,ok:stage==='synced',at:Date.now(),message,...extra};
  await chrome.storage.local.set({last,['last:'+tab.id]:last});
  await chrome.action.setBadgeText({text:stage==='synced'?'✓':stage==='error'?'!':'…'});
  await chrome.action.setBadgeBackgroundColor({color:'#555555'});
}
async function capture(tabId){
  if(locks.has(tabId))return {ok:true,message:'正在读取此页面，稍候查看同步结果。'};
  locks.add(tabId);
  let tab={id:tabId};
  try{
    tab=await chrome.tabs.get(tabId);
    if(!providerFor(tab.url))throw Error('未识别为官方资源页：'+safePath(tab.url)+'。请回到 AutoDL 市场或 SCNet 资源列表后重试。');
    await report(tab,'reading','已识别资源页，正在等待可见商品加载…');
    let value;
    for(let attempt=0;attempt<10;attempt++){
      let results;
      try{results=await chrome.scripting.executeScript({target:{tabId},files:['platform.js','capture-dom.js']});}
      catch{throw Error('无法读取此标签页。请回到资源页，重新点击扩展的“开始同步”。');}
      value=results[0]?.result;
      if(value?.error)throw Error(value.error);
      if(value?.page_age_seconds>150){
        await report(tab,'refreshing','页面已较久未刷新，正在刷新官网后重新读取…');
        await chrome.tabs.reload(tabId);
        return {ok:true,message:'正在刷新资源页；读到并上传商品后才会显示同步成功。'};
      }
      if(value?.rows?.length)break;
      if(attempt<9)await pause(1500);
    }
    if(!value?.rows?.length)throw Error('页面已识别，但没有读到库存。请确认登录有效、列表有商品，并显示“空闲/总量”或资源状态。');
    await report(tab,'uploading','已读取 '+value.rows.length+' 条商品，正在上传…',{count:value.rows.length});
    const result=await upload(value);
    if(!Number.isInteger(result.accepted)||result.accepted<1)throw Error('服务器未确认接收商品，请稍后重试。');
    const message='已同步 '+result.accepted+' 条资源；仅覆盖当前页面和筛选范围。';
    await report(tab,'synced',message,{count:result.accepted});
    return {ok:true,message};
  }catch(error){
    const message=error.message||'采集暂未成功';
    await report(tab,'error',message);
    return {ok:false,message};
  }finally{locks.delete(tabId);}
}
async function targetTab(tabId){
  if(Number.isInteger(tabId))return chrome.tabs.get(tabId);
  const [tab]=await chrome.tabs.query({active:true,lastFocusedWindow:true});
  return tab;
}
chrome.runtime.onMessage.addListener((message,sender,reply)=>{
  (async()=>{
    if(message.action==='probe')return upload({action:'probe'});
    if(message.action==='inspect'){
      const tab=await targetTab(message.tabId);
      return {tabId:tab?.id,provider:providerFor(tab?.url),path:safePath(tab?.url)};
    }
    if(message.action==='start'){
      const tab=await targetTab(message.tabId);
      if(!providerFor(tab?.url))throw Error('未识别为官方资源页：'+safePath(tab?.url)+'。请在资源列表所在标签页点击扩展。');
      await chrome.tabs.update(tab.id,{autoDiscardable:false});
      const current=(await chrome.storage.local.get('targets')).targets||[];
      await chrome.storage.local.set({targets:[...new Set([...current,tab.id])]});
      await chrome.alarms.create(ALARM,{periodInMinutes:1});
      return capture(tab.id);
    }
    if(message.action==='stop'){
      await chrome.storage.local.set({targets:[],last:null});
      await chrome.alarms.clear(ALARM);
      await chrome.action.setBadgeText({text:''});
      return {ok:true,message:'已停止同步。看板将保留最近库存记录及采集时间。'};
    }
    return {ok:false,message:'不支持的操作'};
  })().then(reply).catch(error=>reply({ok:false,message:error.message}));
  return true;
});
chrome.tabs.onUpdated.addListener(async(tabId,change)=>{
  if(change.status!=='complete')return;
  const targets=(await chrome.storage.local.get('targets')).targets||[];
  if(targets.includes(tabId))await capture(tabId);
});
chrome.alarms.onAlarm.addListener(async alarm=>{
  if(alarm.name!==ALARM)return;
  const targets=(await chrome.storage.local.get('targets')).targets||[],remaining=[];
  for(const tabId of targets){
    try{
      const tab=await chrome.tabs.get(tabId);
      remaining.push(tabId);
      if(providerFor(tab.url)&&!locks.has(tabId))await chrome.tabs.reload(tabId);
    }catch{}
  }
  await chrome.storage.local.set({targets:remaining});
});
