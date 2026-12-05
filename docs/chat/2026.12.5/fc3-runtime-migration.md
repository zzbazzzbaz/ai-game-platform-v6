# 游戏线上运行时替换：腾讯云 CloudBase 云托管 → 阿里云函数计算 FC 3.0

> 版本：v3（2026-12-05）
> 依据：[fc3-runtime-research-report.md](./fc3-runtime-research-report.md) 实测结论 + 评审意见
> 状态：方案定稿，待实施（本文档不含代码实现）
> 阶段：**MVP**，只覆盖主流程，配额上限、多版本实例交互、Cookie 作用域等边界问题暂不处理

## 0. 修订记录

### v2 → v3（评审意见）

| 项 | v2 | v3 |
|---|---|---|
| 入口路由 | `live`/`pre` 两个别名，切别名发布 | **不用别名**。每次发布 = 一个函数版本 + 一个绑定该版本的 HTTP 触发器（版本 URL）；平台把 `games.runtime_host` 指向新版本 URL 即完成上线 |
| 健康检查 | `pre` 别名检查 + `live` 轮询版本号 | 直接检查新版本自己的 URL，通过后再改数据库；去掉 `GAME_DEPLOY_VERSION` |
| 旧版本 | 保留最近 N 个，其余清理 | **不清理**，所有历史版本同时存在、各自可访问 |
| 删除游戏 | FC 级联清理 | **砍掉删除游戏功能**（包括现有前后端删除能力） |
| 证书 DNS | 按 DNSPod 举例 | `chatgqt.top` DNS 在**阿里云**，用 `caddy-dns/alidns` |
| MVP 范围 | — | 不处理：单函数触发器 50 个上限、多版本共存时的实例上限交互、平台 Cookie 作用域 |

### v1 → v2（调研结论）

Node 运行时改为 `custom.debian12` + Nodejs24 层；`reservedConcurrency` 实测是实例数上限；Nginx 三处修正（`server_name` 加引号、resolve 返回 403、`upstream` 块）；泛域名证书替代 On-Demand；冷启动 1.2–1.6 s；费用约 0.257 元/小时。

## 1. 背景与决策

- 现状：游戏发布到 **腾讯云 CloudBase 云托管（TCBR）**，每个游戏一个服务 `g-<game_sid>`，上传 zip 后云端按 `Dockerfile` 构建镜像，耗时数分钟；有套餐底座 + 保活计费。
- 负载特征：多数游戏只被打开几分钟、以静态资源 + 少量 HTTP 为主；只有少数多人游戏使用 Socket.IO（WebSocket）。
- 决策：线上运行时改为 **阿里云函数计算 FC 3.0（cn-beijing）· 自定义运行时 + Nodejs24 公共层 + HTTP 触发器**。
  - 无请求/无连接时不计费；按实例活跃时长计费，WebSocket 断开即停。
  - 代码包直接引用同地域 OSS（平台 bucket 与 FC 同在北京），**无需云端构建镜像**，发布降到秒级。
- 约束：**没有阿里云备案域名** → FC 不绑自定义域名，由平台腾讯云北京服务器（Caddy + Nginx）**服务端反代** FC 默认域名 `*.cn-beijing.fcapp.run`。
  - 默认域名只额外强制 `Content-Disposition: attachment`，反代剥离即可正常渲染；WebSocket 透传实测 330 s 稳定。
  - 玩家域名 `<game_sid>.play.chatgqt.top`：`chatgqt.top` 已在腾讯云备案，DNS 解析托管在阿里云。
- 开发阶段：**不考虑历史数据与兼容**，CloudBase 上已发布的游戏直接废弃，改动可破坏性进行。
- 产品范围调整：**不提供删除游戏功能**，现有删除能力一并移除（见 5.5）。
- 不变部分：开发期沙盒预览（`/sandbox/<sbx_id>/`）、Agent 编码流程、游戏 PostgreSQL、OSS 归档。

## 2. 架构

### 2.1 现状

```mermaid
flowchart LR
  U["玩家浏览器"] -->|"https://xxx.tcloudbase.com"| TCBR["CloudBase 云托管 g-sid<br/>容器 :3000"]
  TCBR --> GDB[("游戏 PostgreSQL")]

  subgraph 发布流程
    API["平台 API DeployService"] -->|"npm run build + tar"| SBX["阿里云 Agent Sandbox"]
    API -->|"zip 归档"| OSS[("阿里云 OSS 北京")]
    API -->|"上传 zip"| TCB["TCB 构建服务<br/>云端 Dockerfile 构建镜像"]
    TCB --> TCBR
  end
```

