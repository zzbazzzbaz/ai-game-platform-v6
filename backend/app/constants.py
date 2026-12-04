from __future__ import annotations

import re
from enum import StrEnum
from typing import Literal

# ---------- 应用元信息与路由 ----------

APP_TITLE = "AI Game Platform V6"
APP_VERSION = "0.1.0"
APP_TAG = "ai-game-platform-v6"
API_PREFIX = "/api"
HEALTH_PATH = "/api/health"
LOG_FORMAT = "%(asctime)s %(levelname)s [%(name)s] %(message)s"


# ---------- 领域枚举 ----------


class DeploymentStatus(StrEnum):
    DEPLOYING = "deploying"
    DEPLOYED = "deployed"
    FAILED = "failed"


# ---------- 认证与 Cookie ----------

USERNAME_MIN_LENGTH = 2
USERNAME_MAX_LENGTH = 64
PASSWORD_MIN_LENGTH = 4
PASSWORD_MAX_LENGTH = 128
SESSION_COOKIE_PATH = "/"
SESSION_COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "lax"


# ---------- 游戏、会话与部署业务规则 ----------

GAME_NAME_MIN_LENGTH = 1
GAME_NAME_MAX_LENGTH = 100
CONVERSATION_TITLE_MIN_LENGTH = 1
CONVERSATION_TITLE_MAX_LENGTH = 100
INITIAL_CONVERSATION_TITLE = "初始会话"
NEW_CONVERSATION_TITLE = "新会话"
UNTITLED_CONVERSATION_TITLES = frozenset({INITIAL_CONVERSATION_TITLE, NEW_CONVERSATION_TITLE})
AUTO_CONVERSATION_TITLE_MAX_LENGTH = 32
MIN_CONVERSATIONS_PER_GAME = 1
VERCEL_AI_SDK_VERSION = 6
DEPLOYMENT_STATUS_MAX_LENGTH = 32
DEPLOYMENT_ERROR_MAX_LENGTH = 2000
INTERRUPTED_DEPLOYMENT_ERROR = "服务重启导致进行中的部署中断，请重新发起部署"


# ---------- Agent 运行时 ----------

SUPPORTED_LLM_PROVIDER = "deepseek"
DOCKER_SKILLS_DIR = "/app/skills"
WORKSPACE_PROVIDER_E2B = "e2b"
AGENT_RENEW_THROTTLE_SECONDS = 30.0
AGENT_RUN_LEASE_TTL_SECONDS = 60
AGENT_RUN_HEARTBEAT_INTERVAL_SECONDS = 5.0
SANDBOX_BUILD_CHECK_TIMEOUT_SECONDS = 120.0
ENV_KEY_DATABASE_URL = "DATABASE_URL"


# ---------- 沙盒生命周期与打包 ----------

SANDBOX_START_DEV_SCRIPT = "/opt/sandbox/start-dev.sh"
SANDBOX_PREPARE_WORKSPACE_SCRIPT = "/opt/sandbox/prepare-workspace.sh"
SANDBOX_SNAPSHOT_TAR_TMP = "/tmp/workspace-snapshot.tar.gz"
SANDBOX_DEPLOY_TAR_TMP = "/tmp/deploy-src.tar.gz"
SANDBOX_BUILD_CMD = "npm run build"
SANDBOX_ARCHIVE_EXCLUDES = (
    "node_modules",
    ".runtime",
    "dist",
    ".git",
    ".env",
    ".cache",
    "__pycache__",
    ".pydantic-ai-harness",
)
SANDBOX_CMD_DEFAULT_TIMEOUT_SECONDS = 120.0
SANDBOX_CMD_ERR_TAIL_CHARS = 1500
SANDBOX_START_DEV_TIMEOUT_SECONDS = 45.0
SANDBOX_RESTORE_TIMEOUT_SECONDS = 120.0
SANDBOX_PREPARE_TIMEOUT_SECONDS = 60.0
SANDBOX_INJECT_ENV_TIMEOUT_SECONDS = 15.0
SANDBOX_DEPLOY_BUILD_TIMEOUT_SECONDS = 180.0
SANDBOX_EXPORT_TAR_TIMEOUT_SECONDS = 60.0
SANDBOX_CURL_RETRY_COUNT = 3
SANDBOX_SWEEP_JOB_ID = "sandbox_expired_sweep"
SANDBOX_SWEEP_ADVISORY_LOCK_KEY = 6000462849283786053
SANDBOX_GAME_LOCK_DIGEST_KEY = b"aigame-v6-sbx-game"


