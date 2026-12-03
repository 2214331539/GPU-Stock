// Isolated world: reads rendered commodity fields only. No cookies, localStorage,
// request interception, authentication headers, browser profiles or credentials.
(() => {
  const provider = globalThis.GpuStockPlatform?.providerFor(location.href);
  if (!provider) {
    return {error:'请在已登录的官方 GPU 资源列表页开启同步。'};
  }
  const hash = text => {
    let n=2166136261;
    for(const c of text){n^=c.charCodeAt(0);n=Math.imul(n,16777619);}
    return (n>>>0).toString(16);
  };
  const clean = text => (text||'').replace(/\s+/g,' ').trim();
  const number = text => {const m=(text||'').replace(/,/g,'').match(/\d+(?:\.\d+)?/);return m?Number(m[0]):null;};
  const rows=[];
  if(provider==='autodl'){
    for(const card of document.querySelectorAll('.list-item')){
      if(!card.getClientRects().length)continue;
      const text=clean(card.innerText);
      const title=clean(card.querySelector('.gpu-name')?.textContent)||text;
      const gpu=title.match(/^(.+?)\s*\/\s*(\d+(?:\.\d+)?)\s*GB/i);
      const count=(clean(card.querySelector('.gpu-num')?.textContent)||text).match(/空闲\s*\/\s*总量\s*[:：]?\s*(\d+)\s*\/\s*(\d+)/);
      if(!gpu||!count)continue;
      const stock=Number(count[1]);
      if(stock>Number(count[2]))continue;
      const unit=clean(card.querySelector('.price .unit')?.textContent);
      const original=card.querySelector('.price .origin-price');
      const price=unit.includes('/时')?number((original||card.querySelector('.price .money .num'))?.textContent):null;
      const region=clean(card.querySelector('.machine-alias > div')?.textContent)||'以平台为准';
      const id=clean(card.querySelector('.machine-id')?.textContent);
      rows.push({source_id:id.replace(/[^\w.-]/g,'').slice(0,90)||'machine-'+hash(title+'|'+region+'|'+rows.length),gpu:gpu[1].replace(/^NVIDIA\s*/i,'').trim(),vram:Math.round(Number(gpu[2])),stock,price:price>0?price:null,region:region.slice(0,100)});
    }
  }else{
    const levels={'资源充足':'sufficient','资源紧张':'tight','即将售罄':'soonSoldOut','已售罄':'soldOut'};
    const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
    const seen=new Set();
    let node;
    while((node=walker.nextNode())){
      const label=clean(node.textContent);
      if(!levels[label]||!node.parentElement?.getClientRects().length)continue;
      let card=node.parentElement;
      for(let depth=0;card&&depth<10;depth++,card=card.parentElement){
        let text=clean(card.innerText);
        if(text.length>2000)break;
        const found=text.match(/(?:NVIDIA\s*)?((?:RTX\s*(?:PRO\s*)?\d{4}(?:\s*(?:Ti|SUPER|D))?|[AHVLPT]\d{2,4}[A-Z0-9-]*|910B\d?|昇腾\s*910\w*))[^;；]{0,25}?(?:显存\s*)?(\d{1,3})\s*G(?:B)?/i);
        if(!found)continue;
        const labels=text.match(/资源充足|资源紧张|即将售罄|已售罄/g)||[];
        if(labels.length!==1)break;
        // The title/status strip may omit region and configuration. Expand to
        // its commodity card, stopping before a container with several goods.
        while(card.parentElement&&card.parentElement!==document.body){
          const parentText=clean(card.parentElement.innerText);
          if(parentText.length>2000||(parentText.match(/资源充足|资源紧张|即将售罄|已售罄/g)||[]).length!==1)break;
          card=card.parentElement;text=parentText;
        }
        const link=card.querySelector('a[href*="goodsId="],a[href*="/detail/goods"]');
        let id;
        if(link){const u=new URL(link.href,location.origin);id=u.searchParams.get('goodsId')||u.searchParams.get('id');}
        const gpu=found[1].replace(/RTX\s*(\d)/i,'RTX $1');
        const vram=Number(found[2]);
        const region=(text.match(/(?:华[东西南北中]|西[南北]|东[南北]|北京|天津|昆山|成都|郑州|济南|哈尔滨|深圳|上海)[^\s/]{0,12}[区】]/)||[])[0]||'以平台为准';
        const identity=text.replace(/资源充足|资源紧张|即将售罄|已售罄/g,'')
          .replace(/\d+\s*人用过/g,'').replace(/[￥¥]\s*[\d.]+/g,'')
          .replace(/[\d.]+\s*\/\s*(?:卡[·*]?时|小时|时|月|年|天)/g,'');
        id=id||card.getAttribute('data-goods-id')||'resource-'+hash(gpu+'|'+vram+'|'+region+'|'+identity);
        if(!seen.has(id))rows.push({source_id:String(id).replace(/[^\w.-]/g,'').slice(0,100),gpu,vram,stock_level:levels[label],price:null,region});
        seen.add(id);
        break;
      }
    }
  }
  return {provider,rows:rows.slice(0,1000),page_age_seconds:Math.max(0,performance.now()/1000)};
})();
