# FC 3.0 游戏运行时 · 调研报告

> 调研时间：2026-12-05（Asia/Shanghai）
> 地域：`cn-beijing`
> 依据：阿里云官方文档 + OpenAPI/CLI + Python SDK + 真实函数/触发器/OSS/临时 PostgreSQL 实测。
> 所有研究资源统一使用 `research-` 前缀，已在第 5 节列出并删除；文中不包含任何 AccessKey/密码。

## 0. 执行摘要

1. **运行时可用，但不能直接选 `custom.debian12` 就得到 Node**：`custom.debian12` 内置 Python，不内置 Node.js；需要挂官方 `Nodejs24` 公共层（`acs:fc:cn-beijing:official:layers/Nodejs24/versions/2`，Node.js 24.22.1），启动命令用 `/opt/nodejs24/bin/node`。实测 `/api/health` 返回 200。
2. **“实例上限 1”应使用 `PutConcurrencyConfig.reservedConcurrency=1`，它的实测语义是实例数上限，不是请求并发数**：`instanceConcurrency=100` 时，1 个实例可承载 100 个并发连接；`reservedConcurrency=1` + `instanceConcurrency=2` 时，3 个并发请求是 2×200 + 1×429（同一个实例）。不要把 `reservedConcurrency` 当成“请求并发 1”。
3. **Nginx 方案整体可行，但方案里的两处配置会直接踩坑**：
   - `server_name` 正则中的 `{32}` 必须放在双引号内；方案原写法会导致 Nginx 配置语法错误，写成 `\{32\}` 虽能通过语法检查但捕获不到 sid。
   - `auth_request` 只把 401/403 变为主请求状态；`/api/internal/play/resolve` 对“游戏不存在”返回 404 会变成 500。应返回 **403**，Nginx `error_page 401 403 = @not_found`。
4. **WebSocket 实测稳定**：经本地 `nginx:1.27` 反代，`transports=["websocket"]` 连接并保持 **330 秒、329 次 ping/pong**；别名从 v1 切到 v2 时，已有连接未中断。WebSocket 最长存活受函数 `timeout` 限制（实测 60s 超时的函数在 59.9s 被服务端关闭）。
5. **冷启动比方案预期略高**：0.5 vCPU / 1 GB、含生产依赖的完整游戏包，经 Nginx 反代 5 次冷启动中位数 **1.33s**，热请求中位数 **0.20s**。方案里“通常 1s 内”应改为“约 1–1.6s”。
6. **版本切换不是瞬时**：`UpdateAlias` 后新请求约 **2–4s** 才全部落到新版本；切换期间旧版本仍可能接新请求。健康检查必须在切 `live` 之前用临时别名 `pre` + 临时触发器完成；不要用 LATEST 触发器做生产入口（实测会被预留并发/调度影响）。
7. **Caddy On-Demand TLS 可用，但不适合“每游戏一证书”的规模化**：Let's Encrypt 对同一注册域每 7 天最多 50 张新证书；游戏子域名逐个签发会很快触顶，建议改用 DNS-01 泛域名证书。
8. **Python SDK 可用**：`alibabacloud_fc20230330==4.8.5` 在 Python 3.12 下工作，只有同步接口；FastAPI 里需 `asyncio.to_thread` 包装。

### 验收对照

- Q1、Q2、Q4.2、Q5.3、Q5.4、Q6.1、Q7.1、Q11.2 均有官方文档或实测结论（见第 2 节）。
- Socket.IO 经本地 Nginx 反代稳定 **330.4 秒 / 329 次 ping-pong**，满足 ≥5 分钟。
- 所有 `research-` 云资源（FC、触发器、别名、版本、OSS、RAM、临时 PG）已删除，仓库中无明文密钥（见第 5 节）。

---

## 1. 结论总表

