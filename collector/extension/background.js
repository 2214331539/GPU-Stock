const ALARM='gpu-stock-capture';
const locks=new Set();
const allowed=url=>/^https:\/\/www\.(autodl\.com\/market\/|scnet\.cn\/ui\/)/.test(url||'');
async function settings(){
  const response=await fetch(chrome.runtime.getURL('bridge-config.json'));
  const config=await response.json();
  if(config.endpoint!=='https://gpu-stock-ten.vercel.app/api/browser-stock'||!config.token)throw Error('请使用本机已配置的扩展目录。');
  return config;
}
async function upload(value){
  const config=await settings();
  const response=await fetch(config.endpoint,{method:'POST',headers:{'Content-Type':'application/json',Authorization:'Bearer '+config.token},body:JSON.stringify(value)});
  const data=await response.json();
  if(!response.ok)throw Error(response.status===401?'同步授权无效，请联系助手重新配置。':response.status===400?'页面数据暂不完整，请刷新官网资源页后重试。':'服务端暂不可用，稍后自动重试。');
  return data;
}
async function capture(tabId){
  if(locks.has(tabId))return;
  locks.add(tabId);
  try{
    const tab=await chrome.tabs.get(tabId);
    if(!allowed(tab.url))throw Error('请先在官网手动登录并进入资源列表。');
    const results=await chrome.scripting.executeScript({target:{tabId},files:['capture-dom.js']});
    const value=results[0]?.result;
    if(value?.error)throw Error(value.error);
    if(!value?.rows?.length)throw Error('没有读到可核实库存。请完成登录、等待列表加载，或停留在显示库存的资源页。');
    if(value.page_age_seconds>175)throw Error('页面已超过 3 分钟未刷新，请刷新后再同步。');
    const result=await upload(value);
    await chrome.storage.local.set({last:{ok:true,provider:value.provider,count:result.accepted,at:Date.now(),message:'已同步 '+result.accepted+' 条当前页面资源'}});
    await chrome.action.setBadgeText({text:'✓'});
    await chrome.action.setBadgeBackgroundColor({color:'#353535'});
  }catch(error){
    await chrome.storage.local.set({last:{ok:false,at:Date.now(),message:error.message||'采集暂未成功'}});
    await chrome.action.setBadgeText({text:'!'});
    await chrome.action.setBadgeBackgroundColor({color:'#777777'});
  }finally{locks.delete(tabId);}
}
chrome.runtime.onMessage.addListener((message,sender,reply)=>{
  (async()=>{
    if(message.action==='probe')return upload({action:'probe'});
    if(message.action==='start'){
      const [tab]=await chrome.tabs.query({active:true,currentWindow:true});
      if(!allowed(tab?.url))throw Error('请先在普通浏览器中打开已登录的 AutoDL 或 SCNet 资源列表页。');
      const current=(await chrome.storage.local.get('targets')).targets||[];
      const targets=[...new Set([...current,tab.id])];
      await chrome.storage.local.set({targets});
      await chrome.alarms.create(ALARM,{periodInMinutes:1});
      // Refreshing the source, not rereading an old DOM, renews inventory freshness.
      await chrome.tabs.reload(tab.id);
      return {ok:true,message:'已开启。资源页将每分钟刷新；仅同步当前页和当前筛选范围。'};
    }
    if(message.action==='stop'){
      await chrome.storage.local.set({targets:[]});
      await chrome.alarms.clear(ALARM);
      await chrome.action.setBadgeText({text:''});
      return {ok:true,message:'已停止自动刷新与采集。线上旧库存会在有效期后退出。'};
    }
  })().then(result=>reply(result)).catch(error=>reply({ok:false,message:error.message}));
  return true;
});
chrome.tabs.onUpdated.addListener(async(tabId,change)=>{
  if(change.status!=='complete')return;
  const targets=(await chrome.storage.local.get('targets')).targets||[];
  if(targets.includes(tabId)){
    // SPA pages can finish their initial document before the resource list arrives.
    setTimeout(()=>capture(tabId),8000);
  }
});
chrome.alarms.onAlarm.addListener(async alarm=>{
  if(alarm.name!==ALARM)return;
  const targets=(await chrome.storage.local.get('targets')).targets||[];
  for(const tabId of targets){
    try{
      const tab=await chrome.tabs.get(tabId);
      if(allowed(tab.url))await chrome.tabs.reload(tabId);
    }catch{
      await chrome.storage.local.set({targets:targets.filter(id=>id!==tabId)});
    }
  }
});
