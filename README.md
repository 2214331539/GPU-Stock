# GPU Stock

在线页面：<https://gpu-stock-ten.vercel.app>。源码仓库：<https://github.com/2214331539/GPU-Stock>。

单页设计：左侧切换空余资源、型号均价、库存接入或厂商，右侧搜索与筛选商品，直接进入官方租用页。没有汇总数字卡片、大标题、测算页或预置库存快照。

## 型号均价与库存接入

左侧「型号均价」按 **GPU 型号 + 单卡显存** 分组。每家厂商取当前筛选范围内的最低公开按量价，然后对厂商等权平均，避免同一厂商的多个机房或驱动配置重复加权。

- 「公开报价均价」包含当前有效的公开报价，可包括库存未知和售罄的商品；「有货报价均价」仅使用当前已核实可租的报价。
- 包含明确标记的起步价，不混入会员优惠、包月整机、竞价或缺失价格。未知价格不会当作零。
- 显示均价、最低–最高、样本厂商数；展开可查看实际厂商样本，支持导出 CSV。
- 样本数是厂商数，不是机器数。当前接入样本均价不等于全市场均价，不含存储、流量等附加费用。

左侧「库存接入」逐家显示可租数量、有货状态、需授权或未公开余量的实际接入情况。库存有效期按 HTTP 服务器时间及缓存 Age 判断，避免浏览器时钟偏差造成误判。

## 可选的官方鉴权库存

不需要向聊天提供账号密码。请直接在 [Vercel 环境变量](https://vercel.com/pand7706-6326/gpu-stock/settings/environment-variables)中，将下列值配置为 **Production Secret**，然后重新部署：

| 配置 | 作用 | 边界 |
|---|---|---|
| `GONGJI_API_TOKEN` | 共绩 Token 模式 API 密钥 | 只调用官方设备资源查询，库存按资源单元及每单元 GPU 数展示；API 价格单位未核实，不猜测换算，也不混入公开价均价 |
| `AUTODL_API_TOKEN` | AutoDL 开发者 Token | 仅查询官方弹性部署库存，通常需企业认证；不能代表普通云服务器库存 |
| `AUTODL_STOCK_REGIONS` | AutoDL 地区标识，普通 Config 即可 | 默认 `westDC2`；多个地区用逗号分隔，例如 `westDC2,beijingDC1`，以官方文档地区为准 |

共绩 Token 获取说明：[官方文档](https://docs.suanli.cn/api-key/overview)。AutoDL Token 与地区说明：[官方弹性部署 API](https://www.autodl.com/docs/esd_api_doc/)。接口接入代码已按文档和模拟响应测试，真实授权结果仍需配置 Token 后验证。Token 无效或接口查询失败时，会明确显示状态，不会将未知库存记成零，也不会暴露 Token。凭据只在服务端读取，不写入浏览器、导出文件或 Git。

鉴权接口没有确认同规格成交价时，只展示库存与「价格待核实」，不会套用另一产品类型的官网价格。它们可进入空余资源列表，但不会进入均价统计。

## 实时性

- 浏览器每 60 秒自动重新查询，回到页面或恢复网络时也会更新。
- Vercel 服务端并行查询官方来源，共用 CDN 缓存 45 秒，可额外返回不超过 15 秒的旧响应并后台更新。正常延迟通常为 1–2 分钟，厂商自身延迟不在本站控制范围内。
- 每个商品保留自己的查询时间；超过 3 分钟的库存退出空余列表。
- 单个来源失败时不重新标记时间，旧商品仅在厂商分类中以“更新延迟，待核实”显示。整次请求失败时，旧库存全部退出空余列表。
- 不需要电脑开机，不依赖本地脚本或定时 GitHub 提交。无人访问时不主动采集；首次访问会查询来源，后续按上述周期刷新。

## 来源与接入边界

| 厂商 | 来源 | 库存状态 |
|---|---|---|
| 共绩算力 | [官方价格表](https://www.suanli.cn/price/) | 公开报价每次重新读取；配置 Token 后可查询官方弹性部署资源库存 |
| 中科曙光 / SCNet | [超算互联网公开商品接口](https://www.scnet.cn/acx/market/goods/listed/withoutLogin?goodsResourceType=gpu) | 提供商品和价格，当前未公开可核实库存；上架、可选机房不作为有货依据 |
| 硅基流动 | [预留推理实例](https://siliconflow.cn/reserved) | 公开产品为模型推理服务，未公开训练 GPU 余量；不把模型 API 价当作 GPU 租赁价 |
| AutoDL | [官方公开价目表](https://www.autodl.com/) | 普通云服务器库存需登录；可单独接入官方弹性部署 API，不混用二者库存和价格 |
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

`/api/stock` 只接受读取。公开数据使用固定官方域名的 GET；可选 AutoDL 鉴权只向其文档指定的库存查询端点发送 POST，不创建资源。不提供任意 URL 代理，网页不接收密钥，不创建或租用实例。

## 验证

```sh
python -m unittest discover -s tests -v
node --check public/app.js
node --test tests/market.test.mjs
```

语义测试覆盖可售但无数量、可租单元与物理卡的区别、驱动库存去重、普通价与会员价、整机包月口径、来源失败时间戳、鉴权错误脱敏及弹性库存边界。均价测试覆盖型号/显存分组、按厂商去重、未知价格排除、统计范围与浏览器时钟偏差。页面验证覆盖厂商分类、组合筛选、均价与导出、库存接入、自动刷新、过期库存和手机布局。