| 编号 | 问题 | 结论 | 置信度 | 对方案影响 |
|---|---|---|---|---|
| Q1.1 | 自定义运行时与 Node 版本 | `custom.debian12/11/10/custom`；Node 内置仅在 debian10（20.10.0 / 18.19.0）和 debian9（10.16.2）；debian11/12 需公共层 | 文档 | 3.1 运行时说明需改 |
| Q1.2 | Node ≥20 的内置/层 | 无内置 Node 22/24；官方层 `Nodejs24 v2` = 24.22.1、`Nodejs22 v4` = 22.23.4，支持 debian12；路径 `/opt/nodejs24/bin` | 文档+实测 | 3.1 增加 layers/PATH |
| Q1.3 | customRuntimeConfig、/code、/tmp | `command`/`args`/`port` 均可用；2021-12-01 后创建的函数所有目录可写；`/code` 实测可写；`/tmp` 可写；磁盘 512MB/10GB 两档 | 文档+实测 | 3.1 删除“/code 只读”假设 |
| Q1.4 | 实测 Node 版本 + 健康检查 | Node v24.22.1；`GET /api/health` 200；完整模板 + 生产依赖运行成功 | 实测 | 方案可落地 |
| Q2.1 | OSS 代码包要求 | `ossBucketName`+`ossObjectName` 支持带前缀路径；**必须同地域**（跨地域实测 403）；`role` 可选（SLR 可读同地域 OSS），显式最小权限角色更稳 | 实测+文档 | 2.2/3.1 明确同地域；5.4 保留角色 |
| Q2.2 | 代码包大小 | 北京 OSS/控制台上传 ZIP 上限 500MB；SDK base64 直传 100MB；解压后上限文档未给出（临时磁盘 10GB） | 文档 | 方案 2.6MB 无压力 |
| Q2.3 | 更新生效时间/状态字段 | 新函数更新代码约 2–4s 生效；`state`/`lastUpdateStatus` 在 ZIP 更新场景返回 null，不能依赖；应轮询 `/api/health` | 实测 | 4 节健康检查改为轮询 |
| Q3.1 | ESM 是否读 NODE_PATH | 不读；ESM `import "express"` 在 `NODE_PATH` 下仍 `ERR_MODULE_NOT_FOUND`；CJS `require` 可以 | 实测 | 维持“依赖打进 zip” |
| Q3.2 | 官方 ESM+层推荐 | 未找到官方“层自动纳入 ESM 解析路径”的说明；层挂 `/opt`，Node 只向上找 `node_modules` | 文档+实测 | 不采用依赖层 |
| Q4.1 | 单实例并发范围 | 1–200；自定义运行时/自定义镜像支持，标准运行时不支持 | 文档 | 3.1 `instanceConcurrency=100` 可用 |
| Q4.2 | 如何限制最大实例数 | `reservedConcurrency` 实测是**实例数上限**；`reservedConcurrency=1` + `instanceConcurrency=100` = 1 实例/100 并发；不要设成 1 再配 `instanceConcurrency=1` | 实测 | 3.1/5.4 参数语义重写 |
| Q4.3 | 触达上限的行为 | 同步请求 429 `ResourceExhausted`（“Function concurrent request count exceeded”）；不排队 | 实测 | 3.5 客户端重连/退避 |
| Q4.4 | 空闲冻结/回收 | 官方：请求结束后实例冻结，后台线程不保证执行；`idleTimeout` 最小 300s；带全局 `setInterval` 的实例实测 15 分钟仍存活（后台任务阻止冻结） | 文档+实测 | 3.1 警告保留；不要依赖定时器 |
| Q5.1 | 触发器 URL 格式/稳定性 | `https://<function>-<random>.cn-beijing.fcapp.run`；同一触发器在更新函数/版本/别名后 URL 不变；重建触发器会变；`GetTrigger`/`ListTriggers` 可拿到 | 实测 | 3.4.2 解析结果可缓存 |
| Q5.2 | HTML 强制下载头 | 默认域名强制 `Content-Disposition: attachment`；实测只多这一个头，无 CSP/X-Content-Type-Options；Nginx 剥离后 HTML 正常渲染 | 文档+实测 | 3.4.2 保留 strip |
| Q5.3 | WebSocket 支持/时长/计费 | 官方支持；连接最长 = 函数 `timeout`（上限 86400s），超时强制关闭（实测 60s 函数在 59.9s 断）；空闲 NAT 可能断，需 ping/pong；按连接时长计费 | 文档+实测 | 3.5 `timeout=3600` 合理 |
| Q5.4 | Nginx 反代实测 | HTML/JS 200；Socket.IO websocket 330s/329 pong；`auth_request_set`+`proxy_pass https://$fc_host`+SNI 可用；需修 `{32}`、403、API upstream | 实测 | 3.4.2 必须改 |
| Q5.5 | 匿名触发器/来源限制 | 直连 `fcapp.run` 可访问；`disableURLInternet=true` 后公网 403，Nginx 也无法访问；无 IP 白名单；需应用层 token 或签名/JWT | 实测+文档 | 3.6 保留 `X-Play-Token` |
| Q6.1 | 版本/别名/切换 | `PublishFunctionVersion`→`CreateAlias`/`UpdateAlias`；HTTP 触发器 `qualifier=live`；切别名 2–4s 生效；已有 WebSocket 不中断 | 实测 | 4 节发布增加等待/轮询 |
| Q6.2 | 版本上限/删除限制 | 官方配额文档未列版本数上限（未确认）；删除被别名引用的版本 409 `VersionAlreadyInUse`；未被引用可删 | 文档+实测 | 5.1 清理顺序：先别名后版本 |
| Q6.3 | 切别名前健康检查 | 临时别名 `pre` + 临时触发器可在切 `live` 前检查；实测 live 有 WS 时 pre 仍能启动实例；若遇 429 临时把 `reservedConcurrency` 调到 2 | 实测 | 4 节采用 pre 方案 |
| Q7.1 | 配额 | 单函数触发器 50；单版本/别名最多 1 个 HTTP 触发器；地域实例 300（可提额）；北京 vCPU 600/内存 1200GB；函数级上限为地域 90%；函数数量官方未列（未确认） | 文档+实测 | 3.1/7 节按 300 实例规划 |
| Q7.2 | API 限流 | 官方 OpenAPI 门户“流控信息暂未透出”；50 并发 `GetFunction` 实测全部成功；建议客户端并发 ≤10–20 并退避 | 文档+实测 | 发布串行/小并发 |
| Q8.1 | 默认公网访问 | 默认允许；`internetAccess=true`；函数内可连公网 PG | 文档+实测 | 3.1 保持 |
| Q8.2 | 出网计费/固定 IP | CDT 计费；中国内地 20GB/月免费（总 220GB）；默认出口 IP 动态、不可枚举；固定 IP 需 VPC+NAT+EIP | 文档 | 8 节数字修正 |
| Q8.3 | 函数内连公网 PG | `select 1` 成功；冷启动连接 71ms、总 178ms；热连接 25–37ms、总 31–45ms | 实测 | 跨云连库可接受 |
| Q9.1 | 冷启动/热请求 | 经 Nginx 5 次冷启动 1.19–1.56s，中位 **1.33s**；热请求中位 **0.20s** | 实测 | 7 节风险描述修正 |
| Q9.2 | 规格组合 | 0.5 vCPU/1024MB 合法（1:1–1:4）；磁盘 512MB 或 10240MB，512MB 默认免费 | 文档+实测 | 3.1 规格不变 |
| Q10.1 | CU 单价/免费额度 | 0.00011 元/CU（阶梯 1）；0.5vCPU+1GB ≈0.65 CU/s ≈**0.257 元/小时**（活动价已过期）；新用户 150k CU/月×3；CDT 20GB/月内地 | 文档+计算 | 8 节改为 ~0.26 元/小时 |
| Q10.2 | 多并发/WS 计费 | 按实例实际占用时长；多并发从第一个请求到最后一个请求；WS 空闲保持连接仍计费；单小时最低 0.01 元 | 文档 | 8 节确认 |
| Q11.1 | Python SDK | `alibabacloud_fc20230330==4.8.5`；Python 3.12 可用；无 async 接口，需线程包装 | 实测 | 5.1 FcClient 用 `asyncio.to_thread` |
| Q11.2 | SDK 调用示例 | Get/Create/Update/Publish/Alias/Trigger/GetTrigger/PutConcurrency/Delete 全生命周期跑通；`triggerConfig` 是 JSON 字符串；`CreateAlias` 用 `versionId` | 实测 | 5.1 按示例实现 |
| Q11.3 | 错误码/重试 | `FunctionNotFound` 404、`FunctionAlreadyExists` 409、`ConcurrentUpdateError` 409、`FunctionNotEmpty` 409（先删触发器）、`VersionAlreadyInUse` 409（先删别名） | 实测 | 5.1 增加重试/清理 |
| Q12.1 | Caddy On-Demand TLS | `on_demand_tls { ask <url> }`；请求带 `?domain=`；返回 2xx 才签发，其他状态取消；ask 要快 | 文档 | 3.4.1 可用 |
| Q12.2 | LE 速率限制/证书取舍 | 同一注册域每 7 天 50 张新证书；每账号每 3 小时 300 新订单；同一组标识每 7 天 5 张；建议 DNS-01 泛域名证书，或限制每周新游戏数 | 文档 | 3.4.1 改用泛域名证书 |

---

## 2. 逐项详情

### Q1 自定义运行时与 Node 版本

#### Q1.1 可选运行时与内置 Node

官方文档《自定义运行时》列出：

| 标识符 | 操作系统 | 内置 Node |
|---|---|---|
| `custom.debian12` | Debian 12 | 无（内置 Python 3.11/3.12） |
| `custom.debian11` | Debian 11 | 无（内置 Python 3.12） |
| `custom.debian10` | Debian 10 | Node.js 20.10.0（`/var/fc/lang/nodejs20/bin/node`）、Node.js 18.19.0（`/var/fc/lang/nodejs18/bin/node`） |
| `custom` | Debian 9 | Node.js 10.16.2 |

来源：<https://help.aliyun.com/zh/functioncompute/custom-runtime/>

结论：方案里的 `custom.debian12` 本身没有 Node，必须挂 `Nodejs24` 层；不要写 `runtime: nodejs20`（内置 Node 20 在 `custom.debian10`，且 Node 20 已 EOL，官方安全公告也建议迁到 custom + Nodejs22/24 层）。

