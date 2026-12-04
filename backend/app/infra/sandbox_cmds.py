from __future__ import annotations

import shlex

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
SANDBOX_CURL_RETRY_COUNT = 3
SANDBOX_START_DEV_TIMEOUT_SECONDS = 45.0
SANDBOX_RESTORE_TIMEOUT_SECONDS = 120.0
SANDBOX_PREPARE_TIMEOUT_SECONDS = 60.0
SANDBOX_SNAPSHOT_UPLOAD_TIMEOUT_SECONDS = 120.0
SANDBOX_DEPLOY_BUILD_TIMEOUT_SECONDS = 180.0
SANDBOX_EXPORT_TAR_TIMEOUT_SECONDS = 60.0

_TAR_EXCLUDES = " ".join(f"--exclude={shlex.quote('./' + name)}" for name in SANDBOX_ARCHIVE_EXCLUDES)


def build_pack_tar_cmd(tar_path: str, work_dir: str) -> str:
    """生成将工作区打包为 tar.gz（排除运行缓存与依赖目录）的命令。"""
    return f"tar -czf {shlex.quote(tar_path)} -C {shlex.quote(work_dir)} {_TAR_EXCLUDES} ."


def build_rm_f_cmd(path: str) -> str:
    """生成强制删除指定临时文件的命令。"""
    return f"rm -f {shlex.quote(path)}"


def build_npm_build_cmd(work_dir: str) -> str:
    """生成在工作区根目录执行前端/工程构建校验的命令。"""
    return f"cd {shlex.quote(work_dir)} && {SANDBOX_BUILD_CMD}"


def build_restore_cmd(presigned_get_url: str, work_dir: str) -> str:
    """生成从预签名 URL 下载快照并恢复工作区环境的命令。"""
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
    """生成打包工作区并 PUT 上传至预签名 URL 的命令。"""
    quoted_tar = shlex.quote(SANDBOX_SNAPSHOT_TAR_TMP)
    return (
        f"{build_pack_tar_cmd(SANDBOX_SNAPSHOT_TAR_TMP, work_dir)} && "
        f"curl -fsS --retry {SANDBOX_CURL_RETRY_COUNT} -X PUT -T {quoted_tar} "
        f"{shlex.quote(presigned_put_url)} && "
        f"{build_rm_f_cmd(SANDBOX_SNAPSHOT_TAR_TMP)}"
    )
