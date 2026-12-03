import {inventoryState,hasAvailableRecord,buildPriceSummary,responseClockOffset,refreshDelay} from './market.mjs';
import {mergeProviderUpdate,patchChildren} from './live-state.mjs';
const $ = id => document.getElementById(id);
const resultMarkup={set value(markup){patchChildren($('results'),markup);}};
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const icon = name => `<svg aria-hidden="true"><use href="#${name}-icon"/></svg>`;
const price = n => Number(n).toLocaleString('zh-CN', {minimumFractionDigits:2, maximumFractionDigits:2});
const time = stamp => stamp ? new Intl.DateTimeFormat('zh-CN', {timeZone:'Asia/Shanghai',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false}).format(new Date(stamp)) : '—';
const fullTime = stamp => stamp ? new Intl.DateTimeFormat('zh-CN', {timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false}).format(new Date(stamp)) : '尚未核实';
const seeds = [
  {id:'gongji',name:'共绩算力',url:'https://console.suanli.cn/training'},
  {id:'scnet',name:'中科曙光 / SCNet',url:'https://www.scnet.cn/ui/mall/search/resource'},
  {id:'siliconflow',name:'硅基流动',url:'https://siliconflow.cn/reserved'},
  {id:'autodl',name:'AutoDL',url:'https://www.autodl.com/market/list'},
  {id:'gpufree',name:'算力自由',url:'https://www.gpufree.cn/market'},
  {id:'featurize',name:'Featurize',url:'https://featurize.cn/vm/available'},
  {id:'matpool',name:'矩池云',url:'https://www.matpool.com/host-market/gpu'}
];
let providers = seeds.map(p=>({...p,pending:true})), products = [], generatedAt = null, freshness = 180, busy = false, firstLoad = true, failedRequest = false;
let page = 1, selectedProvider = 'available', pageSize = 8, expanded = new Set();
let clockOffset = 0, averageScope = 'public', currentAverages = [], expandedSummaries = new Set();
let revisions={},renderQueued=false;
const pending=new Set(),sourceTimers=new Map(),cacheKey='gpu-stock-market-v2';
const views = {available:'空余 GPU 服务',averages:'型号均价',inventory:'库存接入'};
const serverNow = () => Date.now() + clockOffset;
const oldQuery = new URLSearchParams(location.search);
if (seeds.some(p => p.id === oldQuery.get('provider'))) selectedProvider = oldQuery.get('provider');
if (['averages','inventory'].includes(oldQuery.get('view'))) selectedProvider = oldQuery.get('view');
if (oldQuery.get('q')) $('search').value = oldQuery.get('q');
function provider(id) { return providers.find(p => p.id === id) || seeds.find(p => p.id === id); }
function stateOf(row) {
  return inventoryState(row,{now:serverNow(),freshness,requestFailed:failedRequest});
}
function stockText(row) {
  const status = row.status;
  if (row.stock_kind === 'level' && row.stock_label) return row.stock_label;
  if (status === 'unknown') return '库存待核实';
  if (status === 'soldout') return '已售罄';
  if (row.stock_kind === 'boolean') return '有货 · 余量未公开';
  if (row.stock_kind === 'resource_units') return `${row.stock} 个资源单元`;
  if (row.stock_kind === 'elastic_count') return `${row.stock} 卡可调度`;
  if (row.stock_kind === 'max') return `单规格最多 ${row.stock} 卡`;
  return `${row.stock} 卡可租`;
}
function readFilters() {
  return {q:$('search').value.trim().toLowerCase(), gpu:$('gpu-filter').value, memory:Number($('vram-filter').value), region:$('region-filter').value, stock:$('stock-filter').value};
}
function matchingRows() {
  const f = readFilters();
  const rows = products.filter(row => {
    if (selectedProvider === 'available') { if (!hasAvailableRecord(row)) return false; }
    else if (row.provider !== selectedProvider) return false;
    if (f.gpu !== 'all' && row.gpu !== f.gpu) return false;
    if (row.vram < f.memory) return false;
    if (f.region !== 'all' && row.region !== f.region) return false;
    if (selectedProvider !== 'available' && f.stock !== 'all') {
      if(f.stock==='historical' ? stateOf(row)!=='stale' : f.stock==='available' ? !hasAvailableRecord(row) : row.status!==f.stock)return false;
    }
    if (f.q && !`${row.gpu} ${row.vram} ${provider(row.provider).name} ${row.configuration} ${row.region}`.toLowerCase().includes(f.q)) return false;
    return true;
  });
  const sort = $('sort').value;
  const rank = {available:0, unknown:1, soldout:2, stale:3};
  const comparePrice=(a,b,reverse=false)=>a.price==null?b.price==null?0:1:b.price==null?-1:reverse?b.price-a.price:a.price-b.price;
  rows.sort((a,b) => sort === 'price-low' ? comparePrice(a,b) : sort === 'price-high' ? comparePrice(a,b,true) : sort === 'memory' ? b.vram-a.vram || comparePrice(a,b) : rank[stateOf(a)]-rank[stateOf(b)] || b.vram-a.vram || comparePrice(a,b));
  return rows;
}
function renderNavigation() {
  patchChildren($('provider-nav'),providers.map(p => `<button class="side-link${selectedProvider===p.id?' active':''}" data-provider="${esc(p.id)}"${selectedProvider===p.id?' aria-current="page"':''}>${esc(p.name)}</button>`).join(''));
  for (const id of Object.keys(views)) {
    const button=document.querySelector(`[data-provider="${id}"]`);
    button.classList.toggle('active',selectedProvider===id);
    if(selectedProvider===id)button.setAttribute('aria-current','page');else button.removeAttribute('aria-current');
  }
  const p = provider(selectedProvider);
  $('list-title').textContent = views[selectedProvider] || p.name;
  document.title = `GPU Stock · ${$('list-title').textContent}`;
  $('provider-website').hidden = !p;
  if (p) $('provider-website').href = p.url;
  $('stock-filter-wrap').hidden = !!views[selectedProvider];
  $('average-toolbar').hidden = selectedProvider!=='averages';
  $('average-method').hidden = selectedProvider!=='averages';
  $('search-form').hidden = selectedProvider==='inventory';
  $('filters').hidden = selectedProvider==='inventory';
  $('sort').parentElement.hidden = selectedProvider==='inventory';
  $('sort').querySelector('[value="recommended"]').textContent=selectedProvider==='averages'?'厂商样本优先':'默认排序';
  $('main-content').dataset.view=selectedProvider;
  $('results').setAttribute('aria-label', selectedProvider==='averages'?'型号与显存均价':selectedProvider==='inventory'?'厂商库存接入情况':'GPU 商品列表');
  $('results').dataset.view=selectedProvider;
  document.querySelector('.list-footer').textContent=selectedProvider==='averages'?'均价仅为当前已接入厂商的样本参考，不代表全市场，也不含存储与流量费用。':selectedProvider==='inventory'?'有货状态、卡数、资源单元数分别展示。需鉴权的接口仅在服务器读取 Token。':'保留最近库存记录；上次库存按标注时间展示，实际余量与费用以官网为准。';
  let notice = '';
  if (p) notice = p.ok === false ? (p.error || '暂时无法连接官方来源，稍后自动重试。') : p.inventory_mode && p.inventory_mode !== 'live' ? p.inventory_note : '';
  $('provider-notice').textContent = notice;
  $('provider-notice').hidden = !notice;
}
function renderUpdates() {
  const failedProviders = providers.filter(p => p.ok === false || p.inventory_ok === false);
  const staleLive = products.some(p => p.status !== 'unknown' && stateOf(p) === 'stale');
  const node = $('update-status');
  if (firstLoad) node.textContent = '正在查询官方库存…';
  else if (busy) node.textContent = '正在后台更新，已显示的结果可继续使用';
  else if (failedRequest) node.textContent = '正在重连，继续显示最近库存记录';
  else if (failedProviders.length) node.textContent = '已保留最近结果，未完成的来源会自动重试';
  else if (staleLive) node.textContent = '显示最近库存记录，后台自动更新';
  else node.textContent = `每分钟自动更新 · 查询于 ${time(generatedAt)}`;
  node.classList.remove('offline-message');
  $('refresh-button').disabled = false;
  $('refresh-button').classList.toggle('refreshing', busy);
  $('refresh-button').querySelector('span').textContent = busy ? '查询中' : '刷新';
}
function updateOptions() {
  for(const [id,field,label] of [['gpu-filter','gpu','全部 GPU 型号'],['region-filter','region','不限地区']]){
    const select=$(id),previous=select.value;
    const values=[...new Set(products.map(p=>p[field]))];
    if(previous!=='all'&&!values.includes(previous))values.push(previous);
    values.sort((a,b)=>a.localeCompare(b,'zh-CN',{numeric:true}));
    const markup=`<option value="all">${label}</option>`+values.map(v=>`<option value="${esc(v)}">${esc(v)}</option>`).join('');
    patchChildren(select,markup);select.value=previous;
  }
}
function renderRows() {
  if (selectedProvider==='averages') {renderAverages();return;}
  if (selectedProvider==='inventory') {renderInventory();return;}
  const rows = matchingRows(), pages = Math.max(1,Math.ceil(rows.length/pageSize));
  page = Math.min(page,pages);
  const slice = rows.slice((page-1)*pageSize, page*pageSize);
  $('results').setAttribute('aria-busy', String(busy && firstLoad));
  const f = readFilters(), hasFilters = !!f.q || f.gpu!=='all' || f.memory>0 || f.region!=='all' || (selectedProvider!=='available' && f.stock!=='all');
  $('clear-filters').hidden = !hasFilters;
  if (firstLoad && !products.length) {
    resultMarkup.value = '<div class="loading"><span class="loading-dot"></span>正在查询可租 GPU，请稍候</div>';
  } else if (selectedProvider === 'siliconflow' && !hasFilters && provider('siliconflow').ok) {
    resultMarkup.value = `<article class="service-entry"><div><h2>预留推理实例</h2><p>面向模型推理的专属算力服务。<br>具体 GPU 配置与交付时间需向厂商确认。</p></div><a class="rent-link" href="https://siliconflow.cn/reserved" target="_blank" rel="noopener noreferrer">查看服务${icon('arrow')}</a></article>`;
  } else if (!slice.length) {
    const p = provider(selectedProvider);
    let title = hasFilters ? '暂无符合条件的商品' : selectedProvider === 'available' ? '暂未查到可核实的空余 GPU' : '暂时无法获取商品信息';
    let text = hasFilters ? '可尝试调整 GPU 型号、显存或地区。' : failedRequest ? '连接恢复后将自动更新，也可以点击刷新重试。' : selectedProvider==='available' ? '可切换左侧厂商查看商品与官方入口。库存未公开或更新失败的资源不会列入这里。' : '请通过官方入口查看实时配置和库存，页面稍后会自动重试。';
    const inventorySources=providers.filter(p=>p.inventory_mode==='live');
    const noInventoryConnection=selectedProvider==='available'&&!hasFilters&&(failedRequest||inventorySources.length>0&&inventorySources.every(p=>!p.ok));
    if(noInventoryConnection){title='库存来源暂时连接失败';text='当前未能取得有效库存，不代表平台已售罄。稍后会自动重试，也可以查看各厂商接入状态。';}
    resultMarkup.value = `<div class="empty"><h2>${title}</h2><p>${text}</p>${hasFilters?'<button data-reset>清除筛选</button>':noInventoryConnection?'<button data-provider="inventory">查看库存接入状态</button>':p?`<a href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">进入厂商官网${icon('arrow')}</a>`:''}</div>`;
  } else {
    resultMarkup.value = slice.map(row => {
      const s = stateOf(row), detailsOpen = expanded.has(row.id);
      const kind = row.price_label === '按量' ? '按量计费' : row.price_label === '起' ? '起步价' : row.price_label;
      return `<article class="product" data-id="${esc(row.id)}"><div class="product-main"><h2 class="product-title"><a href="${esc(row.url)}" target="_blank" rel="noopener noreferrer">${esc(row.gpu)} · ${row.vram>0?row.vram+' GB':'显存待核实'}</a></h2><div class="product-meta"><span class="provider-name">${esc(provider(row.provider).name)}</span><span>${esc(row.region)}</span><span>${esc(row.service_label || kind)}</span></div></div><div class="product-aside"><div class="product-price">${row.price==null?'<span class="price-pending">价格待核实</span>':`<span class="currency">¥</span>${price(row.price)}<span class="unit">/ 卡时${row.price_label==='起'?' 起':''}</span>`}</div><div class="stock ${s}"><span class="stock-label">${s==='stale'?'上次库存':'库存'}</span><strong>${esc(stockText(row))}</strong></div></div><div class="product-actions"><div class="product-update"><span class="${s==='stale'?'product-expired':''}">${s==='stale'?'采集于':'查询于'} ${fullTime(row.inventory_checked_at || row.checked_at)}</span><button class="details-toggle" data-detail="${esc(row.id)}" aria-expanded="${detailsOpen}" aria-controls="detail-${esc(row.id)}">说明${icon('chevron')}</button></div><a class="rent-link" href="${esc(row.url)}" target="_blank" rel="noopener noreferrer">${s==='available'?'前往租用':'查看商品'}${icon('arrow')}</a></div><div class="product-details" id="detail-${esc(row.id)}"${detailsOpen?'':' hidden'}>${row.configuration?`配置：${esc(row.configuration)}<br>`:''}${esc(row.note)}${row.member_price!=null?`<br>会员参考价：¥${price(row.member_price)}/卡时，需具备相应资格。`:''}<br><a href="${esc(row.source_url)}" target="_blank" rel="noopener noreferrer">查看官方来源${icon('arrow')}</a></div></article>`;
    }).join('');
  }
  $('pagination').hidden = pages<=1 || firstLoad;
  $('page-label').textContent = `${page} / ${pages}`;
  $('prev-page').disabled = page<=1;
  $('next-page').disabled = page>=pages;
}