#### Q1.2 Node ≥20 的层

`ListLayers --official` 实测（cn-beijing）：

```bash
aliyun fc ListLayers --official true --prefix Nodejs24 --region cn-beijing
# layerName Nodejs24, version 2, compatibleRuntime
#   ["custom.debian10","custom.debian11","custom.debian12"]
#   arn acs:fc:cn-beijing:official:layers/Nodejs24/versions/2
#   description Node.js 24 Runtime layer ... (Node.js 24.22.1)
```

`Nodejs22` 为 `versions/4`（22.23.4），同样兼容 debian12。层路径：

- Nodejs24：`PATH=/opt/nodejs24/bin:...`，可执行文件 `/opt/nodejs24/bin/node`
- Nodejs22：`PATH=/opt/nodejs22/bin:...`，可执行文件 `/opt/nodejs22/bin/node`

来源：

- <https://help.aliyun.com/zh/functioncompute/configure-common-layers-for-a-function-1>
- <https://github.com/awesome-fc/awesome-layers/blob/main/docs/Nodejs24/README.md>

#### Q1.3 customRuntimeConfig、/code、/tmp

`CreateFunction` 实测配置：

```json
"customRuntimeConfig": {
  "command": ["/opt/nodejs24/bin/node"],
  "args": ["server/index.js"],
  "port": 3000
}
```

函数内 `/api/research/info` 返回：

```json
{
  "node": "v24.22.1",
  "cwd": "/code",
  "uid": 0,
  "codeWritable": true,
  "tmpWritable": true,
  "dirs": "drwxr-xr-x ... /code\ndrwxr-xr-x ... /opt\ndrwxrwxrwt ... /tmp",
  "disk": "... /code 9.9G ... / 9.9G ...",
  "memory": "Mem: 1058 ..."
}
```

说明：

- 2021-12-01 之后创建的函数，执行用户 root，所有目录可写（官方文档明确）；`/code` 实测可写，方案里“/code 只读”是旧假设，需删除。
- 但**不要**把运行期需要持久化的数据写 `/code` 或 `/tmp`：实例回收即丢。
- `diskSize` API 可选 512 或 10240 MB；实测 `diskSize=512` 被接受，`df` 显示 9.9G 是平台挂载口径，按文档理解为 512MB 配额、10GB 上限，不要依赖 df 数字。

#### Q1.4 实测 Node + 健康检查

完整模板（`sandbox/game-template`）`npm ci && npm run build && npm prune --omit=dev` 后打包（约 2.6MB ZIP / 9.3MB 解压），挂 Nodejs24 v2 层，`custom.debian12`，0.5 vCPU / 1GB / 512MB 磁盘。经 Nginx 反代访问：

```text
GET /api/health  -> HTTP 200 {"ok":true}
GET /             -> HTTP 200 text/html，Content-Disposition: inline
GET /dist/game.js -> HTTP 200 text/javascript, Content-Length 1395859
```

Node 版本 `v24.22.1`，Express 5 + Socket.IO 4 正常启动。

---

### Q2 代码包来源与限制

#### Q2.1 OSS 代码包要求

实测通过：

```json
"code": {
  "ossBucketName": "ai-game-platform-v6-bj",
  "ossObjectName": "ai-game-platform-v6/research/fc3-runtime/research-app-v3.zip"
}
```

- **支持带前缀路径**：对象 key 含多级前缀正常。
- **必须同地域**：
  - 北京函数 + 北京 bucket：成功。
  - 北京函数 + 杭州 bucket：`403 AccessDenied: unable to access object ... in bucket ...`。
  - 杭州函数 + 杭州 bucket（对照）：成功，`codeSize=2693334`。
  - 结论：跨地域 OSS 代码包不可用；平台 bucket 与 FC 都在 `cn-beijing`，满足。
- **角色**：不传 `role` 也能创建并运行（FC 3.0 服务关联角色可读同地域 OSS）；显式传最小权限角色也可以。建议仍使用独立 RAM 子账号 + 函数角色，便于权限收敛。
- 官方提示：OSS 代码包报 `unable to access object` 时，给当前用户/角色授予 `oss:GetObject`（Bucket 级 `ListObjects` 也要）。来源：<https://help.aliyun.com/zh/functioncompute/api-fc-2023-03-30-createfunction>

#### Q2.2 代码包大小

| 方式 | 上限 |
|---|---|
| 控制台/开发者工具/OSS 指定代码包（北京） | 500MB ZIP |
| SDK/API base64 `zipFile` | 100MB（base64 后 + body 其他内容 <100MB） |
| 解压后 | 官方未给单独上限；临时磁盘最大 10GB |

来源：<https://help.aliyun.com/zh/functioncompute/limits-of-usage>

实测包 2.6MB ZIP / 9.3MB 解压，远低于上限。

#### Q2.3 更新生效与状态字段

- `UpdateFunction` 改 OSS 代码后，`lastModifiedTime` 立即更新，`codeChecksum` 变为新值。
- `GetFunction` 的 `state`、`lastUpdateStatus`、`lastUpdateStatusReason` 在 ZIP 代码更新场景均为 `null`（不是返回 `Ready/Updating`）；不能靠这些字段等待。
- 新函数更新后约 **2–4 秒** 新代码可服务；已有热实例可能短暂继续返回旧代码，必须用健康检查/版本号确认。
- 建议：不要等状态字段，改为 `GET /api/health` 轮询（200 且版本号匹配）直到超时。

---

### Q3 ESM 依赖解析

本地 Node 24 实测：

```bash
NODE_PATH=/path/to/node_modules node index.mjs
# Error [ERR_MODULE_NOT_FOUND]: Cannot find package 'express'
# imported from .../index.mjs

NODE_PATH=/path/to/node_modules node index.cjs
# express cjs ok function
```

结论：

- ESM `import` 不读 `NODE_PATH`，只按 `node_modules` 向上查找。
- FC 层解压到 `/opt`，不会自动变成 `/code` 的 `node_modules`；也没有找到官方“ESM + 层自动解析”的说明。
- **维持方案 3.2：生产依赖打进 zip**，不使用“层 + NODE_PATH”。Node 24 层只提供解释器，不提供业务依赖。

---

### Q4 实例上限与并发

#### Q4.1 单实例并发

- 范围 1–200；仅自定义运行时/自定义镜像支持，标准运行时不支持。
- 来源：<https://help.aliyun.com/zh/functioncompute/configure-the-concurrency-of-a-single-instance>

#### Q4.2 如何限制最大实例数为 1（关键）

`PutConcurrencyConfig`：

```bash
aliyun fc PUT /2023-03-30/functions/research-conc/concurrency \
  --body '{"reservedConcurrency":1}'
```

实测（函数 `research-conc`，`instanceConcurrency=2`，`reservedConcurrency=1`，新鲜实例，3 个并发 `/api/research/sleep?ms=4000`）：

