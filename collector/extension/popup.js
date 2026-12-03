const status=document.getElementById('status'),detected=document.getElementById('detected');
let tabId;
async function show(){
  const data=await chrome.storage.local.get(['last','targets','last:'+tabId]);
  const targets=data.targets,last=data['last:'+tabId]||data.last;
  status.textContent=!targets?.includes(tabId)?(targets?.length?'当前标签页未开启同步。':'尚未开启同步。'):last?`${last.path}：${last.message} · ${new Date(last.at).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'})}`:targets?.length?'已开启，等待读取并上传商品。':'尚未开启同步。';
}
const ready=(async()=>{
  const [tab]=await chrome.tabs.query({active:true,lastFocusedWindow:true});tabId=tab?.id;
  const info=await chrome.runtime.sendMessage({action:'inspect',tabId});
  detected.textContent=info?.provider?`已识别 ${info.provider==='autodl'?'AutoDL':'SCNet'} · ${info.path}`:`当前地址：${info?.path||'未识别，请在资源页打开此面板'}`;
  await show();
})().catch(()=>{detected.textContent='未能识别标签页，请回到资源页重新打开扩展。';});
for(const action of ['start','stop','probe'])document.getElementById(action).addEventListener('click',async()=>{
  const button=document.getElementById(action);button.disabled=true;
  try{
    await ready;
    const result=await chrome.runtime.sendMessage({action,tabId});
    status.textContent=result?.message||(result?.ok?'服务端连接正常；未发布测试库存。':'操作未完成。');
  }catch{status.textContent='扩展暂未响应，请重新打开此面板。';}finally{button.disabled=false;}
});
chrome.storage.onChanged.addListener(show);show();