### 2.2 目标

```mermaid
flowchart LR
  U["玩家浏览器"] -->|"https://sid.play.chatgqt.top"| CADDY["腾讯云北京 Caddy :443<br/>泛域名证书 *.play.chatgqt.top"]
  CADDY --> NGX["aigame-v6-web Nginx<br/>play server 块"]
  NGX -->|"auth_request: sid → games.runtime_host"| API["aigame-v6-api"]
  NGX -->|"HTTPS / WSS 透传"| VN["FC 函数 g-sid · 版本 vN<br/>触发器 v-N（当前版本）"]
  VOLD["版本 v1 … vN-1<br/>各自触发器，保留不删"]
  VN --> GDB[("游戏 PostgreSQL")]

  subgraph 发布流程
    API2["DeployService"] -->|"build + 迁移 + 打包"| SBX["Agent Sandbox"]
    API2 -->|"v{seq}.zip"| OSS[("OSS 北京")]
    API2 -->|"Update/Create 函数 → Publish 版本 → 建版本触发器"| VN
    API2 -->|"版本 URL 健康检查通过 → 更新 runtime_host"| API
  end
```

要点：

1. **一游戏一函数**：函数名 `g-<game_sid>`。
2. **一次发布 = 一个函数版本 + 一个版本触发器**：`PublishFunctionVersion` 得到 `versionId`，再建 HTTP 触发器 `v-<versionId>`（`qualifier=<versionId>`），拿到该版本固定的 `urlInternet`。版本不可变，URL 也不会变。
3. **上线 = 改数据库指针**：`games.runtime_host` 指向哪个版本的 URL，玩家就访问哪个版本。Nginx 解析缓存 10 s，最多 10 s 内全量切到新版本。
4. **旧版本全部保留**：旧版本和它的触发器不删，已有 WebSocket 连接继续留在旧版本，自然断开后结束；回滚 = 把指针改回旧版本 URL。
5. **不使用别名、不给 LATEST 建触发器**（调研实测 LATEST 入口会受实例上限调度影响出现 429）。

## 3. 关键设计

### 3.1 FC 函数配置

| 项 | 取值 | 说明 |
|---|---|---|
| 地域 | `cn-beijing` | 必须与 OSS bucket 同地域 |
| 运行时 | `custom.debian12` | 本身不含 Node |
| 层 | `acs:fc:cn-beijing:official:layers/Nodejs24/versions/2` | Node 24.22.1 |
| `handler` | `index.handler`（占位） | SDK 必填 |
| `customRuntimeConfig` | `command=["/opt/nodejs24/bin/node"]`、`args=["server/index.js"]`、`port=3000` | 启动不跑迁移（见 3.3） |
| 代码 | `code.ossBucketName` / `code.ossObjectName` | `ai-game-platform-v6/games/<game_id>/deployments/v<seq>.zip`；每次发布新 key，旧对象保留 |
| 规格 | `cpu=0.5`、`memorySize=1024`、`diskSize=512` | 512 MB 磁盘免费 |
| `instanceConcurrency` | 100（上限 200） | 单实例最多 100 个并发请求/WS |
| 实例上限 | `PutConcurrencyConfig.reservedConcurrency = FC_MAX_INSTANCES` | 值即函数最大实例数（实测语义），固定 1；严禁实现成 `instanceConcurrency=1` |
| `timeout` | 3600 s | 单条 WebSocket 最长 1 小时，客户端必须重连 |
| `internetAccess` | `true` | 访问公网游戏 PostgreSQL；出口 IP 动态 |
| `role` | 可选 `FC_ROLE_ARN` | 同地域 OSS 不传 role 也能读 |
| 环境变量 | `NODE_ENV=production`、`PORT=3000`、`PATH=/opt/nodejs24/bin:/usr/local/bin:/usr/local/sbin:/usr/bin:/sbin:/bin`、`PLAY_PROXY_TOKEN` | 随版本固化；DB 连接串已在源码中 |
| 触发器 | 每版本一个：名称 `v-<versionId>`，`qualifier=<versionId>`，`authType=anonymous`，方法 GET/POST/PUT/DELETE/PATCH/OPTIONS/HEAD | `triggerConfig` 必须是 JSON 字符串 |