function renderAverages() {
  const f=readFilters();
  const rows=products.filter(row=>(f.gpu==='all'||row.gpu===f.gpu)&&row.vram>=f.memory&&(f.region==='all'||row.region===f.region)&&(!f.q||`${row.gpu} ${row.vram} ${provider(row.provider).name} ${row.region}`.toLowerCase().includes(f.q)));
  currentAverages=buildPriceSummary(rows,{scope:averageScope,now:serverNow(),freshness,requestFailed:failedRequest});
  const sort=$('sort').value;
  if(sort==='recommended')currentAverages.sort((a,b)=>b.providerCount-a.providerCount||b.vram-a.vram||a.gpu.localeCompare(b.gpu,'en',{numeric:true}));
  if(sort==='price-low')currentAverages.sort((a,b)=>a.mean-b.mean);
  if(sort==='price-high')currentAverages.sort((a,b)=>b.mean-a.mean);
  const pages=Math.max(1,Math.ceil(currentAverages.length/pageSize));page=Math.min(page,pages);
  const slice=currentAverages.slice((page-1)*pageSize,page*pageSize);
  for(const button of document.querySelectorAll('[data-average-scope]')){const selected=button.dataset.averageScope===averageScope;button.classList.toggle('selected',selected);button.setAttribute('aria-pressed',String(selected));}
  $('clear-filters').hidden=!f.q&&f.gpu==='all'&&f.memory===0&&f.region==='all';
  $('export-averages').disabled=!currentAverages.length;
  $('results').setAttribute('aria-busy',String(firstLoad));
  if(!slice.length){resultMarkup.value=`<div class="empty"><h2>${firstLoad?'正在查询报价':averageScope==='available'?'暂无已核实有货的有效价格样本':'暂无有效报价样本'}</h2><p>可调整筛选条件或切换统计口径。没有价格或尚未核实的价格不会被记为零。</p></div>`;}
  else resultMarkup.value=`<div class="summary-table-wrap"><table class="summary-table"><thead><tr><th>型号 / 单卡显存</th><th>均价 · 元/卡时</th><th>最低–最高</th><th>样本厂商</th><th>报价明细</th></tr></thead><tbody>${slice.map(group=>`<tr class="summary-row" data-group="${esc(group.key)}"><td><strong>${esc(group.gpu)}</strong><span class="summary-memory">${group.vram} GB</span></td><td class="mean-price">¥${price(group.mean)}</td><td class="summary-range">¥${price(group.min)}–${price(group.max)}</td><td>${group.providerCount} 家</td><td><button class="details-toggle" data-summary="${esc(group.key)}" aria-expanded="${expandedSummaries.has(group.key)}">查看${icon('chevron')}</button></td></tr>${expandedSummaries.has(group.key)?`<tr class="summary-expanded"><td colspan="5"><div class="summary-samples">${group.samples.map(sample=>`<a href="${esc(sample.url)}" target="_blank" rel="noopener noreferrer"><span>${esc(provider(sample.provider).name)}</span><span>¥${price(sample.price)}/卡时${sample.price_label==='起'?' 起':''}</span><span class="sample-stock ${stateOf(sample)}">${stateOf(sample)==='stale'?'上次：':''}${esc(stockText(sample))}</span>${icon('arrow')}</a>`).join('')}</div><p class="sample-method">每家厂商仅取当前范围内最低公开报价，${group.quoteCount} 条原始报价归并为 ${group.providerCount} 家厂商样本。${group.hasStartingPrice?'本组含起步价。':''}</p></td></tr>`:''}`).join('')}</tbody></table></div>`;
  $('pagination').hidden=pages<=1||firstLoad;$('page-label').textContent=`${page} / ${pages}`;$('prev-page').disabled=page<=1;$('next-page').disabled=page>=pages;
}

