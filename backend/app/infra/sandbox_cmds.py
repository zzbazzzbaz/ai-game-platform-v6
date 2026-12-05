from __future__ import annotations

import shlex

SANDBOX_START_DEV_SCRIPT = "/opt/sandbox/start-dev.sh"
SANDBOX_PREPARE_WORKSPACE_SCRIPT = "/opt/sandbox/prepare-workspace.sh"
SANDBOX_SNAPSHOT_TAR_TMP = "/tmp/workspace-snapshot.tar.gz"
SANDBOX_DEPLOY_TAR_TMP = "/tmp/deploy-src.tar.gz"
SANDBOX_BUILD_CMD = "npm run build"
SANDBOX_MIGRATE_CMD = "npm run db:migrate"
SANDBOX_DEPLOY_STAGE_TMP = "/tmp/aigame-deploy-stage"
SANDBOX_RUNTIME_NODE_MODULES = "/opt/game-runtime/node_modules"
SANDBOX_PROD_DEPS_CACHE_TMP = "/tmp/aigame-prod-deps"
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
SANDBOX_DEPLOY_EXCLUDES = (
    "node_modules",
    ".runtime",
    "src",
    "scripts",
    ".git",
    ".env",
    ".cache",
    "__pycache__",
    ".pydantic-ai-harness",
)
SANDBOX_CURL_RETRY_COUNT = 3
SANDBOX_START_DEV_TIMEOUT_SECONDS = 45.0
SANDBOX_RESTORE_TIMEOUT_SECONDS = 120.0
SANDBOX_PREPARE_TIMEOUT_SECONDS = 60.0
SANDBOX_SNAPSHOT_UPLOAD_TIMEOUT_SECONDS = 120.0
SANDBOX_DEPLOY_BUILD_TIMEOUT_SECONDS = 180.0
SANDBOX_DEPLOY_MIGRATE_TIMEOUT_SECONDS = 60.0
SANDBOX_EXPORT_TAR_TIMEOUT_SECONDS = 60.0

_TAR_EXCLUDES = " ".join(f"--exclude={shlex.quote('./' + name)}" for name in SANDBOX_ARCHIVE_EXCLUDES)
_DEPLOY_TAR_EXCLUDES = " ".join(
    f"--exclude={shlex.quote('./' + name)}" for name in SANDBOX_DEPLOY_EXCLUDES
)


def build_pack_tar_cmd(tar_path: str, work_dir: str) -> str:
    return f"tar -czf {shlex.quote(tar_path)} -C {shlex.quote(work_dir)} {_TAR_EXCLUDES} ."


def build_pack_deploy_tar_cmd(tar_path: str, work_dir: str) -> str:
    q_stage = shlex.quote(SANDBOX_DEPLOY_STAGE_TMP)
    q_work = shlex.quote(work_dir)
    q_tar = shlex.quote(tar_path)
    q_runtime_nm = shlex.quote(SANDBOX_RUNTIME_NODE_MODULES)
    q_cache = shlex.quote(SANDBOX_PROD_DEPS_CACHE_TMP)
    return (
        f"rm -rf {q_stage} && mkdir -p {q_stage} && "
        f"tar -C {q_work} {_DEPLOY_TAR_EXCLUDES} -cf - . | tar -xf - -C {q_stage} && "
        f"if [ -d {q_runtime_nm} ]; then "
        f"cp -a {q_runtime_nm} {q_stage}/node_modules; "
        f"else "
        f"if [ ! -d {q_cache}/node_modules ]; then "
        f"mkdir -p {q_cache} && cp {q_work}/package.json {q_work}/package-lock.json {q_cache}/ && "
        f"(cd {q_cache} && npm ci --omit=dev --no-audit --no-fund); "
        f"fi && cp -a {q_cache}/node_modules {q_stage}/node_modules; "
        f"fi && "
        f"tar -czf {q_tar} -C {q_stage} . && "
        f"rm -rf {q_stage}"
    )


def build_rm_f_cmd(path: str) -> str:
    return f"rm -f {shlex.quote(path)}"


def build_npm_build_cmd(work_dir: str) -> str:
    return f"cd {shlex.quote(work_dir)} && {SANDBOX_BUILD_CMD}"


def build_db_migrate_cmd(work_dir: str) -> str:
    return f"cd {shlex.quote(work_dir)} && {SANDBOX_MIGRATE_CMD}"


def build_restore_cmd(presigned_get_url: str, work_dir: str) -> str:
    quoted_dir = shlex.quote(work_dir)
    quoted_tar = shlex.quote(SANDBOX_SNAPSHOT_TAR_TMP)
    return (
        f"curl -fsSL --retry {SANDBOX_CURL_RETRY_COUNT} {shlex.quote(presigned_get_url)} "
        f"-o {quoted_tar} && "
        f"rm -rf {quoted_dir} && mkdir -p {quoted_dir} && "
        f"tar -xzf {quoted_tar} -C {quoted_dir} && "
        f"rm -f {quoted_tar} && "
        f"{SANDBOX_PREPARE_WORKSPACE_SCRIPT}"
    )


def build_backup_put_cmd(presigned_put_url: str, work_dir: str) -> str:
    quoted_tar = shlex.quote(SANDBOX_SNAPSHOT_TAR_TMP)
    return (
        f"{build_pack_tar_cmd(SANDBOX_SNAPSHOT_TAR_TMP, work_dir)} && "
        f"curl -fsS --retry {SANDBOX_CURL_RETRY_COUNT} -X PUT -T {quoted_tar} "
        f"{shlex.quote(presigned_put_url)} && "
        f"{build_rm_f_cmd(SANDBOX_SNAPSHOT_TAR_TMP)}"
    )