> [!IMPORTANT]
> 实例在无请求/连接时会冻结，空闲后回收，内存状态丢失。实测全局 `setInterval` 会阻止冻结、导致持续计费，所以模板和 AI 生成的代码**不得常驻定时器**，服务端循环只在有连接时运行。需持久化的数据一律写 PostgreSQL。

### 3.2 代码包组成

```
dist/  public/  index.html  server/  shared/  db/  package.json  node_modules/（仅生产依赖）
```

- 实测约 2.6 MB zip / 9.3 MB 解压。
- ESM 不读 `NODE_PATH`，生产依赖必须打进 zip；Node 层只提供解释器。
- 沙盒镜像预装仅生产依赖到 `/opt/game-runtime/node_modules`（`npm ci --omit=dev`）；发布打包时工作区排除 `node_modules`、`.runtime`、`src/`、`scripts/`，再用 `tar -C /opt/game-runtime` 追加 `node_modules/`。参考 [build_fc3_zip.sh](./fc3-research-assets/build_fc3_zip.sh)。

### 3.3 数据库迁移前移到发布阶段

- 发布时在沙盒内 `npm run build` 后执行 `node db/migrate.js`，失败即发布失败；FC 只启动 `server/index.js`。
- 迁移须幂等。由于旧版本仍可能在运行，**迁移只做增量兼容变更**（加表/加列），不删改旧版本依赖的结构——写入提示词。
- 模板使用 `pg.Pool` 复用连接（实测冷连接约 70 ms、热连接 25–37 ms）。

### 3.4 访问入口与反代

#### 3.4.1 域名与证书（DNS 在阿里云）

- 阿里云云解析：`*.play` A 记录 → `43.140.218.98`。
- 证书：DNS-01 泛域名证书 `*.play.chatgqt.top`，不受 Let's Encrypt 同注册域 50 张/7 天限制。
  - 用 `xcaddy build --with github.com/caddy-dns/alidns` 编译 Caddy，替换服务器上的 Caddy 二进制（保留现有 systemd 服务与 Caddyfile）。
  - 新建阿里云 RAM 子账号，只授予云解析（`AliyunDNSFullAccess` 或按域名收敛的自定义策略），AccessKey 写入 Caddy 的 systemd 环境文件，不进仓库。

```caddyfile
*.play.chatgqt.top {
    tls {
        dns alidns {
            access_key_id     {env.ALIYUN_DNS_ACCESS_KEY_ID}
            access_key_secret {env.ALIYUN_DNS_ACCESS_KEY_SECRET}
        }
    }
    reverse_proxy 127.0.0.1:18080 {
        flush_interval -1
    }
}
```

（参数名以 `caddy-dns/alidns` 文档为准。）

#### 3.4.2 Nginx play server 块（已实测）