function renderInventory() {
  $('pagination').hidden=true;
  $('results').setAttribute('aria-busy',String(firstLoad));
  resultMarkup.value=`<div class="inventory-intro">显示各来源的最近采集状态。同步中断时保留上次库存和时间，新数据到达后自动替换。</div><div class="inventory-table">${providers.map(p=>{
    const live=p.ok&&p.inventory_mode==='live'&&!failedRequest&&p.inventory_checked_at&&serverNow()-Date.parse(p.inventory_checked_at)<=freshness*1000;
    const hasRecord=products.some(row=>row.provider===p.id&&Number.isFinite(Date.parse(row.inventory_checked_at)));
    const label=p.pending?'正在查询':!live&&hasRecord?'显示最近库存记录':p.ok===false?'来源连接失败':p.inventory_mode==='live'?live?(p.browser_capture?'已同步浏览器资源状态':p.id==='gpufree'?'已接入有货状态':p.id==='gongji'?'已接入资源单元库存':p.id==='autodl'?'已接入弹性 GPU 库存':'已接入可租数量'):'显示最近库存记录':p.inventory_mode==='auth_error'?'官方接口拒绝授权':p.inventory_mode==='inventory_error'?'库存查询暂不可用':p.browser_capture_configured?'等待浏览器同步':p.id==='siliconflow'?'未公开 GPU 直租库存':p.id==='scnet'?'未公开可核实余量':'待配置库存授权';
    const available=products.filter(row=>row.provider===p.id&&stateOf(row)==='available').length;
    return `<article class="inventory-provider"><div class="inventory-provider-heading"><strong>${esc(p.name)}</strong><span class="inventory-connection ${live?'connected':''}">${label}</span></div><p>${esc(p.inventory_note || '正在查询官方来源。')}</p><div class="inventory-provider-footer"><span>${live?`最近核实 ${fullTime(p.inventory_checked_at)} · ${available} 项可租规格`:hasRecord?`库存采集于 ${fullTime(products.filter(row=>row.provider===p.id&&row.inventory_checked_at).map(row=>row.inventory_checked_at).sort().at(-1))}`:p.catalog_ok===false?'暂无公开报价记录':p.ok?`公开报价查询于 ${fullTime(p.checked_at)}`:'未核实库存'}</span><button class="inventory-browse" data-provider="${esc(p.id)}">查看商品${icon('arrow')}</button></div>${p.credential_name?`<details class="credential-help"><summary>如何接入库存</summary><p>将 <code>${esc(p.credential_name)}</code> 配置为 Vercel Production Secret，重新部署后生效。不需要把密码或 Token 发到聊天或填在本站。</p><div><a href="${esc(p.setup_url || p.docs_url || p.url)}" target="_blank" rel="noopener noreferrer">官方 Token 说明${icon('arrow')}</a><a href="https://vercel.com/pand7706-6326/gpu-stock/settings/environment-variables" target="_blank" rel="noopener noreferrer">Vercel 环境变量${icon('arrow')}</a></div></details>`:''}</article>`;
  }).join('')}</div>`;
}

