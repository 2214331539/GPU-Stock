'use strict';
const $ = id => document.getElementById(id);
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
let providers = seeds, products = [], generatedAt = null, freshness = 180, busy = false, firstLoad = true, failedRequest = false;
let page = 1, selectedProvider = 'available', pageSize = 8, expanded = new Set(), timer;
const oldQuery = new URLSearchParams(location.search);
if (seeds.some(p => p.id === oldQuery.get('provider'))) selectedProvider = oldQuery.get('provider');
if (oldQuery.get('q')) $('search').value = oldQuery.get('q');
function provider(id) { return providers.find(p => p.id === id) || seeds.find(p => p.id === id); }
function stateOf(row) {
  if (row.source_ok === false || failedRequest) return 'stale';
  if (row.status === 'unknown') return 'unknown';
  if (!row.inventory_checked_at || Date.now() - Date.parse(row.inventory_checked_at) > freshness * 1000) return 'stale';
  return row.status;
}
function stockText(row) {
  const status = stateOf(row);
  if (status === 'stale') return '更新延迟，待核实';
  if (status === 'unknown') return '库存待核实';
  if (status === 'soldout') return '已售罄';
  if (row.stock_kind === 'boolean') return '可租 · 数量未公开';
  if (row.stock_kind === 'max') return `单规格最多 ${row.stock} 卡`;
  return `${row.stock} 卡可租`;
}
function readFilters() {
  return {q:$('search').value.trim().toLowerCase(), gpu:$('gpu-filter').value, memory:Number($('vram-filter').value), region:$('region-filter').value, stock:$('stock-filter').value};
}
function matchingRows() {
  const f = readFilters();
  const rows = products.filter(row => {
    if (selectedProvider === 'available') { if (stateOf(row) !== 'available') return false; }
    else if (row.provider !== selectedProvider) return false;
    if (f.gpu !== 'all' && row.gpu !== f.gpu) return false;
    if (row.vram < f.memory) return false;
    if (f.region !== 'all' && row.region !== f.region) return false;
    if (selectedProvider !== 'available' && f.stock !== 'all' && stateOf(row) !== f.stock) return false;
    if (f.q && !`${row.gpu} ${row.vram} ${provider(row.provider).name} ${row.configuration} ${row.region}`.toLowerCase().includes(f.q)) return false;
    return true;
  });
  const sort = $('sort').value;
  const rank = {available:0, unknown:1, soldout:2, stale:3};
  rows.sort((a,b) => sort === 'price-low' ? a.price-b.price : sort === 'price-high' ? b.price-a.price : sort === 'memory' ? b.vram-a.vram || a.price-b.price : rank[stateOf(a)]-rank[stateOf(b)] || b.vram-a.vram || a.price-b.price);
  return rows;
}
function renderNavigation() {
  $('provider-nav').innerHTML = providers.map(p => `<button class="side-link${selectedProvider===p.id?' active':''}" data-provider="${esc(p.id)}"${selectedProvider===p.id?' aria-current="page"':''}>${esc(p.name)}</button>`).join('');
  const available = document.querySelector('[data-provider="available"]');
  available.classList.toggle('active', selectedProvider === 'available');
  if (selectedProvider === 'available') available.setAttribute('aria-current','page'); else available.removeAttribute('aria-current');
  const p = provider(selectedProvider);
  $('list-title').textContent = selectedProvider === 'available' ? '空余 GPU 服务' : p.name;
  document.title = `GPU Stock · ${$('list-title').textContent}`;
  $('provider-website').hidden = !p;
  if (p) $('provider-website').href = p.url;
  $('stock-filter-wrap').hidden = selectedProvider === 'available';
  let notice = '';
  if (p) notice = p.ok === false ? (p.error || '暂时无法连接官方来源，稍后自动重试。') : p.inventory_mode && p.inventory_mode !== 'live' ? p.inventory_note : '';
  $('provider-notice').textContent = notice;
  $('provider-notice').hidden = !notice;
}
function renderUpdates() {
  const failedProviders = providers.filter(p => p.ok === false);
  const staleLive = products.some(p => p.status !== 'unknown' && stateOf(p) === 'stale');
  const node = $('update-status');
  if (firstLoad) node.textContent = '正在查询官方库存…';
  else if (failedRequest) node.textContent = '连接暂时中断，稍后自动重试；旧库存已退出空余列表';
  else if (failedProviders.length) node.textContent = '部分厂商查询暂不可用，稍后自动重试';
  else if (staleLive) node.textContent = '部分库存已过期，正在等待下一次更新';
  else node.textContent = `每分钟自动更新 · 查询于 ${time(generatedAt)}`;
  node.classList.toggle('offline-message', failedRequest || failedProviders.length > 0 || staleLive);
  $('refresh-button').disabled = busy;
  $('refresh-button').classList.toggle('refreshing', busy);
  $('refresh-button').querySelector('span').textContent = busy ? '查询中' : '刷新';
}
function updateOptions() {
  const oldGpu = $('gpu-filter').value, oldRegion = $('region-filter').value;
  const gpus = [...new Set(products.map(p => p.gpu))].sort((a,b) => a.localeCompare(b,'en',{numeric:true}));
  $('gpu-filter').innerHTML = '<option value="all">全部 GPU 型号</option>' + gpus.map(g=>`<option value="${esc(g)}">${esc(g)}</option>`).join('');
  $('gpu-filter').value = gpus.includes(oldGpu) ? oldGpu : 'all';
  const regions = [...new Set(products.map(p => p.region))].sort();
  $('region-filter').innerHTML = '<option value="all">不限地区</option>' + regions.map(r=>`<option value="${esc(r)}">${esc(r)}</option>`).join('');
  $('region-filter').value = regions.includes(oldRegion) ? oldRegion : 'all';
}
function renderRows() {
  const rows = matchingRows(), pages = Math.max(1,Math.ceil(rows.length/pageSize));
  page = Math.min(page,pages);
  const slice = rows.slice((page-1)*pageSize, page*pageSize);
  $('results').setAttribute('aria-busy', String(busy && firstLoad));
  const f = readFilters(), hasFilters = !!f.q || f.gpu!=='all' || f.memory>0 || f.region!=='all' || (selectedProvider!=='available' && f.stock!=='all');
  $('clear-filters').hidden = !hasFilters;
  if (firstLoad && !products.length) {
    $('results').innerHTML = '<div class="loading"><span class="loading-dot"></span>正在查询可租 GPU，请稍候</div>';
  } else if (selectedProvider === 'siliconflow' && !hasFilters && provider('siliconflow').ok) {
    $('results').innerHTML = `<article class="service-entry"><div><h2>预留推理实例</h2><p>面向模型推理的专属算力服务。<br>具体 GPU 配置与交付时间需向厂商确认。</p></div><a class="rent-link" href="https://siliconflow.cn/reserved" target="_blank" rel="noopener noreferrer">查看服务${icon('arrow')}</a></article>`;
  } else if (!slice.length) {
    const p = provider(selectedProvider);
    let title = hasFilters ? '暂无符合条件的商品' : selectedProvider === 'available' ? '暂未查到可核实的空余 GPU' : '暂时无法获取商品信息';
    let text = hasFilters ? '可尝试调整 GPU 型号、显存或地区。' : failedRequest ? '连接恢复后将自动更新，也可以点击刷新重试。' : selectedProvider==='available' ? '可切换左侧厂商查看商品与官方入口。库存未公开或更新失败的资源不会列入这里。' : '请通过官方入口查看实时配置和库存，页面稍后会自动重试。';
    $('results').innerHTML = `<div class="empty"><h2>${title}</h2><p>${text}</p>${hasFilters?'<button data-reset>清除筛选</button>':p?`<a href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">进入厂商官网${icon('arrow')}</a>`:''}</div>`;
  } else {
    $('results').innerHTML = slice.map(row => {
      const s = stateOf(row), detailsOpen = expanded.has(row.id);
      const kind = row.price_label === '按量' ? '按量计费' : row.price_label === '起' ? '起步价' : row.price_label;
      return `<article class="product" data-id="${esc(row.id)}"><div class="product-main"><h2 class="product-title"><a href="${esc(row.url)}" target="_blank" rel="noopener noreferrer">${esc(row.gpu)} · ${row.vram} GB</a></h2><div class="product-meta"><span class="provider-name">${esc(provider(row.provider).name)}</span><span>${esc(row.region)}</span><span>${esc(kind)}</span></div></div><div class="product-aside"><div class="product-price"><span class="currency">¥</span>${price(row.price)}<span class="unit">/ 卡时${row.price_label==='起'?' 起':''}</span></div><div class="stock ${s}"><span class="stock-dot"></span>${esc(stockText(row))}</div></div><div class="product-actions"><div class="product-update"><span class="${s==='stale'?'product-expired':''}">${s==='stale'?'上次成功查询':'查询于'} ${fullTime(row.inventory_checked_at || row.checked_at)}</span><button class="details-toggle" data-detail="${esc(row.id)}" aria-expanded="${detailsOpen}" aria-controls="detail-${esc(row.id)}">说明${icon('chevron')}</button></div><a class="rent-link" href="${esc(row.url)}" target="_blank" rel="noopener noreferrer">${s==='available'?'前往租用':'查看商品'}${icon('arrow')}</a></div><div class="product-details" id="detail-${esc(row.id)}"${detailsOpen?'':' hidden'}>${row.configuration?`配置：${esc(row.configuration)}<br>`:''}${esc(row.note)}${row.member_price!=null?`<br>会员参考价：¥${price(row.member_price)}/卡时，需具备相应资格。`:''}<br><a href="${esc(row.source_url)}" target="_blank" rel="noopener noreferrer">查看官方来源${icon('arrow')}</a></div></article>`;
    }).join('');
  }
  $('pagination').hidden = pages<=1 || firstLoad;
  $('page-label').textContent = `${page} / ${pages}`;
  $('prev-page').disabled = page<=1;
  $('next-page').disabled = page>=pages;
}
function renderNotes() {
  $('source-notes').innerHTML = providers.map(p=>`<div class="source-note"><a href="${esc(p.source_url || p.url)}" target="_blank" rel="noopener noreferrer">${esc(p.name)}${icon('arrow')}</a><p>${esc(p.inventory_note || '正在查询官方来源。')}</p>${p.ok===false?'<p>本次查询失败，未核实库存。</p>':''}</div>`).join('');
}
function render() { renderNavigation();renderUpdates();renderRows(); }
function syncUrl() {
  const url = new URL(location.href);
  url.search = '';
  if (selectedProvider !== 'available') url.searchParams.set('provider',selectedProvider);
  if ($('search').value.trim()) url.searchParams.set('q',$('search').value.trim());
  history.replaceState(null,'',url.pathname+url.search);
}
function clearFilters() {
  $('search').value='';$('gpu-filter').value='all';$('vram-filter').value='0';$('region-filter').value='all';$('stock-filter').value='all';page=1;syncUrl();renderRows();
}
async function queryStock() {
  if (busy) return;
  if (document.hidden && !firstLoad) return;
  busy=true;renderUpdates();
  const controller = new AbortController(), limit = setTimeout(()=>controller.abort(),55000);
  try {
    const response = await fetch('/api/stock',{cache:'no-store',signal:controller.signal});
    if (!response.ok) throw new Error('Source request failed');
    const result = await response.json();
    if (!Array.isArray(result.products) || !Array.isArray(result.providers) || result.providers.length!==seeds.length || !result.generated_at) throw new Error('Invalid response');
    const knownIds = new Set(seeds.map(p=>p.id));
    if (result.providers.some(p=>!knownIds.has(p.id))) throw new Error('Unknown provider');
    // A failed source retains its dated catalog only in that provider's view; it never retains an available flag.
    const failedIds = new Set(result.providers.filter(p=>!p.ok).map(p=>p.id));
    const retained = products.filter(p=>failedIds.has(p.provider)).map(p=>({...p,source_ok:false}));
    products = [...result.products.map(p=>({...p,source_ok:true})),...retained];
    providers = result.providers;
    generatedAt = result.generated_at;
    freshness = result.fresh_for_seconds || 180;
    failedRequest=false;
    updateOptions();
  } catch {
    failedRequest=true;
  } finally {
    clearTimeout(limit);busy=false;firstLoad=false;render();renderNotes();
    clearTimeout(timer);timer=setTimeout(queryStock,60000);
  }
}
document.addEventListener('click',e=>{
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
$('prev-page').addEventListener('click',()=>{page--;renderRows();$('list-title').scrollIntoView({block:'start'});});
$('next-page').addEventListener('click',()=>{page++;renderRows();$('list-title').scrollIntoView({block:'start'});});
$('about-open').addEventListener('click',()=>{$('about-dialog').showModal();});
$('about-close').addEventListener('click',()=>$('about-dialog').close());
$('about-dialog').addEventListener('click',e=>{if(e.target===$('about-dialog')){const r=e.target.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)e.target.close();}});
document.addEventListener('visibilitychange',()=>{if(!document.hidden){clearTimeout(timer);queryStock();}});
setInterval(()=>{if(!document.hidden&&!firstLoad)render();},15000);
window.addEventListener('online',queryStock);
renderNavigation();renderNotes();queryStock();
