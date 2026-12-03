// Official platform identity and capture eligibility are separate concepts.
// Diagnostics never include URL query strings or fragments.
(() => {
  const platforms=[
    {id:'autodl',name:'AutoDL',mode:'browser',hosts:['autodl.com','www.autodl.com','api.autodl.com'],resourceUrl:'https://www.autodl.com/market/list',path:/^\/market(?:\/|$)/},
    {id:'scnet',name:'中科曙光 / SCNet',mode:'browser',hosts:['scnet.cn','www.scnet.cn'],resourceUrl:'https://www.scnet.cn/ui/mall/search/resource',path:/^\/ui\/(?!login(?:\/|$)|auth(?:\/|$))/i},
    {id:'gongji',name:'共绩算力',mode:'server',hosts:['suanli.cn','www.suanli.cn','console.suanli.cn'],resourceUrl:'https://console.suanli.cn/serverless/create'},
    {id:'featurize',name:'Featurize',mode:'server',hosts:['featurize.cn','www.featurize.cn'],resourceUrl:'https://featurize.cn/vm/available'},
    {id:'gpufree',name:'算力自由',mode:'server',hosts:['gpufree.cn','www.gpufree.cn'],resourceUrl:'https://www.gpufree.cn/market'},
    {id:'matpool',name:'矩池云',mode:'server',hosts:['matpool.com','www.matpool.com'],resourceUrl:'https://www.matpool.com/host-market/gpu'},
    {id:'siliconflow',name:'硅基流动',mode:'service',hosts:['siliconflow.cn','www.siliconflow.cn','cloud.siliconflow.cn'],resourceUrl:'https://siliconflow.cn/reserved'}
  ];
  const platformFor=value=>{
    try{
      const u=new URL(value);
      if(u.protocol!=='https:'||u.username||u.password)return null;
      const platform=platforms.find(p=>p.hosts.includes(u.hostname));
      if(!platform)return null;
      return {id:platform.id,name:platform.name,mode:platform.mode,resourceUrl:platform.resourceUrl,
        canCapture:platform.mode==='browser'&&platform.path.test(u.pathname)};
    }catch{return null;}
  };
  globalThis.GpuStockPlatform={
    platformFor,
    // Only the two DOM adapters may execute capture code or refresh source tabs.
    providerFor(value){const p=platformFor(value);return p?.canCapture?p.id:null;},
    safePath(value){try{const u=new URL(value);return u.hostname+u.pathname;}catch{return '未获得当前标签页地址';}}
  };
})();
