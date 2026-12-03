export function inventoryState(row, {now = Date.now(), freshness = 180, requestFailed = false} = {}) {
  if (row.source_ok === false || requestFailed) return 'stale';
  if (row.status === 'unknown') return 'unknown';
  const checked = Date.parse(row.inventory_checked_at);
  if (!Number.isFinite(checked) || now - checked > freshness * 1000) return 'stale';
  return row.status;
}

// A dated available record stays useful even when its live verification expires.
// Unknown inventory and last-known sold-out resources never enter this list.
export function hasAvailableRecord(row) {
  return row.status === 'available' && Number.isFinite(Date.parse(row.inventory_checked_at));
}

// Each provider contributes one public hourly quote to a model/VRAM group.
// Counts are providers, never GPUs, hosts, driver variants, or regions.
export function buildPriceSummary(rows, {scope = 'public', now = Date.now(), freshness = 180, requestFailed = false} = {}) {
  const groups = new Map();
  for (const row of rows) {
    if (requestFailed || row.source_ok === false || row.currency !== 'CNY' || row.unit !== '卡时') continue;
    if (typeof row.price !== 'number' || !Number.isFinite(row.price) || row.price <= 0 || row.vram <= 0) continue;
    if (!row.checked_at || now - Date.parse(row.checked_at) > freshness * 1000 || !Number.isFinite(Date.parse(row.checked_at))) continue;
    if (scope === 'available' && inventoryState(row, {now, freshness}) !== 'available') continue;
    if (row.price_kind === 'membership' || row.billing_type === 'spot' || row.billing_type === 'monthly') continue;
    const gpu = row.gpu.replace(/\s+/g, ' ').trim();
    const key = `${gpu}|${row.vram}`;
    if (!groups.has(key)) groups.set(key, {key, gpu, vram:row.vram, byProvider:new Map(), quoteCount:0});
    const group = groups.get(key);
    group.quoteCount++;
    const previous = group.byProvider.get(row.provider);
    if (!previous || row.price < previous.price) group.byProvider.set(row.provider, row);
  }
  return [...groups.values()].map(group => {
    const samples = [...group.byProvider.values()].sort((a,b)=>a.price-b.price);
    const prices = samples.map(row=>row.price);
    return {key:group.key,gpu:group.gpu,vram:group.vram,mean:prices.reduce((a,b)=>a+b,0)/prices.length,min:Math.min(...prices),max:Math.max(...prices),providerCount:samples.length,quoteCount:group.quoteCount,samples,hasStartingPrice:samples.some(row=>row.price_label==='起')};
  }).sort((a,b)=>b.vram-a.vram || a.gpu.localeCompare(b.gpu,'en',{numeric:true}));
}

// Standard HTTP Date + Age anchors freshness to server time, not a visitor's wall clock.
export function responseClockOffset(headers, clientNow = Date.now()) {
  const date = Date.parse(headers.get('date'));
  const age = Number(headers.get('age') || 0);
  if (!Number.isFinite(date) || !Number.isFinite(age) || age < 0) return 0;
  return date + age * 1000 - clientNow;
}

export function refreshDelay(providers, requestFailed=false) {
  if(requestFailed)return 10000;
  const live=providers.filter(p=>p.inventory_mode==='live'||p.auth_configured===true);
  const failed=p=>!p.ok||p.inventory_ok===false||['auth_error','inventory_error'].includes(p.inventory_mode);
  if(live.length&&live.every(failed))return 10000;
  if(live.some(failed))return 20000;
  if(live.some(p=>p.browser_capture))return 30000;
  return 60000;
}
