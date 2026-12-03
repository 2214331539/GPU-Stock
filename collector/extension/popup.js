const status=document.getElementById('status');
async function show(){
  const {last,targets}=await chrome.storage.local.get(['last','targets']);
  status.textContent=last?`${last.message} · ${new Date(last.at).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'})}`:targets?.length?'已开启，等待页面库存加载。':'尚未开启同步。';
}
for(const action of ['start','stop','probe'])document.getElementById(action).addEventListener('click',async()=>{
  const button=document.getElementById(action);button.disabled=true;
  try{const result=await chrome.runtime.sendMessage({action});status.textContent=result?.message||(result?.ok?'服务端连接正常；未发布测试库存。':'操作未完成。');}catch{status.textContent='扩展暂未响应，请重新打开此面板。';}finally{button.disabled=false;}
});
chrome.storage.onChanged.addListener(show);show();