以 [nginx-play-research.conf](./fc3-research-assets/nginx-play-research.conf) 为基准合并进 [nginx.conf](file:///Volumes/ExternalStorageA/project/2026.12/ai-game-platform-v6/frontend/nginx.conf)：

```nginx
proxy_cache_path /var/cache/nginx/play_resolve keys_zone=play_resolve:1m max_size=10m inactive=10m;

upstream api_upstream {            # proxy_pass 带变量时公网 resolver 解析不了 Docker 服务名
    server api:8000;
    keepalive 16;
}

server {
    listen 80;
    server_name "~^(?<game_sid>[0-9a-f]{32})\.play\.chatgqt\.top$";   # 必须加双引号

    resolver 223.5.5.5 119.29.29.29 valid=30s ipv6=off;
    client_max_body_size 10m;

    location = /__resolve {
        internal;
        proxy_pass http://api_upstream/api/internal/play/resolve?sid=$game_sid;
        proxy_pass_request_body off;
        proxy_set_header Content-Length "";
        proxy_cache play_resolve;
        proxy_cache_key $game_sid;
        proxy_cache_valid 200 10s;       # 发布后最多 10s 全量切换
        proxy_cache_valid 403 5s;
    }

    location / {
        auth_request /__resolve;
        auth_request_set $fc_host $upstream_http_x_fc_host;

        proxy_pass https://$fc_host;
        proxy_ssl_server_name on;
        proxy_ssl_name $fc_host;
        proxy_http_version 1.1;
        proxy_set_header Host $fc_host;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $connection_upgrade;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Play-Token "${PLAY_PROXY_TOKEN}";   # nginx 镜像 envsubst 模板注入
        proxy_buffering off;
        proxy_read_timeout 3600s;
        proxy_send_timeout 3600s;
        proxy_hide_header Content-Disposition;
        add_header Content-Disposition inline always;
    }

    error_page 401 403 = @not_found;
    location @not_found { return 404 "游戏不存在或未发布"; }
}
```

- `GET /api/internal/play/resolve?sid=`：查 `games.runtime_host`，存在返回 200 + `X-Fc-Host`；**不存在返回 403**（`auth_request` 只认 401/403，404 会变 500）。
- 主站 server 块对 `/api/internal/` `deny all`。
- `PLAY_PROXY_TOKEN` 用 `nginx:1.27` 镜像 `/etc/nginx/templates/*.template` 注入；Nginx 自带变量不要写成 `${...}` 形式，避免被 envsubst 替换。

### 3.5 多人游戏（Socket.IO）与多版本共存

- 当前版本内：`instanceConcurrency=100`，同一游戏的连接共享一个实例的内存房间状态；超限新握手 429（不排队）。
- **发布切换期**：老玩家仍连在旧版本、新玩家进入新版本，两个版本的房间状态天然隔离（属预期行为，不做跨版本同步）。
- 客户端约束：单机游戏不在加载时调用 `io()`；联机用 `io({ transports: ["websocket"] })`；断线（超时 1 h、实例回收、429）指数退避重连，重连后从服务端/数据库恢复状态。
- 以上写入 [prompts.py](file:///Volumes/ExternalStorageA/project/2026.12/ai-game-platform-v6/backend/app/agent/prompts.py) 与模板 [README.md](file:///Volumes/ExternalStorageA/project/2026.12/ai-game-platform-v6/sandbox/game-template/README.md)，模板客户端提供封装好的连接工具。

### 3.6 安全

- 匿名触发器的 `fcapp.run` URL 可被直连（包括所有旧版本）；FC 无 IP 白名单，`disableURLInternet` 会连带屏蔽跨云 Nginx。
- 应用层校验：模板 [index.js](file:///Volumes/ExternalStorageA/project/2026.12/ai-game-platform-v6/sandbox/game-template/server/index.js) 在生产环境且设置了 `PLAY_PROXY_TOKEN` 时校验 `X-Play-Token`（HTTP 与 Socket.IO 握手），不匹配返回 403；平台健康检查同样带该头。
- 子域名隔离：游戏 JS 与平台不同源。
- FC 使用独立 RAM 子账号，最小权限：FC 函数/版本/触发器/并发配置的创建与更新（**不需要删除权限**）+ 目标 OSS 前缀 `oss:GetObject` 与 bucket 级 `ListObjects`。

## 4. 发布流程

```mermaid
sequenceDiagram
  participant A as Agent / 前端
  participant D as DeployService
  participant S as Agent Sandbox
  participant O as OSS 北京
  participant F as FC 3.0
  participant P as 平台 DB

  A->>D: trigger_deploy(game_id)
  D->>S: npm run build
  D->>S: node db/migrate.js
  D->>S: tar 工作区（排除 src/scripts）+ /opt/game-runtime/node_modules
  S-->>D: tar.gz → zip
  D->>O: put v{seq}.zip
  D->>F: GetFunction g-sid
  alt FunctionNotFound
    D->>F: CreateFunction（OSS 代码 + 层 + 配置）
    D->>F: PutConcurrencyConfig reservedConcurrency=FC_MAX_INSTANCES
  else 已存在
    D->>F: UpdateFunction（新 OSS key）
  end
  D->>F: PublishFunctionVersion → versionId
  D->>F: CreateTrigger v-{versionId}（qualifier=versionId）→ urlInternet
  D->>F: 轮询 GET {urlInternet}/api/health（带 X-Play-Token）直到 200
  D->>P: deployments: DEPLOYED, fc_version, runtime_host
  D->>P: games: runtime_host, public_url
```

细则：

1. **不依赖 `state`/`lastUpdateStatus`**（ZIP 更新场景为 null），只看健康检查（间隔 1 s，超时 60 s）。
2. **失败语义**：在改 `games.runtime_host` 之前任一步失败 → 部署 `FAILED`，线上不受影响。已发布的版本和触发器留着不删（失败版本不会被任何指针引用）。
3. **API 重试**：`ConcurrentUpdateError`(409)、429、5xx 指数退避（0.2/0.5/1/2/4 s，最多 5 次）；建触发器遇到「触发器已存在」（重试场景，错误码以实际返回为准）时改为 `GetTrigger` 取 URL。
4. **平台级限流**：FC 管理 API 调用经进程内信号量（`FC_API_CONCURRENCY`）限制；单游戏仍由现有 PG 咨询锁串行。
5. **回滚（可选）**：`POST /games/{id}/deployments/{dep_id}/activate` → 校验该部署 `DEPLOYED` → 把 `games.runtime_host` 改为该部署的 `runtime_host`。纯数据库操作，不调 FC。

## 5. 代码改造清单（实施时参照，本次不实施）

### 5.1 后端

| 文件 | 改动 |
|---|---|
| `backend/app/infra/fc.py`（新增） | `FcClient`：`alibabacloud_fc20230330>=4.8.5`，同步 SDK 经 `asyncio.to_thread`；endpoint 可配（默认 `fcv3.cn-beijing.aliyuncs.com`）。方法只有一个主入口 `publish_version(game_id, oss_key) -> FcVersion(version_id, url)`：Get→Create/Update→（首次）PutConcurrencyConfig→PublishFunctionVersion→CreateTrigger→返回 URL。参考 [fc3_sdk_example.py](./fc3-research-assets/fc3_sdk_example.py)（`GetFunction` 第二参数传 `GetFunctionRequest()`、`triggerConfig` 用 `json.dumps`、`handler` 必填） |
| [cloudbase.py](file:///Volumes/ExternalStorageA/project/2026.12/ai-game-platform-v6/backend/app/infra/cloudbase.py) | 删除 |
| [deploy_service.py](file:///Volumes/ExternalStorageA/project/2026.12/ai-game-platform-v6/backend/app/services/deploy_service.py) | `CloudBaseClient` → `FcClient`；`_build_and_export_zip` 增加迁移与生产依赖打包；`_run_deploy`：上传 OSS → `publish_version` → 健康检查（带 token）→ 写库。健康检查放在 service 层，与 FC SDK 解耦；可选 `activate_deployment` |
| [sandbox_cmds.py](file:///Volumes/ExternalStorageA/project/2026.12/ai-game-platform-v6/backend/app/infra/sandbox_cmds.py) | 新增 `build_migrate_cmd`、`build_pack_deploy_tar_cmd` |
| `backend/app/api/play_internal.py`（新增） | `GET /api/internal/play/resolve?sid=`：200 + `X-Fc-Host` / 403 |
| [deployments.py](file:///Volumes/ExternalStorageA/project/2026.12/ai-game-platform-v6/backend/app/api/deployments.py) | tag 改为「游戏发布」；可选 `activate` 接口 |
| [config.py](file:///Volumes/ExternalStorageA/project/2026.12/ai-game-platform-v6/backend/app/config.py) | 删除 Tencent/TCB 配置；新增 5.4 配置 |
| [lifespan.py](file:///Volumes/ExternalStorageA/project/2026.12/ai-game-platform-v6/backend/app/lifespan.py) | 实例化 `FcClient` 注入 `DeployService` |
| [exceptions.py](file:///Volumes/ExternalStorageA/project/2026.12/ai-game-platform-v6/backend/app/exceptions.py) | `CloudBaseError` → `RuntimeDeployError` |
| `backend/app/agent/tools/deploy_cloudbase.py` | 改为 `deploy_game.py` / 工具 `deploy_game`，同步 [runtime.py](file:///Volumes/ExternalStorageA/project/2026.12/ai-game-platform-v6/backend/app/agent/runtime.py) |
| [prompts.py](file:///Volumes/ExternalStorageA/project/2026.12/ai-game-platform-v6/backend/app/agent/prompts.py) | 去掉 CloudBase；补充：不得常驻定时器、状态落库、按需联机与重连、迁移只做增量兼容变更 |
| 模型 + Alembic | `games.runtime_host TEXT NULL`；`deployments.fc_version TEXT NULL`、`deployments.runtime_host TEXT NULL` |
| [pyproject.toml](file:///Volumes/ExternalStorageA/project/2026.12/ai-game-platform-v6/backend/pyproject.toml) | 移除 `tencentcloud-sdk-python-*`，新增 `alibabacloud_fc20230330>=4.8.5` |
| 测试 | 替换 CloudBase 用例；`FcClient` mock：首次创建、更新、触发器已存在重试、健康检查失败不改指针、activate 切换 |

### 5.2 沙盒与游戏模板

| 文件 | 改动 |
|---|---|
| `sandbox/Dockerfile` | 新增 `/opt/game-runtime`：拷贝模板 `package.json`/`package-lock.json` 后 `npm ci --omit=dev` |
| `sandbox/game-template/Dockerfile` | 删除 |
| [index.js](file:///Volumes/ExternalStorageA/project/2026.12/ai-game-platform-v6/sandbox/game-template/server/index.js) | 生产环境 `X-Play-Token` 校验中间件（Express + Socket.IO `allowRequest`）；`/api/health` 保持 `{ ok: true }` |
| `sandbox/game-template/db/` | 共享 `pg.Pool` |
| `sandbox/game-template/src/` | 联机连接工具（按需 `io({transports:["websocket"]})` + 退避重连） |
| [README.md](file:///Volumes/ExternalStorageA/project/2026.12/ai-game-platform-v6/sandbox/game-template/README.md) | CloudBase → FC 3.0；运行约束 |

### 5.3 前端与网关

| 位置 | 改动 |
|---|---|
| [nginx.conf](file:///Volumes/ExternalStorageA/project/2026.12/ai-game-platform-v6/frontend/nginx.conf) | 改为 envsubst 模板；新增 `upstream api_upstream`、play server 块；主站 `deny` `/api/internal/` |
| `docker-compose.prod.yml` | web 服务增加 `PLAY_PROXY_TOKEN` 环境变量和 nginx cache 目录 |
| 服务器 Caddy | 换成带 `caddy-dns/alidns` 的 Caddy，新增 `*.play.chatgqt.top` 站点；DNS AccessKey 放 systemd 环境文件；在 AGENTS.md 记录 |
| 阿里云云解析 | `*.play` → `43.140.218.98` |
| 前端组件（`DeployDrawer.tsx` 等） | 文案去掉 CloudBase；可选在发布记录中加「设为当前版本」按钮（对应 activate） |

### 5.4 配置项

新增（`.env.example`、服务器 `.env`、GitHub Secret `PROD_ENV_FILE` 三处同步）：

```dotenv
# FC 3.0 游戏运行时
FC_REGION=cn-beijing
FC_ENDPOINT=fcv3.cn-beijing.aliyuncs.com
FC_ACCESS_KEY_ID=CHANGE_ME
FC_ACCESS_KEY_SECRET=CHANGE_ME
FC_ROLE_ARN=                      # 可选
FC_FUNCTION_PREFIX=g-
FC_RUNTIME=custom.debian12
FC_NODE_LAYER=acs:fc:cn-beijing:official:layers/Nodejs24/versions/2
FC_NODE_BIN=/opt/nodejs24/bin/node
FC_CPU=0.5
FC_MEMORY_MB=1024
FC_DISK_MB=512
FC_INSTANCE_CONCURRENCY=100       # -> instanceConcurrency（单实例并发）
FC_MAX_INSTANCES=1                # -> reservedConcurrency（函数实例上限）
FC_TIMEOUT_SECONDS=3600
FC_API_CONCURRENCY=5
FC_HEALTHCHECK_TIMEOUT_SECONDS=60
PLAY_DOMAIN=play.chatgqt.top
PLAY_PROXY_TOKEN=CHANGE_ME
```

删除：`TENCENT_SECRET_ID`、`TENCENT_SECRET_KEY`、`TCB_ENV_ID`、`TCB_REGION`。

服务器侧（属于 Caddy，不进 `.env`）：`ALIYUN_DNS_ACCESS_KEY_ID`、`ALIYUN_DNS_ACCESS_KEY_SECRET`。

> [!WARNING]
> 修改服务器 `.env` 后必须同步更新 GitHub Secret `PROD_ENV_FILE`，否则下次 CD 会被覆盖。

### 5.5 移除删除游戏功能

| 位置 | 改动 |
|---|---|
| [games.py](file:///Volumes/ExternalStorageA/project/2026.12/ai-game-platform-v6/backend/app/api/games.py#L62-L67) | 删除 `DELETE /games/{game_id}` 路由 |
| [game_service.py](file:///Volumes/ExternalStorageA/project/2026.12/ai-game-platform-v6/backend/app/services/game_service.py#L91-L97) | 删除 `delete_game` |
| [sandbox_manager.py](file:///Volumes/ExternalStorageA/project/2026.12/ai-game-platform-v6/backend/app/services/sandbox_manager.py#L281) | `cleanup_game` 若无其他调用方则一并删除 |
| [games.ts](file:///Volumes/ExternalStorageA/project/2026.12/ai-game-platform-v6/frontend/src/api/games.ts#L13) | 删除 `remove` |
| [GamesPage.tsx](file:///Volumes/ExternalStorageA/project/2026.12/ai-game-platform-v6/frontend/src/pages/GamesPage.tsx) | 删除「删除作品」按钮、`pendingDelete` 状态、确认弹窗与 `handleConfirmDelete` |
| [test_refactor_architecture.py](file:///Volumes/ExternalStorageA/project/2026.12/ai-game-platform-v6/backend/tests/test_refactor_architecture.py#L449) | 删除对应用例 |

## 6. 实施步骤

1. ~~预研~~：已完成。
2. **基础设施**：FC RAM 子账号与策略；阿里云 DNS RAM 子账号；`*.play` 解析；Caddy 编译 alidns 插件 + 泛域名证书。
3. **沙盒**：镜像预装 `/opt/game-runtime/node_modules`；模板 Token 校验、pg 连接池、联机工具、README。
4. **后端**：`FcClient`、`DeployService`、resolve 接口、Alembic、配置与依赖替换、提示词、移除删除游戏、测试。
5. **前端与网关**：移除删除游戏 UI；Nginx 模板化 + play server 块；compose 环境变量。
6. **联调**：新建游戏 → 发布 → 子域名访问 → 联机 → 再次发布（新玩家进入新版本）→ activate 回滚。
7. **下线 CloudBase**：删代码与依赖，释放 CloudBase 环境，删除腾讯云 TCB 密钥。

## 7. 风险与应对

| 风险 | 应对 |
|---|---|
| 冷启动约 1.2–1.6 s | 包小、启动不迁移；热门游戏可配最小实例（常驻计费，默认不开） |
| 单函数版本数、账号函数数官方未公开 | 联调和运行期观察；遇到上限提工单 |
| 旧版本长期可直连 | 旧版本无连接时不计费；`X-Play-Token` 阻止绕过平台访问 |
| 迁移破坏旧版本 | 提示词约束只做增量兼容迁移 |
| 内存状态丢失 / 常驻定时器持续计费 | 提示词 + 模板约束 |
| 单实例承载上限（100–200 并发） | 超限 429 客户端退避；确有需要再引入 Redis 适配器 |
| 跨云反代延迟与双份出流量 | 同城几毫秒；静态资源变大后可迁 OSS/CDN |
| FC 管理 API 限流未公开 | 平台级信号量 + 指数退避 |
| 不能删除游戏 → FC 函数与 OSS 包只增不减 | 无请求时 FC 不计费，OSS 存储成本极低；如需清理另做运维脚本 |

## 8. 费用预期（0.5 vCPU / 1 GB）

- 活跃每秒 0.65 CU × 0.00011 元/CU ≈ **0.257 元/小时**；15 秒 WebSocket 约 0.00107 元；无请求/连接不计费（多个旧版本空闲同样不计费）；不足 0.01 元/小时按 0.01 元计。
- 免费额度：新用户每月 15 万 CU、连续 3 个月；CDT 中国内地公网出流量每月 20 GB。
- 对比 CloudBase：个人版套餐约 39.9 元/月起 + 保活计费。
- 结论：当前负载下 FC 3.0 明显更省，前提是单机游戏不建立空闲 WebSocket、服务端不常驻定时器。