```text
k1 200 4.18s  instance=c-...  （同一个实例）
k2 200 4.19s  instance=c-...
k3 429 1.53s  {"Code":"ResourceExhausted",
                "Message":"Function concurrent request count exceeded"}
```

结论：

- `reservedConcurrency` 的实际语义是 **该函数/版本可用的实例数上限**，不是“请求并发数上限”。
- 最大请求并发 ≈ `reservedConcurrency × instanceConcurrency`。
- 要固定 1 个实例、同时允许多人联机：`reservedConcurrency=1`，`instanceConcurrency=100`（或 200）。
- 如果把 `reservedConcurrency` 设成 1、`instanceConcurrency` 也设成 1，则同一时刻只能有 1 个请求/WS，多人游戏会 429。
- 官方文档措辞“预留并发包含预留实例和按量实例的总并发”容易误解；Serverless Devs 文档明确写“最大按量实例数量”。建议在方案中写明“值 = 实例数上限”。

补充实测：同一函数 `live` 别名有活动 WebSocket 时，未加别名的 LATEST 入口返回 429；`pre` 别名仍可启动实例并 200。说明不同 qualifier 的实例池/调度并不完全共享。生产只使用别名触发器（`live`/`pre`），不要暴露 LATEST。

#### Q4.3 触达上限行为

- 同步 HTTP：直接 429，`ResourceExhausted`，不排队。
- WebSocket 握手同样在网关层被拒绝（HTTP 429），客户端应指数退避重连。
- 官方错误码：429 `ResourceExhausted`；503 `ResourceThrottled`（实例总数超地域限制）。

#### Q4.4 空闲冻结/回收

官方《配置实例生命周期》：

- 请求结束后实例会被冻结；后台进程/线程/协程无法继续运行，异步日志也可能没写入。
- 无请求一段时间后实例销毁；`idleTimeout` 可配置，API 实测最小 **300 秒**（传 60 报 `InvalidArgument: IdleTimeout is too small (min: 300)`）。
- 带全局 `setInterval` 的实例实测在 15 分钟内仍持续运行（`frozenTicks` 持续增长），说明后台任务会阻止冻结/回收，但这不能作为可靠后台任务机制。
- 结论：模板/提示词里“实例会冻结、内存状态会丢、不要依赖 setInterval”的警告是正确的；长连接期间实例保持活跃并按活跃时长计费。

---

### Q5 HTTP 触发器 + WebSocket + 反代

#### Q5.1 触发器 URL

创建后返回：

```json
"httpTrigger": {
  "urlInternet": "https://research-game-jtymumlgtx.cn-beijing.fcapp.run",
  "urlIntranet": "https://research-game-jtymumlgtx.cn-beijing-vpc.fcapp.run"
}
```

- 格式：`https://<function-name>-<random-suffix>.cn-beijing.fcapp.run`。
- 同一触发器在 `UpdateFunction`、`PublishFunctionVersion`、`UpdateAlias` 后 URL 不变（实测 live 触发器切换版本后仍是同一 URL）。
- 删除/重建触发器会生成新的随机后缀；`GetTrigger` / `ListTriggers` 都能拿到 `urlInternet`。
- 每个版本或别名最多 1 个 HTTP 触发器（官方限制）；`live` 和 `pre` 各一个触发器即可。

#### Q5.2 默认域名响应头

实测 `GET /`：

```text
HTTP/1.1 200 OK
Content-Type: text/html; charset=utf-8
Content-Disposition: attachment
Access-Control-Expose-Headers: Date,x-fc-request-id
X-Fc-Request-Id: ...
```

- 只强制追加 `Content-Disposition: attachment`，未发现 CSP、`X-Content-Type-Options`、`X-Frame-Options` 等额外头。
- Nginx `proxy_hide_header Content-Disposition; add_header Content-Disposition inline always;` 后，浏览器正常渲染 HTML。
- `/dist/game.js` 同样被追加 attachment，剥离后 `text/javascript` 正常。

#### Q5.3 WebSocket

官方文档：

- HTTP 触发器支持 WebSocket；握手要求触发器支持 GET。
- 连接最长存活 = 函数 `timeout`；超过后强制关闭，客户端收到 1006。
- 空闲连接可能被 NAT 等中间节点关闭；建议 ping/pong 保活 + 客户端自动重连。
- 计费与 HTTP 相同：按连接存续时长计实例时长；单实例多并发时从第一个连接到最后一个连接结束。

实测：

- 330 秒保持：`connected transport=websocket`，`pongs=329`，无中断。
- 60 秒超时函数：客户端在 59.9 秒收到 `disconnect transport close`，正好等于 `timeout=60`。
- 结论：`timeout=3600` 时单连接最长 1 小时；客户端必须处理 1006/transport close 并重连。方案 3.5 的约束正确。

#### Q5.4 Nginx 反代实测

测试环境：本机 Docker `nginx:1.27`，mock `/api/internal/play/resolve` 返回 `X-Fc-Host`，上游为真实 FC 函数；`nginx-play-research.conf` 见交付物。

结果：

```text
# HTML
HTTP/1.1 200 OK
Content-Type: text/html; charset=utf-8
Content-Disposition: inline
Content-Length: 4168

# /dist/game.js
HTTP/1.1 200 OK
Content-Type: text/javascript; charset=utf-8
Content-Disposition: inline
Content-Length: 1395859

# Socket.IO
2026-... connected ... transport=websocket in 249ms
2026-... pongs=30 elapsed=30.3s
...
2026-... HOLD_DONE pongs=329 elapsed=330.3s
```

最终用修正后的 `server_name`（能正确捕获 sid）复测：12:43:27 连接，12:48:57 主动断开，`330.4s / 329 pong`，无中断。

关键结论：

- `auth_request_set $fc_host $upstream_http_x_fc_host;` + `proxy_pass https://$fc_host;` + `proxy_ssl_server_name on; proxy_ssl_name $fc_host;` 可用，前提是配置 `resolver`。
- **`server_name` 正则必须写成**：
  ```nginx
  server_name "~^(?<game_sid>[0-9a-f]{32})\.play\.chatgqt\.top$";
  ```
  - 不加引号的 `{32}` 会让 Nginx 报 `directive "server_name" is not terminated by ";"`。
  - 写成 `\{32\}` 虽然能通过 `nginx -t`，但 PCRE 会把它当字面量 `{32}`，`$game_sid` 捕获为空（实测 mock 收到 `sid=` 空）。
- **`/api/internal/play/resolve` 对不存在游戏必须返回 403**：
  - mock 返回 404 时，Nginx 主请求是 **500**（`auth_request` 的非 401/403 视为错误）。
  - mock 返回 403 + `error_page 401 403 = @not_found;` 时，主请求正确返回 404。
- **API 上游必须用 `upstream` 块**：
  - `proxy_pass http://api:8000/api/internal/play/resolve?sid=$game_sid;` 含变量，Nginx 会用 `resolver`（223.5.5.5）解析 `api`，解析不了 Docker 服务名。
  - `upstream api_upstream { server api:8000; }` + `proxy_pass http://api_upstream/...` 实测可用（Nginx 启动时经 Docker DNS 解析）。
