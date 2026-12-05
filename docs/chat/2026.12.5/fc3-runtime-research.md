# FC 3.0 游戏运行时 · 预研任务书

> 配套方案：[fc3-runtime-migration.md](./fc3-runtime-migration.md)。本文档交给调研 Agent 执行，目标是在正式改造前，把方案里标「需核对」的点全部用**官方文档 + 实测**确认下来。

## 0. 背景速览（调研者必读）

- 项目：AI 游戏平台。每个游戏是一个 `Express 5 + Socket.IO 4 + Phaser 4 + pg` 的 Node 服务（ESM，`"type": "module"`），模板见 `sandbox/game-template/`，入口 `server/index.js`，监听 `PORT`（默认 3000），健康检查 `GET /api/health`。
- 计划：把线上运行时从腾讯云 CloudBase 云托管换成**阿里云函数计算 FC 3.0（cn-beijing）自定义运行时 + HTTP 触发器**，一游戏一函数 `g-<game_sid>`（`game_sid` 为 32 位十六进制）。
- 玩家入口：`https://<game_sid>.play.chatgqt.top`（`chatgqt.top` 已在腾讯云备案）→ 腾讯云北京服务器 `43.140.218.98` 上的 Caddy → Nginx（容器 `aigame-v6-web`，仅绑 `127.0.0.1:18080`）→ 反代 FC 默认域名 `*.cn-beijing.fcapp.run`。**没有阿里云备案域名，不绑 FC 自定义域名。**
- 代码包：平台把构建产物 zip 放在阿里云 OSS 北京 bucket `ai-game-platform-v6-bj`，前缀 `ai-game-platform-v6/`。
- 平台后端 Python（FastAPI，`uv`），计划用 `alibabacloud_fc20230330` SDK。
- 开发阶段，**不考虑历史数据与兼容**，可破坏性变更。

## 1. 调研约束

- 只能使用官方文档 / 官方 SDK / 控制台 / OpenAPI 等正规途径；不要绕过任何权限或安全限制。
- 实测资源统一命名前缀 `research-`，放在 `cn-beijing`，**调研结束后全部删除**（函数、触发器、OSS 测试对象、RAM 测试账号/策略）。
- 不要修改生产服务器 `/etc/caddy/Caddyfile`、生产 Nginx 或生产 `.env`；反代实测请在本地或临时环境用 Docker 起 Nginx 完成（第 Q5 项）。
- 结论必须附**来源链接**或**实测证据**（命令 + 输出 / 截图）；无法确认的写「未确认」并说明原因，不要猜。

## 2. 调研问题清单

每项给出：结论、依据（链接/实测）、对方案的影响（是否需要改方案）。

### Q1 自定义运行时与 Node 版本

1. FC 3.0 当前可选的自定义运行时有哪些（`custom.debian10` / `custom.debian11` / `custom.debian12` / `custom`）？各自内置哪些 Node.js 版本，可执行文件路径是什么？
2. 是否有 ≥ Node 20（最好 22/24）的内置版本？若没有，官方 Node.js 公共层的 ARN、版本与用法。
3. 自定义运行时的 `customRuntimeConfig`（`command`/`args`/`port`）、代码目录 `/code` 是否只读、可写目录（`/tmp`）大小。
4. 实测：用模板（带生产依赖，见 Q3）创建函数，`node --version` 输出 + `/api/health` 返回 200。

### Q2 代码包来源与限制

1. `CreateFunction` / `UpdateFunction` 使用 `code.ossBucketName` + `code.ossObjectName` 的要求：是否必须同地域、是否需要额外角色授权（`role`）、是否支持带前缀路径。
2. 代码包大小上限（OSS 方式 vs 直传 base64），解压后大小上限。
3. 更新代码后多久生效；是否需要等待函数状态（如 `state`/`lastUpdateStatus`）就绪，对应字段名与取值。

### Q3 ESM 依赖解析（确认方案取舍）

1. 验证结论：ESM `import "express"` 不读取 `NODE_PATH`，层挂载到 `/opt` 时无法被 `/code` 下的 ESM 解析到。
2. 若有官方推荐的 ESM + 层用法（如 `/opt/nodejs/node_modules` 是否被自动纳入解析路径），给出依据。
3. 结论决定方案：继续「生产依赖打进 zip」，还是改为「依赖放层」。

### Q4 实例上限与并发

1. 单实例并发 `instanceConcurrency` 的取值范围；自定义运行时是否支持。
2. **如何限制单函数最大实例数为 1**：`PutConcurrencyConfig.reservedConcurrency` 的准确语义（限制的是实例数还是请求并发数？与 `instanceConcurrency` 如何相乘）？是否有其他参数（如弹性配置 `ScalingConfig`/`ProvisionConfig` 中的最大实例数）。给出 SDK 调用示例。
3. 实例上限触达后新请求/新 WebSocket 的行为（排队、429、报错码）。
4. 实例空闲多久被回收；无请求时实例是否冻结（`setInterval` 是否暂停）。

### Q5 HTTP 触发器 + WebSocket + 反代

