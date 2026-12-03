# 共绩库存价格单位核对

核对日期：2026-12-03。来源为共绩官方控制台公开前端代码和官方设备查询 API；未使用其他产品价格来推测库存价格。

- 官方控制台换算函数：`https://console.suanli.cn/_next/static/chunks/88497-942823fb16e08842.js`，模块 `41400`，导出 `KQ`：每秒积分除以 `1000000` 再乘 `3600`，显示为元/小时。
- 规格价格展示：`https://console.suanli.cn/_next/static/chunks/27117-9ee56cf55a338684.js`，选择资源单元对应的 `price` / `discount_price` 后调用上述小时价函数；字段覆盖逻辑也明确使用名称 `per_second_points`。
- 官方 API：`GET https://openapi.suanli.cn/api/deployment/resource/search?task_type=Deployment&device_type=GpuDevice`，文档 `https://s.apifox.cn/6aa360d3-d8f2-471e-b841-3a35c33a7b7c`。

因此，单卡原价 = `region.price × 3600 ÷ 1000000 ÷ gpu_count`。例：8 卡 RTX 4090 的 `price=4400`，规格总价为 15.84 元/小时，单卡为 1.98 元/卡时，与官网公开卡时价一致。

均价使用原价 `price`，不将账号专属 `discount_price` 当成公共报价。缺失、零值或无效价格保持未知。库存仍为资源单元数；不同卡数规格不相加推断物理机器总数。