function exportAverages() {
  if(!currentAverages.length)return;
  const quote=value=>'"'+String(value??'').replace(/"/g,'""')+'"';
  const header=['GPU型号','单卡显存GB','均价元每卡时','最低价','最高价','样本厂商数','原始报价条数','统计范围','是否含起步价','厂商与报价','查询时间UTC'];
  const rows=currentAverages.map(g=>[g.gpu,g.vram,g.mean.toFixed(2),g.min.toFixed(2),g.max.toFixed(2),g.providerCount,g.quoteCount,averageScope==='available'?'仅已核实有货报价':'公开报价（包含库存待核实及售罄）',g.hasStartingPrice?'是':'否',g.samples.map(r=>`${provider(r.provider).name}: ${r.price.toFixed(2)}`).join('；'),generatedAt]);
  const blob=new Blob(['\ufeff'+[header,...rows].map(r=>r.map(quote).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'});
  const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=`GPU型号均价_${averageScope}_${generatedAt?.slice(0,10)||'当前'}.csv`;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),3000);
}
function renderNotes() {
  $('source-notes').innerHTML = providers.map(p=>`<div class="source-note"><a href="${esc(p.source_url || p.url)}" target="_blank" rel="noopener noreferrer">${esc(p.name)}${icon('arrow')}</a><p>${esc(p.inventory_note || '正在查询官方来源。')}</p>${p.ok===false?'<p>本次查询失败，未核实库存。</p>':''}</div>`).join('');
}
function render() { renderNavigation();renderUpdates();renderRows(); }
function syncUrl() {
  const url = new URL(location.href);
  url.search = '';
  if (['averages','inventory'].includes(selectedProvider))url.searchParams.set('view',selectedProvider);
  else if (selectedProvider !== 'available') url.searchParams.set('provider',selectedProvider);
  if ($('search').value.trim()) url.searchParams.set('q',$('search').value.trim());
  history.replaceState(null,'',url.pathname+url.search);
}
function clearFilters() {
  $('search').value='';$('gpu-filter').value='all';$('vram-filter').value='0';$('region-filter').value='all';$('stock-filter').value='all';page=1;syncUrl();renderRows();
}
function queueRender(){
  if(renderQueued)return;renderQueued=true;
  requestAnimationFrame(()=>{renderQueued=false;updateOptions();render();renderNotes();});
}
function saveCache(){
  try{localStorage.setItem(cacheKey,JSON.stringify({version:2,providers,products,revisions,generatedAt,clockOffset,savedAt:Date.now()}));}catch{}
}
function restoreCache(){
  try{
    const data=JSON.parse(localStorage.getItem(cacheKey));
    if(data?.version!==2||!Array.isArray(data.products)||!Array.isArray(data.providers)||!Number.isFinite(data.savedAt)||Date.now()<data.savedAt-60000)return;
    const ids=new Set(seeds.map(p=>p.id));
    if(data.providers.some(p=>!ids.has(p.id))||data.products.some(p=>!ids.has(p.provider)))return;
    providers=data.providers;products=data.products;revisions=data.revisions||{};generatedAt=data.generatedAt;clockOffset=Number(data.clockOffset)||0;
    firstLoad=!products.length;updateOptions();render();
  }catch{}
}
function applyResult(result,response){
  const ids=new Set(seeds.map(p=>p.id));
  if(!Array.isArray(result.providers)||result.providers.some(p=>!ids.has(p.id))||(!Array.isArray(result.products)&&!result.delta))throw Error('Invalid provider response');
  const merged=mergeProviderUpdate({providers,products,revisions},result);
  providers=merged.providers;products=merged.products;revisions=merged.revisions;
  clockOffset=responseClockOffset(response.headers);
  if(result.generated_at&&(!generatedAt||result.generated_at>generatedAt))generatedAt=result.generated_at;
  freshness=result.fresh_for_seconds||180;firstLoad=products.length===0&&pending.size>0;
  failedRequest=providers.every(p=>p.ok===false);saveCache();queueRender();
}
async function refreshProvider(id,full=false){
  if(pending.has(id))return;
  if(document.hidden&&!firstLoad){sourceTimers.set(id,setTimeout(()=>refreshProvider(id),15000));return;}
  clearTimeout(sourceTimers.get(id));pending.add(id);busy=true;renderUpdates();
  const controller=new AbortController(),limit=setTimeout(()=>controller.abort(),55000);
  try{
    for(let attempt=0;attempt<2;attempt++){
    const url=new URL('/api/stock',location.origin);url.searchParams.set('provider',id);
    if(!full&&attempt===0&&revisions[id])url.searchParams.set('since',revisions[id]);
    const response=await fetch(url,{cache:'no-store',signal:controller.signal});
    if(!response.ok)throw Error('Source request failed');
    const result=await response.json();
    if(result.delta&&result.delta.base_revision!==revisions[id]){
      if(attempt===0)continue;
      throw Error('delta_base_mismatch');
    }
    applyResult(result,response);break;
    }
  }catch{
    // Local failure flags are outside the server revision. Recover with a full
    // provider response so an unchanged delta cannot leave rows stuck stale.
    delete revisions[id];
    providers=providers.map(p=>p.id===id?{...p,pending:false,ok:false,error:'本次查询未完成，保留上次结果，稍后重试。'}:p);
    products=products.map(row=>row.provider===id?{...row,source_ok:false}:row);
    failedRequest=providers.every(p=>p.ok===false);saveCache();
  }finally{
    clearTimeout(limit);pending.delete(id);busy=pending.size>0;
    if(!busy)firstLoad=false;
    queueRender();sourceTimers.set(id,setTimeout(()=>refreshProvider(id),refreshDelay([provider(id)])));
  }
}
function queryStock(){for(const p of seeds)refreshProvider(p.id);}
async function hydrateSnapshot(){
  try{
    const response=await fetch('/api/stock?mode=snapshot',{cache:'no-store',signal:AbortSignal.timeout(12000)});
    if(response.ok)applyResult(await response.json(),response);
  }catch{}
}
document.addEventListener('click',e=>{
  const scope=e.target.closest('[data-average-scope]');
  if(scope){averageScope=scope.dataset.averageScope;page=1;renderAverages();return;}
  const summary=e.target.closest('[data-summary]');
  if(summary){const key=summary.dataset.summary;if(expandedSummaries.has(key))expandedSummaries.delete(key);else expandedSummaries.add(key);renderAverages();return;}
  const nav = e.target.closest('[data-provider]');
  if (nav) {
    selectedProvider=nav.dataset.provider;page=1;$('stock-filter').value='all';syncUrl();render();
    return;
  }
  const details = e.target.closest('[data-detail]');
  if (details) {
    const id=details.dataset.detail;
    if (expanded.has(id)) expanded.delete(id);else expanded.add(id);
    details.setAttribute('aria-expanded',String(expanded.has(id)));
    $('detail-'+id).hidden=!expanded.has(id);
  }
  if (e.target.closest('[data-reset]')) clearFilters();
});
$('search-form').addEventListener('submit',e=>{e.preventDefault();page=1;syncUrl();renderRows();});
$('search').addEventListener('input',()=>{page=1;syncUrl();renderRows();});
for (const id of ['gpu-filter','vram-filter','region-filter','stock-filter','sort']) $(id).addEventListener('change',()=>{page=1;renderRows();});
$('clear-filters').addEventListener('click',clearFilters);
$('refresh-button').addEventListener('click',queryStock);
$('export-averages').addEventListener('click',exportAverages);
$('prev-page').addEventListener('click',()=>{page--;renderRows();$('list-title').scrollIntoView({block:'start'});});
$('next-page').addEventListener('click',()=>{page++;renderRows();$('list-title').scrollIntoView({block:'start'});});
$('about-open').addEventListener('click',()=>{$('about-dialog').showModal();});
$('about-close').addEventListener('click',()=>$('about-dialog').close());
$('about-dialog').addEventListener('click',e=>{if(e.target===$('about-dialog')){const r=e.target.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)e.target.close();}});
document.addEventListener('visibilitychange',()=>{if(!document.hidden)queryStock();});
setInterval(()=>{if(!document.hidden&&!firstLoad)render();},15000);
window.addEventListener('online',queryStock);
renderNavigation();renderNotes();restoreCache();hydrateSnapshot();queryStock();