1. 触发器 `urlInternet` 的格式，是否稳定（更新函数/版本/别名后是否变化），能否通过 `GetTrigger` / `ListTriggers` 拿到。
2. 默认域名 `fcapp.run` 对 HTML 加 `Content-Disposition: attachment` 的官方说明；是否还会加其他影响渲染的头（如 CSP、`X-Content-Type-Options`）。
3. WebSocket：官方支持说明、单连接最长时长（与函数 `timeout` 关系、上限值）、空闲断开时间、计费方式。
4. **实测**：本地用 `nginx:1.27` 容器，按方案 3.4.2 的配置（`auth_request` 可先用固定返回头的 mock 代替）反代 research 函数，验证：
   - 浏览器访问 HTML 正常渲染（非下载），`/dist/*.js` 正常；
   - Socket.IO 用 `transports: ["websocket"]` 连接成功，收发 `ping/pong`，保持 ≥ 5 分钟不断；
   - `auth_request_set` 得到的变量用于 `proxy_pass https://$fc_host` + SNI 是否可行（需 `resolver`）。
5. 匿名触发器下，平台以外直接访问 `fcapp.run` 能做什么；是否有不改代码即可限制来源的手段（如触发器鉴权、IP 白名单），以及与 Nginx 反代的兼容性。

### Q6 版本与别名

1. `PublishFunctionVersion` / `CreateAlias` / `UpdateAlias` 的用法；HTTP 触发器 `qualifier` 绑定别名后，切换别名是否立即生效、是否中断已有 WebSocket。
2. 单函数版本数上限；删除旧版本是否受别名引用限制。
3. 有无办法在**切别名之前**对新版本做健康检查（例如按版本号访问的 URL、或临时别名 + 临时触发器的成本）。

### Q7 配额

1. `cn-beijing` 单账号函数数量上限、单函数触发器数量上限、账号总实例/并发上限；能否提额及方式。
2. API 调用频率限制（Create/Update/Publish 等），平台并发发布时是否需要限流。

### Q8 网络

1. 函数默认是否可访问公网（连接游戏 PostgreSQL：公网 IP + 非标准端口 18086）。
2. 出公网流量计费；是否有固定出口 IP（若游戏库需配置白名单）。
3. 实测：research 函数内 `pg` 连接一个公网 PG（可用临时库）并查询 `select 1`，记录冷启动下连接耗时。

### Q9 冷启动与性能

1. 实测 research 函数（0.5 vCPU / 1 GB，zip 含生产依赖）：冷启动首包耗时（经本地 Nginx 反代，测 5 次取中位数）、热请求耗时。
2. vCPU 与内存的合法组合（0.5 vCPU / 1 GB 是否允许），磁盘 512 MB 是否可选。

### Q10 计费核对

1. FC 3.0 当前 CU 单价与换算（vCPU·s、GB·s、调用次数）、新用户免费额度、CDT 公网流量免费额度，确认方案第 8 节数字。
2. 单实例多并发时计费是否按实例时长（而非请求数 × 时长）；WebSocket 空闲保持连接期间是否计费。

### Q11 Python SDK

1. `alibabacloud_fc20230330` 最新版本、Python 3.12+ 兼容性、是否有异步接口。
2. 给出以下调用的最小可运行示例（脱敏）：`GetFunction`、`CreateFunction`（OSS 代码 + 自定义运行时）、`UpdateFunction`、`PublishFunctionVersion`、`CreateAlias`/`UpdateAlias`、`CreateTrigger`（HTTP 匿名、绑定别名）、`GetTrigger`、`PutConcurrencyConfig`、`DeleteFunction`（含先删触发器/别名/版本的顺序要求）。
3. 资源不存在时的错误码（用于「不存在则创建」判断）、并发更新冲突的错误码与建议重试策略。

### Q12 Caddy On-Demand TLS（只查资料，不动生产）

1. Caddy 2 `on_demand_tls { ask ... }` 当前语法，`ask` 请求的参数格式（`?domain=`）与期望返回码。
2. Let's Encrypt 速率限制对「每个游戏一个子域名证书」的影响（同一注册域每周证书数上限），超限后果；与使用 DNS-01 泛域名证书（腾讯云 DNSPod 插件）的取舍建议。

## 3. 交付物

输出到本目录：`docs/chat/2026.12.5/fc3-runtime-research-report.md`，结构如下：

1. **结论总表**：`编号 | 问题 | 结论 | 置信度(实测/文档/未确认) | 对方案影响`。
2. **逐项详情**：按 Q1–Q12，含来源链接、实测命令与输出。
3. **方案修订建议**：明确列出 [fc3-runtime-migration.md](./fc3-runtime-migration.md) 中需要修改的章节与改法（例如运行时名称、实例上限 API、健康检查时机、证书方案）。
4. **可复用产物**（放 `docs/chat/2026.12.5/fc3-research-assets/`）：
   - 实测用 Nginx 配置；
   - Python SDK 示例脚本（凭据从环境变量读取，**不得提交任何密钥**）；
   - 打包含生产依赖 zip 的脚本。
5. **清理确认**：列出创建过的全部云资源及已删除的证明。

## 4. 验收标准

- Q1、Q2、Q4.2、Q5.3、Q5.4、Q6.1、Q7.1、Q11.2 必须有**实测或官方文档**级结论（这些直接决定实现）。
- 实测 Socket.IO 经 Nginx 反代连接稳定 ≥ 5 分钟。
- 所有 research 云资源已删除，仓库中无明文密钥。