- `proxy_cache` 缓存 resolve 的 200 响应时，`X-Fc-Host` 响应头也被缓存；停掉 mock 后第二次请求仍 200（缓存命中），说明 3.4.2 的缓存方案可行。
- `proxy_hide_header Content-Disposition` 与 `add_header ... inline` 生效；WebSocket 透传正常。

#### Q5.5 匿名触发器与来源限制

- 匿名触发器下，任何知道 `fcapp.run` 地址的人都能直接访问 HTML/API/WebSocket；HTML 会变下载，但 API/WS 可用。
- `disableURLInternet=true` 实测公网直接 403：
  ```json
  {"Code":"AccessDenied","Message":"access denied due to function internet URL is disabled"}
  ```
  这也会让腾讯云 Nginx 无法访问（它不是 VPC 内），因此不能用。
- FC HTTP 触发器没有 IP 白名单；鉴权类型有匿名、函数签名、JWT、Bearer 等，但跨云 Nginx 要做签名/JWT 注入成本高。
- 结论：保留方案 3.6 的 `X-Play-Token` 应用层校验（Nginx 统一注入，`/api/health` 可例外），这是成本最低的“只允许平台反代访问”手段。匿名触发器无法做到真正的来源隐藏。

---

### Q6 版本与别名

#### Q6.1 用法与切换行为

实测流程：

```text
PublishFunctionVersion -> versionId=1
CreateAlias live -> versionId=1
CreateTrigger http-live qualifier=live -> url
UpdateFunction（改配置） -> PublishFunctionVersion -> versionId=2
UpdateAlias live -> versionId=2
```

- `CreateAlias` 的字段是 `versionId`（不是 `version`），缺了会 400 `VersionID is required`。
- `UpdateAlias` 也是 `versionId`。
- 切换后新请求不是瞬时切完：更新后 t+2s 仍返回 v1，t+4s 返回 v2（多次观察到 2–4s 传播窗口）。
- 已有 WebSocket 连接在切换时**未中断**：330s 测试中 12:18:25 切别名，连接继续 pong 到 12:23:44。
- 触发器 URL 不随别名切换变化。
- 结论：发布流程中 `UpdateAlias` 后至少等待 5s，并用带版本号的健康检查/响应确认；已有 WS 可继续服务到自然断开，新连接走新版本。

#### Q6.2 版本数量与删除限制

- 官方配额文档未列出“单函数版本数上限”；配额中心也没有该项（查询 27 项无版本数）。**未确认**，需要以控制台/工单为准。
- 实测：删除被别名引用的版本：
  ```text
  DELETE /functions/research-upd/versions/6
  -> 409 VersionAlreadyInUse
     "the version '6' is already in use by alias 'cold'..."
  ```
- 删除未被引用的版本 1：成功。
- 官方《版本管理》：删除版本不会删除指向它的别名/触发器；必须先移除引用，否则调用会报错。
- 结论：清理旧版本时，先把别名指向保留版本，再删旧版本；`FC_KEEP_VERSIONS` 逻辑要先查 `ListAliases`。

#### Q6.3 切别名前的健康检查

可行方案：临时别名 `pre` + 临时触发器 `http-pre`（qualifier=`pre`），先 `GET pre-url/api/health`，确认 200 和版本号，再 `UpdateAlias live -> 新版本`，最后删除 `http-pre` 和 `pre`。

实测：

- 新版本发布后创建 `pre` 别名和触发器，`/api/health` 首次 1.16s（冷启动），后续 0.20–0.29s，均 200。
- `live` 有活动 WebSocket 时，`pre` 仍能启动独立实例并返回 200。
- 同一时刻未加别名的 LATEST 入口出现 429；因此生产入口必须走别名。
- 如果 pre 健康检查遇到 429：临时 `PutConcurrencyConfig` 把 `reservedConcurrency` 调到 2，切完再降回 1；成本是短暂多 1 个实例。
- 成本：别名/触发器不额外收费；健康检查只产生极少 CU。

---

### Q7 配额

#### Q7.1 数量配额

实测/官方：

| 项 | 值 | 来源 |
|---|---|---|
| 单函数触发器数 | 50 | 配额中心 `fc_quota_num_triggers_limit` |
| 每个版本/别名的 HTTP 触发器 | 最多 1 个 | HTTP 触发器文档 |
| 地域实例数 | 300（可提额，支持范围 100–600） | 配额中心 `fc_quota_account_concurrency` |
| 北京 CPU 函数总 vCPU | 600 | 配额中心 `fc_quota_cpu_function_total_vcpu_limit` |
| 北京 CPU 函数总内存 | 1200 GB | 配额中心 `fc_quota_cpu_function_total_memory_limit` |
| 单函数实例上限 | 地域上限的 90%（300→270） | 官方“设置函数配额” |
| 单账号函数数量 | **官方 3.0 文档未列，未确认** | — |
| 单函数版本数 | **官方 3.0 文档未列，未确认** | — |

提额方式：配额中心提交申请（需业务理由）；不支持的项提工单/钉钉群 64970014484。

#### Q7.2 API 调用频率

- 阿里云 OpenAPI 门户 FC 3.0 页面标注：“流控信息：当前云产品 API 请求速率暂未透出”。
- 实测 50 并发 `GetFunction` 全部成功（总耗时 0.47s，最大 0.46s），未出现 429。
- 结论：没有公开的统一 QPS 数字；平台发布时建议串行或最多 10–20 并发，遇到 429/5xx 指数退避（0.5s/1s/2s/4s，最多 3–5 次）。

---

### Q8 网络

#### Q8.1 默认公网

- FC 函数默认允许访问公网（`internetAccess=true`），无需 VPC。
- 实测函数内 `pg` 连接 `43.140.218.98:18086` 的临时库 `research_fc3`，`select 1` 成功。
- 来源：<https://help.aliyun.com/zh/functioncompute/configure-network-settings>

#### Q8.2 出网计费与固定 IP

- 公网出流量走 CDT 计费；中国内地 20GB/月免费（账号维度总 220GB/月，其中非内地 200GB）。
- 默认出口 IP **动态且不可枚举**；需要固定 IP 时要配置 VPC + 公网 NAT 网关 + EIP，并关闭“允许函数默认网卡访问公网”，会产生 NAT/EIP 费用。
- 当前游戏 PostgreSQL 是公网 IP + 18086，未配置白名单，所以不需要固定 IP；后续若加白名单再评估。
- 来源：
  - <https://help.aliyun.com/zh/functioncompute/configure-static-public-ip-addresses>
  - <https://help.aliyun.com/zh/cdt/internet-data-transfers/>

#### Q8.3 实测 PG 连接

```text
冷启动: {"ok":true,"connectMs":71,"queryMs":7,"totalMs":178}
热连接: {"ok":true,"connectMs":25,"queryMs":6,"totalMs":31}
        {"ok":true,"connectMs":37,"queryMs":8,"totalMs":45}
```

结论：跨云公网 PG 连接可接受；冷启动时 `pg` 建连约 70ms，总耗时 178ms。游戏服务建议复用连接池，避免每个请求新建连接。

