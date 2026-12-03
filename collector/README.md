# 本地采集登录准备

AutoDL 的独立自动化浏览器在本机遇到安全验证失败。当前推荐 [普通浏览器页面采集扩展](extension/README.md)，由用户在平常的已登录浏览器中开启同步。下面保留旧登录工具的使用说明，不代表它已通过 AutoDL 登录验证。

此工具仅负责打开独立浏览器、让用户手动登录并保存本机状态。**尚未实现库存自动上传或与 Vercel 看板同步**；保存状态也不代表库存读取已经验证成功。

Windows、Python 3.11+：

```powershell
$collectorDir = Join-Path $env:LOCALAPPDATA 'GPU-Stock-Collector'
New-Item -ItemType Directory -Force -Path $collectorDir | Out-Null
python -m venv (Join-Path $collectorDir '.venv')
$collectorPython = Join-Path $collectorDir '.venv\Scripts\python.exe'
& $collectorPython -m pip install -r collector\requirements.txt
& $collectorPython collector\login.py --provider autodl
```

Windows 默认使用本机已安装的 Edge 和独立 profile，无需另外下载 Chromium。没有 Edge 时，可以执行 `& $collectorPython -m playwright install chromium`，然后启动时添加 `--browser-channel chromium`。

启动后，在专用浏览器中手动完成登录。看到资源页面后，回到「GPU Stock · 采集登录」窗口点击该平台的「保存状态」。无需向助手发送密码、验证码、状态文件内容或操作录制代码。

工具也提供 SCNet 和共绩云主机的独立登录入口。共绩已有弹性部署 API 接入时，不需要重复登录；只有补充普通云主机库存时才用此入口。

状态和浏览器 profile 默认保存在 `%LOCALAPPDATA%\GPU-Stock-Collector`，与源码目录分开。状态文件可代表账号登录权限，不能提交到 Git 或复制到 `public/`。响应诊断只记录固定来源的 HTTP 状态、响应字段名、条目数和时间，不保存请求头、原始响应或登录凭据。登录过期需由用户重新登录。

后续库存采集器需要在真实登录后验证各平台的库存字段、分页及价格单位，再接入服务端持久化。未经验证的商品不会进入有货列表或有货报价均价。
