# GPU Stock

在线页面：<https://gpu-stock-ten.vercel.app>。源码仓库：<https://github.com/2214331539/GPU-Stock>。

单页设计：左侧按空余资源或厂商切换，右侧搜索与筛选商品，直接进入官方租用页。没有统计看板、大标题、测算页或预置库存快照。

## 实时性

- 浏览器每 60 秒自动重新查询，回到页面或恢复网络时也会更新。
- Vercel 服务端并行查询官方来源，共用 CDN 缓存 45 秒，可额外返回不超过 15 秒的旧响应并后台更新。正常延迟通常为 1–2 分钟，厂商自身延迟不在本站控制范围内。
- 每个商品保留自己的查询时间；超过 3 分钟的库存退出空余列表。
- 单个来源失败时不重新标记时间，旧商品仅在厂商分类中以“更新延迟，待核实”显示。整次请求失败时，旧库存全部退出空余列表。
- 不需要电脑开机，不依赖本地脚本或定时 GitHub 提交。无人访问时不主动采集；首次访问会查询来源，后续按上述周期刷新。

## 来源与接入边界

| 厂商 | 来源 | 库存状态 |
|---|---|---|
| 共绩算力 | [官方价格表](https://www.suanli.cn/price/) | 公开报价每次重新读取；[库存 API 需要密钥](https://docs.suanli.cn/api-key/overview)，当前未接入 |
| 中科曙光 / SCNet | [超算互联网公开商品接口](https://www.scnet.cn/acx/market/goods/listed/withoutLogin?goodsResourceType=gpu) | 提供商品和价格，当前未公开可核实库存；上架、可选机房不作为有货依据 |
| 硅基流动 | [预留推理实例](https://siliconflow.cn/reserved) | 公开产品为模型推理服务，未公开训练 GPU 余量；不把模型 API 价当作 GPU 租赁价 |
| AutoDL | [官方公开价目表](https://www.autodl.com/) | 库存需登录官方算力市场；主表采用普通用户价，会员价放在说明中 |
| 算力自由 | [官方资源接口](https://www.gpufree.cn/api/v1/public/instance/resources) | 可售 / 售罄，不公开数量 |
| Featurize | [官方实例页](https://featurize.cn/vm/available) | `availableUnitCount` 可租单元数，不使用物理空闲 GPU 数 |
| 矩池云 | [官方主机市场](https://www.matpool.com/host-market/gpu) | 单规格最大可租卡数，避免不同驱动配置重复累计 |

仅实时核实为可租的商品进入“空余 GPU 服务”。未接入库存的厂商保留分类、公开商品或服务入口，明确显示“库存待核实”。代码没有绕过登录或鉴权，也不使用第三方宣传库存。

所有价格均为人民币/卡时，不包含存储、流量等附加费用。起步价和会员价分别标注；不把月租整机折算为单卡按量价。多卡是否同机、NVLink / RDMA、实际可用显存及最终卡数需在厂商下单页核实。

## 本地开发

需要 Python 3.11+：

```sh
python -m pip install -r requirements.txt
python dev.py --port 8770
```

打开 <http://127.0.0.1:8770>。

## 部署 Vercel

导入本仓库，Framework Preset 选择 Other，输出目录 `public`，无需前端构建。`api/stock.py` 是 Vercel Python Function，自动安装根目录的 `requirements.txt`；区域为新加坡 `sin1`，最长执行 60 秒。

也可用 Vercel CLI 在项目根目录执行：

```sh
vercel --prod
```

`/api/stock` 只接受读取，服务器只向固定的官方域名发送 GET 请求，不提供任意 URL 代理，不接收密钥，不创建或租用实例。

## 验证

```sh
python -m unittest discover -s tests -v
node --check public/app.js
```

语义测试覆盖可售但无数量、可租单元与物理卡的区别、驱动库存去重、普通价与会员价、整机包月口径及来源失败时间戳。页面验证覆盖厂商分类、组合筛选、官方链接、自动刷新、过期库存和手机布局。