---

### Q9 冷启动与性能

#### Q9.1 实测（0.5 vCPU / 1GB，完整模板 + 生产依赖，经本地 Nginx 反代）

5 个独立新函数，每个第一次请求（冷启动）：

| # | cold TTFB | warm TTFB |
|---|---|---|
| 1 | 1.1947s | 0.2110s |
| 2 | 1.3281s | 0.2100s |
| 3 | 1.4366s | 0.2008s |
| 4 | 1.3315s | 0.2017s |
| 5 | 1.5586s | 0.1969s |
| 中位数 | **1.3315s** | **0.2017s** |

- 冷启动包含：FC 调度 + 实例创建 + Node 24 层挂载 + 2.6MB 代码解压 + Express/Socket.IO 启动 + Nginx 反代。
- 热请求约 0.20s（主要是 Nginx + FC 网关 + 应用响应）。
- 首次函数（代码未缓存）可能到 1.7s；稳定后 1.2–1.6s。
- 方案 7 节“通常 1 s 内”过于乐观，建议改为“约 1–1.6s；热门游戏可配最小实例数（会产生常驻费用）”。

#### Q9.2 规格组合

官方实例规格：

- vCPU 0.05–16，必须 0.05 的倍数；
- 内存 128–32768MB，必须 64MB 的倍数；
- vCPU:内存（GB）比例必须在 1:1 到 1:4 之间；
- 磁盘 512MB 或 10240MB，512MB 默认、免费；10GB 为最大。
- 0.5 vCPU + 1024MB 是 1:2，合法；实测创建并运行成功。

来源：<https://help.aliyun.com/zh/functioncompute/instance-types-and-specifications>

---

### Q10 计费核对

#### Q10.1 CU 单价与换算

官方计费：

| 计费项 | CU 转换系数 |
|---|---|
| 活跃 vCPU | 1.0 CU/(vCPU·s) |
| 活跃内存 | 0.15 CU/(GB·s) |
| 调用次数 | 75 CU/万次 |
| 磁盘 | 0.05 CU/(GB·s)（512MB 免费） |

阶梯 1（0–2 亿 CU）：0.00011 元/CU；阶梯 2/3 更低。2024-08-27~2026-08-27 的 8 折活动价 0.000088 元/CU **已过期**（当前 2026-12-05），按 0.00011 计算。

0.5 vCPU + 1GB 活跃：

```text
每秒 CU = 0.5×1 + 1×0.15 = 0.65 CU/s
每小时 CU = 0.65×3600 = 2340 CU
每小时费用 = 2340×0.00011 = 0.2574 元
```

单次调用费用（75 CU/万次）：约 0.000000825 元/次，可忽略。

免费额度：

- 新用户：150,000 CU/月，连续 3 个月（阿里云账号与 RAM 用户共享）。
- CDT 公网出流量：中国内地 20GB/月免费；总免费额度 220GB/月（非内地 200GB）。
- 低于 0.01 元/小时按 0.01 元计费（有调用或持续占资源时）。

来源：

- <https://help.aliyun.com/zh/functioncompute/billing-overview-of-fc>
- <https://help.aliyun.com/zh/functioncompute/trial-quota-1>
- <https://help.aliyun.com/zh/cdt/internet-data-transfers/>

结论：方案第 8 节“0.21–0.26 元/小时”应改为 **约 0.26 元/小时**（按当前阶梯 1 原价）；15 秒 WebSocket 约 `15×0.65×0.00011=0.00107 元`，方案数字正确；20GB 内地免费额度正确。

#### Q10.2 多并发/WebSocket 计费

- 单实例多并发按**实例实际占用时长**计费：从第一个请求开始到最后一次请求结束，多个并发请求不重复计费。
- WebSocket 空闲保持连接期间，实例仍处于活跃/占用状态，按连接时长计费；“无请求不计费”只适用于没有连接/后台任务的空闲实例。
- 结论：方案 3.5“单机游戏不得在页面加载时建立空闲 WS”正确；WS 断开即停止计费。

---

### Q11 Python SDK

#### Q11.1 版本/兼容性

- 安装：`uv pip install alibabacloud_fc20230330`，实测版本 **4.8.5**。
- Python 3.12 虚拟环境安装、导入、调用均正常。
- **没有 async client**；`Client` 只有同步方法。FastAPI 中建议：
  ```python
  await asyncio.to_thread(client.get_function, name, models.GetFunctionRequest())
  ```
- endpoint：
  - `fcv3.cn-beijing.aliyuncs.com`（CLI 使用）
  - `<account_id>.cn-beijing.fc.aliyuncs.com`（API 文档形式）
  - 两者实测都可用；建议配置项可覆盖。

#### Q11.2 最小可运行示例

完整示例见 `fc3-research-assets/fc3_sdk_example.py`，包含：

- `GetFunction`
- `CreateFunction`（OSS 代码 + `custom.debian12` + Nodejs24 层 + 自定义端口）
- `UpdateFunction`
- `PublishFunctionVersion`
- `CreateAlias` / `UpdateAlias`
- `CreateTrigger`（HTTP 匿名、绑定别名）
- `GetTrigger`
- `PutConcurrencyConfig`
- `DeleteFunction`（必须先删触发器、别名、版本；否则 409 `FunctionNotEmpty`）

实测跑通的完整生命周期（脱敏）：

```text
CreateFunction -> functionId=...
GetFunction -> research-sdk
PublishFunctionVersion -> versionId=1
CreateAlias live -> versionId=1
CreateTrigger http qualifier=live -> https://research-sdk-xxxx.cn-beijing.fcapp.run
PutConcurrencyConfig -> {"reservedConcurrency":1}
GetConcurrencyConfig -> {"reservedConcurrency":1}
```

字段坑：

- `CreateTrigger.triggerConfig` 必须是 **JSON 字符串**（`json.dumps(...)`），直接传对象报 `cannot unmarshal object into struct field ... of type string`。
- `CreateAlias` / `UpdateAlias` 的版本字段是 `versionId`。
- `GetFunction` 的第二个参数不能传 `None`，要传 `models.GetFunctionRequest()`。
- `CreateFunction` 的 `handler` 必填，即使自定义运行时不使用，也要给 `index.handler`。

删除顺序实测：

```text
DeleteFunction（还有 3 个触发器） -> 409 FunctionNotEmpty: has triggers
删触发器后 DeleteFunction（还有别名） -> 409 FunctionNotEmpty: has active 'aliases'
删别名后 DeleteFunction（还有版本） -> 409 FunctionNotEmpty: has active 'versions'
删版本后 DeleteFunction -> 成功
```

因此 `delete_function_cascade` 的顺序必须是：**触发器 → 别名 → 版本 → 函数**。删除游戏时也要按这个顺序清理，最后删 OSS 包。

#### Q11.3 错误码与重试

实测：

