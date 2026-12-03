export function mergeProviderUpdate(state, result) {
  const providers = new Map(state.providers.map(p=>[p.id,p]));
  const revisions = {...state.revisions};
  let products = [...state.products];
  for(const incoming of result.providers){
    if(incoming.pending)continue;
    const previous=providers.get(incoming.id);
    if(result.snapshot&&previous?.attempted_at&&Date.parse(previous.attempted_at)>Date.parse(incoming.attempted_at||0))continue;
    const current=products.filter(row=>row.provider===incoming.id);
    let next;
    if(result.delta?.provider===incoming.id){
      const delta=result.delta;
      if(revisions[incoming.id]!==delta.base_revision)throw Error('delta_base_mismatch');
      const rows=new Map(current.map(row=>[row.id,row]));
      for(const id of delta.remove)rows.delete(id);
      for(const row of delta.upsert)rows.set(row.id,row);
      for(const clock of delta.clocks)for(const id of clock.ids){
        if(rows.has(id))rows.set(id,{...rows.get(id),checked_at:clock.checked_at,inventory_checked_at:clock.inventory_checked_at});
      }
      next=[...rows.values()];
    }else{
      const received=result.products.filter(row=>row.provider===incoming.id);
      const failed=incoming.ok===false||incoming.inventory_ok===false;
      const rows=new Map(failed?current.map(row=>[row.id,{...row,source_ok:false}]):[]);
      for(const row of received)rows.set(row.id,{...row,source_ok:row.source_ok!==false});
      next=[...rows.values()];
    }
    products=[...products.filter(row=>row.provider!==incoming.id),...next];
    providers.set(incoming.id,{...incoming,pending:false});
    if(result.provider_revisions?.[incoming.id])revisions[incoming.id]=result.provider_revisions[incoming.id];
  }
  return {providers:[...providers.values()],products,revisions};
}

const keyOf=node=>node.nodeType===1?(node.getAttribute('data-id')||node.getAttribute('data-group')||node.getAttribute('data-provider')||node.id||null):null;
function morph(node, next){
  if(node.nodeType!==next.nodeType||node.nodeName!==next.nodeName){node.replaceWith(next);return next;}
  if(node.nodeType!==1){if(node.nodeValue!==next.nodeValue)node.nodeValue=next.nodeValue;return node;}
  for(const attribute of [...node.attributes])if(!next.hasAttribute(attribute.name))node.removeAttribute(attribute.name);
  for(const attribute of next.attributes)if(node.getAttribute(attribute.name)!==attribute.value)node.setAttribute(attribute.name,attribute.value);
  syncChildren(node,[...next.childNodes]);
  return node;
}
function syncChildren(parent, desired){
  const existing=[...parent.childNodes], keyed=new Map(existing.filter(keyOf).map(node=>[keyOf(node),node]));
  const used=new Set();
  let cursor=parent.firstChild;
  for(const next of desired){
    const key=keyOf(next);
    let node=key?keyed.get(key):cursor;
    if(used.has(node)||(!key&&node&&(keyOf(node)||node.nodeType!==next.nodeType||node.nodeName!==next.nodeName)))node=null;
    if(!node){node=next;parent.insertBefore(node,cursor);}
    else{if(node!==cursor)parent.insertBefore(node,cursor);node=morph(node,next);}
    used.add(node);cursor=node.nextSibling;
  }
  for(const node of [...parent.childNodes])if(!used.has(node))node.remove();
}
export function patchChildren(parent, markup){
  if(parent._gpuMarkup===markup)return;
  const active=parent.ownerDocument.activeElement;
  const template=parent.ownerDocument.createElement('template');template.innerHTML=markup;
  syncChildren(parent,[...template.content.childNodes]);parent._gpuMarkup=markup;
  if(active?.isConnected&&parent.contains(active)&&parent.ownerDocument.activeElement!==active)active.focus({preventScroll:true});
}