# ---------- 沙盒同源预览代理 ----------

SANDBOX_ID_PATTERN = re.compile(r"^sbx-[a-zA-Z0-9-]+$")
SANDBOX_DEV_RELOAD_PATH = "__dev/reload"
SANDBOX_PROXY_TIMEOUT_SECONDS = 30.0
SANDBOX_PROXY_STRIP_REQ_HEADERS = frozenset(
    {"host", "content-length", "accept-encoding", "connection"}
)
SANDBOX_PROXY_STRIP_RESP_HEADERS = frozenset(
    {
        "content-disposition",
        "content-security-policy",
        "content-encoding",
        "content-length",
        "transfer-encoding",
        "connection",
    }
)
SANDBOX_PROXY_SHIM_MARKER = "data-sbx-shim"
# 为旧模板快照动态注入路径重写垫片，兼容任意根路径请求
SANDBOX_PROXY_SHIM_SCRIPT = """<script data-sbx-shim>
(() => {
  const m = location.pathname.match(/^(\\/sandbox\\/sbx-[^/]+)/);
  if (!m) return;
  const prefix = m[1];
  const fix = (u) => {
    if (typeof u !== "string") return u;
    if (u.startsWith("/") && !u.startsWith("//") && !u.startsWith(prefix + "/")) {
      return prefix + u;
    }
    return u;
  };
  const origFetch = window.fetch.bind(window);
  window.fetch = (input, init) => {
    if (typeof input === "string") return origFetch(fix(input), init);
    if (input instanceof URL && input.origin === location.origin) {
      return origFetch(fix(input.pathname) + input.search + input.hash, init);
    }
    return origFetch(input, init);
  };
  const origOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url, ...rest) {
    return origOpen.call(this, method, typeof url === "string" ? fix(url) : url, ...rest);
  };
  if (window.EventSource) {
    const OrigES = window.EventSource;
    window.EventSource = class extends OrigES {
      constructor(url, cfg) { super(typeof url === "string" ? fix(url) : url, cfg); }
    };
  }
  const OrigWS = window.WebSocket;
  window.WebSocket = class extends OrigWS {
    constructor(url, protocols) {
      let next = url;
      try {
        const parsed = new URL(String(url), location.href);
        if (parsed.origin === location.origin && !parsed.pathname.startsWith(prefix + "/")) {
          parsed.pathname = prefix + parsed.pathname;
          next = parsed.toString();
        }
      } catch {}
      if (protocols === undefined) super(next);
      else super(next, protocols);
    }
  };
})();
</script>"""


# ---------- 云基础设施（OSS / Game PG / CloudBase） ----------

OSS_SNAPSHOT_TS_FORMAT = "%Y%m%dT%H%M%SZ"
OSS_PRESIGN_EXPIRES_SECONDS = 900
OSS_DELETE_BATCH_SIZE = 1000

GAME_PG_DB_PREFIX = "game_"
GAME_PG_ROLE_SUFFIX = "_rw"
GAME_PG_CONNECT_TIMEOUT_SECONDS = 15

TCB_API_ENDPOINT = "tcb.tencentcloudapi.com"
TCBR_API_ENDPOINT = "tcbr.tencentcloudapi.com"
CLOUDBASE_SERVER_PREFIX = "g-"
CLOUDBASE_CONTAINER_PORT = 3000
CLOUDBASE_UPLOAD_TIMEOUT_SECONDS = 300.0
CLOUDBASE_SUBMIT_MAX_ATTEMPTS = 12
CLOUDBASE_SUBMIT_RETRY_INTERVAL_SECONDS = 20
CLOUDBASE_POLL_TIMEOUT_SECONDS = 900
CLOUDBASE_POLL_INTERVAL_SECONDS = 10
CLOUDBASE_FAILED_RECORD_STATUSES = frozenset({"fail", "failed", "error", "build_fail"})
CLOUDBASE_ONLINE_SERVER_STATUSES = frozenset({"", "running", "normal", "online"})
CLOUDBASE_READY_RECORD_STATUS = "normal"
CLOUDBASE_HEALTH_CHECK_PATH = "/api/health"
CLOUDBASE_HEALTH_CHECK_TIMEOUT_SECONDS = 20.0
CLOUDBASE_HEALTH_CHECK_MAX_ATTEMPTS = 40
CLOUDBASE_HEALTH_CHECK_INTERVAL_SECONDS = 5