| 场景 | 错误码 | HTTP |
|---|---|---|
| 查不存在的函数 | `FunctionNotFound` | 404 |
| 重复创建函数 | `FunctionAlreadyExists` | 409 |
| 并发更新同一函数 | `ConcurrentUpdateError` | 409 |
| 删除还有触发器/别名/版本的函数 | `FunctionNotEmpty` | 409 |
| 删除被别名引用的版本 | `VersionAlreadyInUse` | 409 |
| 发布无变化的版本 | `VersionPublishError`（No changes were made since last publish） | 400 |

“不存在则创建”用 `FunctionNotFound` 判断；并发更新用指数退避重试（0.2/0.5/1/2s，最多 3–5 次）；删除顺序见 Q11.2。

---

### Q12 Caddy On-Demand TLS

#### Q12.1 语法与 ask 协议

```caddyfile
{
    on_demand_tls {
        ask http://127.0.0.1:18080/api/internal/play/tls-check
    }
}

*.play.chatgqt.top {
    tls {
        on_demand
    }
    reverse_proxy 127.0.0.1:18080 {
        flush_interval -1
    }
}
```

官方说明：

- `ask` 会向给定 URL 发 HTTP 请求，查询串为 `?domain=<域名>`。
- 返回 **2xx** 才允许签发；其他状态码取消签发并报 TLS 握手错误。
- ask 端点要尽量快（毫秒级），做数据库索引查询，不要做 DNS/复杂网络请求。
- Caddy 已移除 `interval`/`burst` 限流选项，不建议再用。

来源：<https://caddyserver.com/docs/caddyfile/options>（On-Demand TLS 段）

#### Q12.2 Let's Encrypt 速率限制与证书取舍

官方限制（2026-08-05 更新）：

- 同一注册域：**每 7 天最多 50 张新证书**；按注册域全局累计，所有 ACME 账号都算。
- 每账号：每 3 小时最多 300 个新订单。
- 同一组标识符：每 7 天最多 5 张。
- 超限后返回 429/`too many certificates`，只能等窗口恢复；撤销证书不重置额度。

对“每个游戏一个子域名”的影响：

- 每个新游戏首次访问都会申请一张新证书，计入 `chatgqt.top` 的 50 张/7 天额度。
- 每周新游戏超过约 50 个就会触顶；重装/清空 Caddy 存储还会消耗“同一组标识符 5 张/7 天”。
- 结论：On-Demand 适合小规模/内测；正式规模化建议用 **DNS-01 泛域名证书** `*.play.chatgqt.top`（腾讯云 DNSPod 插件或 certbot/acme.sh 外部签发后挂载），一次签发覆盖所有游戏子域，避免逐个子域申请。代价是 Caddy 需要编译 DNS 插件，或把证书文件挂给 Caddy `tls cert.pem key.pem`。

---

## 3. 方案修订建议

对应 [fc3-runtime-migration.md](./fc3-runtime-migration.md)：

### 3.1 FC 函数配置（3.1 节）

1. **运行时表**：
   - `runtime: custom.debian12`
   - `layers: ["acs:fc:cn-beijing:official:layers/Nodejs24/versions/2"]`
   - `customRuntimeConfig.command: ["/opt/nodejs24/bin/node"]`
   - 环境变量 `PATH=/opt/nodejs24/bin:/usr/local/bin:/usr/local/sbin:/usr/bin:/sbin:/bin`
   - 不要写“debian12 内置 Node”；删除“否则挂 Node 层”的不确定表述。
2. **实例上限**：
   - `PutConcurrencyConfig.reservedConcurrency = 1` 表示**最多 1 个实例**，不是“请求并发 1”。
   - `instanceConcurrency = 100`（可到 200）表示单实例最多 100 个并发请求/WS。
   - 在 3.1 表格/3.5 写明 `最大实例数 = reservedConcurrency`，避免落地时误设 `instanceConcurrency=1`。
3. **磁盘**：`diskSize: 512` 合法且默认免费；不要写“必须 10GB”。`/code` 可写但不要持久化。
4. **角色**：OSS 代码包同地域时可不传 `role`（SLR 可读）；仍建议显式最小权限角色。跨地域 OSS 不可用。
5. **超时**：`timeout=3600` 可行；WebSocket 连接最长 1 小时，客户端必须重连。

### 3.4.1 Caddy 子域名（3.4.1 节）

- On-Demand TLS 语法正确，但 **Let's Encrypt 每注册域 7 天 50 张新证书** 是硬限制。若游戏数量可能每周 >50，改为 DNS-01 泛域名证书（推荐），或至少：
  - 在 API 侧限制每日新签发数；
  - 预发/灰度阶段预热证书；
  - 监控 Caddy 日志的 `rate limit`/`too many certificates`。
- `ask` 端点返回 200 表示允许，404/403 表示拒绝；建议对 `domain` 做严格后缀校验（必须以 `.play.chatgqt.top` 结尾），防止被刷任意域名。

### 3.4.2 Nginx play server（3.4.2 节，必须改）

1. `server_name` 改为：
   ```nginx
   server_name "~^(?<game_sid>[0-9a-f]{32})\.play\.chatgqt\.top$";
   ```
   不要用未加引号的 `{32}`，也不要用 `\{32\}`（能过语法但捕获为空）。
2. `/api/internal/play/resolve` 对“游戏不存在”返回 **403**，不要返回 404；Nginx 用 `error_page 401 403 = @not_found;`。
3. API 上游改用 `upstream api_upstream { server api:8000; }`，避免 `proxy_pass` 变量 + 公网 resolver 解析不了 `api`。
4. 保留 `resolver 223.5.5.5 119.29.29.29`（用于 `$fc_host` 的 `fcapp.run` 解析）、`proxy_ssl_server_name on`、`proxy_ssl_name $fc_host`、`proxy_hide_header Content-Disposition`、`add_header ... inline`。
5. `proxy_cache` 方案可用；实测缓存命中仍能拿到 `X-Fc-Host`。
6. 主站 server 块继续 `deny` 外部访问 `/api/internal/`；resolve 只允许 Nginx 内网调用。

### 4 发布流程（4 节）

1. `UpdateFunction` 后不要等 `state/lastUpdateStatus`（ZIP 更新为 null）；轮询 `GET pre-url/api/health` 直到 200 且版本匹配。
2. 健康检查用**临时别名 `pre` + 临时触发器**，不要用 LATEST；切 `live` 前完成检查。
3. `UpdateAlias live` 后等待 5s 再标记部署完成；期间新请求可能仍旧版本。
4. 如果 pre 健康检查 429：临时 `reservedConcurrency=2`，切完恢复 1。
5. 清理旧版本前先 `ListAliases`，把别名指向保留版本；`DeleteFunctionVersion` 被引用会 409。

### 5 代码改造（5.1 节）

1. `FcClient` 使用 `alibabacloud_fc20230330`，endpoint 建议配置化（`fcv3.<region>.aliyuncs.com` 或 `<account_id>.<region>.fc.aliyuncs.com`）。
2. SDK 无 async，FastAPI 中用 `asyncio.to_thread` 包装；所有调用设置重试/超时。
3. `CreateFunction` 必须带 `handler`（占位 `index.handler`）、`layers`、`customRuntimeConfig`、`instanceConcurrency`。
4. `CreateTrigger.triggerConfig` 用 `json.dumps`；`qualifier` 指向 `live`/`pre`。
5. 错误码处理：`FunctionNotFound`（创建）、`ConcurrentUpdateError`（重试）、`FunctionNotEmpty`（先删触发器）、`VersionAlreadyInUse`（先删别名）。
6. 删除游戏时：删触发器 → 删/改别名 → 删版本 → `DeleteFunction` → 删 OSS 包。

