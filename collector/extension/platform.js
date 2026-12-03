// Exact official hosts only. Query strings and fragments never enter diagnostics.
globalThis.GpuStockPlatform={
  providerFor(value){
    try{
      const u=new URL(value);
      if(u.protocol!=='https:')return null;
      if(['autodl.com','www.autodl.com','api.autodl.com'].includes(u.hostname)&&/^\/market(?:\/|$)/.test(u.pathname))return 'autodl';
      if(['scnet.cn','www.scnet.cn'].includes(u.hostname)&&/^\/ui\/(?!login(?:\/|$)|auth(?:\/|$))/i.test(u.pathname))return 'scnet';
    }catch{}
    return null;
  },
  safePath(value){
    try{const u=new URL(value);return u.hostname+u.pathname;}catch{return '未获得当前标签页地址';}
  }
};