### 5.4 配置项（5.4 节）

建议新增/明确：

```dotenv
FC_RUNTIME=custom.debian12
FC_NODE_LAYER=acs:fc:cn-beijing:official:layers/Nodejs24/versions/2
FC_NODE_BIN=/opt/nodejs24/bin/node
FC_MAX_INSTANCES=1          # -> PutConcurrencyConfig.reservedConcurrency
FC_INSTANCE_CONCURRENCY=100 # -> CreateFunction.instanceConcurrency
FC_HEALTHCHECK_ALIAS=pre
```

`FC_MAX_INSTANCES` 不要再被误实现为 `instanceConcurrency=1`。

### 7 风险（7 节）

- 冷启动改为“约 1–1.6s（首次可能 1.7s）”，不是“通常 1s 内”。
- 增加“别名切换 2–4s 传播窗口”风险与等待/重试措施。
- 增加“On-Demand 证书每周 50 张”风险与泛域名证书方案。

### 8 费用（8 节）

- 0.5 vCPU / 1GB 活跃约 **0.257 元/小时**（原价），不是 0.21–0.26；若未来有活动价再下调。
- 新用户 150k CU/月×3、CDT 内地 20GB/月正确；低于 0.01 元/小时按 0.01 元计费。

---

## 4. 可复用产物

目录：`docs/chat/2026.12.5/fc3-research-assets/`

| 文件 | 用途 |
|---|---|
| `nginx-play-research.conf` | 实测通过的 Nginx play server 配置（含 `{32}` 引号、403 映射、API upstream、缓存、WS） |
| `fc3_sdk_example.py` | Python SDK 全生命周期示例（凭据仅从环境变量读取，无密钥） |
| `build_fc3_zip.sh` | 从游戏模板构建可运行 ZIP（生产依赖，支持 `PROD_NODE_MODULES`） |
| `mock_resolve.py` | 本地复现 Nginx 反代用的 resolve mock（含 403 缺失游戏分支） |
| `ws_hold_test.mjs` | Socket.IO WebSocket 长连接测试（>=5 分钟） |

---

## 5. 清理确认

> 所有资源均在 `cn-beijing`（另有 1 个 `cn-hangzhou` 对照 bucket/function，已删除）。

### 5.1 创建过的资源

| 资源 | 名称/标识 | 状态 |
|---|---|---|
| FC 函数 | `research-game` | 已删 |
| FC 函数 | `research-upd` | 已删 |
| FC 函数 | `research-sdk` | 已删（SDK 生命周期测试） |
| FC 函数 | `research-conc` | 已删 |
| FC 函数 | `research-cold1..5` | 已删 |
| FC 函数 | `research-norole` | 已删 |
| FC 函数 | `research-cross-hz`（cn-hangzhou） | 已删 |
| FC 函数 | `research-cross`（北京，跨地域失败未创建） | 未创建 |
| FC 触发器 | `http` / `http-live` / `http-pre` / `http-cold` 等 | 随函数删除 |
| FC 别名 | `live` / `pre` / `cold` | 随函数删除 |
| FC 版本 | `research-game` v1–v3、`research-upd` v1–v6 | 随函数删除 |
| OSS 对象 | `ai-game-platform-v6/research/fc3-runtime/*` | 已删（2 个对象） |
| OSS bucket | `research-fc3-hz-20261205`（cn-hangzhou） | 已删 |
| 临时 PostgreSQL 库 | `research_fc3` | 已删 |
| RAM 用户 | `research-fc` + AccessKey | 已删 |
| RAM 角色 | `research-fc-role` | 已删 |
| RAM 策略 | `ResearchFcPolicy`、`ResearchFcOssRead` | 已删 |
| 本地 Nginx 容器 | `research-nginx` | 已停 |
| 本地 mock 进程 | `mock_resolve.py` | 已停 |
| 本地 CLI profile | `research` | 已删 |

### 5.2 删除证明

> 以下命令中的 `--profile research` 是清理前使用的临时 CLI profile，已在清理后删除；保留命令是为了说明验证方式。

**FC 函数（北京 + 杭州均为空）：**

```text
$ aliyun fc ListFunctions --region cn-beijing --profile research --limit 100
[]   # 过滤 research-* 后

$ aliyun fc ListFunctions --region cn-hangzhou --profile research --limit 100
[]   # 过滤 research-* 后
```

删除时验证了 `DeleteFunction` 的依赖顺序：

```text
DeleteFunction research-game（3 个触发器） -> 409 FunctionNotEmpty: has triggers
删触发器后 -> 409 FunctionNotEmpty: has active 'aliases'
删 live/pre 别名后 -> 409 FunctionNotEmpty: has active 'versions'
删 v1/v2/v3 后 -> 成功
GetFunction research-game -> 404 FunctionNotFound
```

`research-upd` 同样删除触发器 `http`/`http-cold`、别名 `cold`、版本 2–6 后删除成功。

**OSS 对象与 bucket：**

```text
$ aliyun oss rm -r oss://ai-game-platform-v6-bj/ai-game-platform-v6/research/fc3-runtime/
Succeed: Total 2 objects. Removed 2 objects.
$ aliyun oss ls oss://ai-game-platform-v6-bj/ai-game-platform-v6/research/
Object Number is: 0

$ aliyun oss rm oss://research-fc3-hz-20261205 -b -f
Removed Bucket: research-fc3-hz-20261205
$ aliyun oss stat oss://research-fc3-hz-20261205
ERROR: ... NoSuchBucket ...
```

**临时 PostgreSQL：**

```text
$ psql ... -c "DROP DATABASE IF EXISTS research_fc3;"
DROP DATABASE
$ psql ... -c "select datname from pg_database where datname='research_fc3';"
(0 rows)
```

**RAM：**

```text
$ aliyun ram ListUsers ...
['ai-game-platform-v6', 'OCR', 'officeHub_stt_tts']   # 无 research-fc
$ aliyun ram ListRoles ...
[]   # 过滤 research 后
$ aliyun ram ListPolicies --PolicyType Custom ...
[]   # 过滤 Research 后
```

`research-fc` 的 AccessKey 已先删除（否则 DeleteUser 报 `DeleteConflict.User.AccessKey`）；策略先删除非默认版本（否则 `DeleteConflict.Policy.Version`）。

**本地：**

```text
$ docker ps -a | grep research   # 无输出
$ pgrep -fl mock_resolve.py      # 无输出
$ aliyun configure list          # 无 research profile
```

**仓库密钥检查：**

```text
$ grep -rnEi "(accesskey|secret|password|postgresql://)" docs/chat/2026.12.5/
（仅示例占位符，无真实密钥）
```
