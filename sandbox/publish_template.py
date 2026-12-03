#!/usr/bin/env python3
"""构建并发布阿里云北京区 Agent Sandbox Lite 模板（本地与 GitHub Actions 共用）。"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import tarfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import oss2

SANDBOX_DIR = Path(__file__).resolve().parent
BUILD_DIR = SANDBOX_DIR.parent / ".build-template"

REGION = os.environ.get("ALIYUN_REGION", "cn-beijing")
TEAM_ID = os.environ["FCSANDBOX_TEAM_ID"]
BASE_IMAGE = f"fc-e2b-registry.{REGION}.cr.aliyuncs.com/runtime-v2/base:v0.0.53"

OSS_ENDPOINT = os.environ.get("OSS_ENDPOINT", f"https://oss-{REGION}.aliyuncs.com")
OSS_BUCKET = os.environ["OSS_BUCKET"]
OSS_AK = os.environ["OSS_ACCESS_KEY_ID"]
OSS_SK = os.environ["OSS_ACCESS_KEY_SECRET"]
OSS_PREFIX = os.environ.get("OSS_PREFIX", "ai-game-platform-v6").strip("/")


def _tar_dir(src: Path, dest: Path, excludes: set[str]) -> Path:
    with tarfile.open(dest, "w:gz") as archive:
        for child in src.iterdir():
            if child.name in excludes or child.name.startswith("._"):
                continue
            archive.add(child, arcname=child.name)
    return dest


def _tar_scripts(dest: Path) -> Path:
    with tarfile.open(dest, "w:gz") as archive:
        for script in ("prepare-workspace.sh", "start-dev.sh"):
            archive.add(SANDBOX_DIR / script, arcname=script)
    return dest


def _upload_assets(prefix: str, files: dict[str, Path]) -> dict[str, str]:
    auth = oss2.Auth(OSS_AK, OSS_SK)
    bucket = oss2.Bucket(auth, OSS_ENDPOINT, OSS_BUCKET)
    urls: dict[str, str] = {}
    for key_alias, local_path in files.items():
        obj_key = f"{prefix}/{local_path.name}"
        bucket.put_object_from_file(obj_key, str(local_path))
        urls[key_alias] = bucket.sign_url("GET", obj_key, 1800, slash_safe=True)
    return urls


def _aliyun_fcsandbox(*args: str) -> dict[str, Any]:
    cmd = ["aliyun", "fcsandbox", *args, "--region", REGION, "--version", "2026-05-09", "--force"]
    if os.environ.get("ALIYUN_ACCESS_KEY_ID") and os.environ.get("ALIYUN_ACCESS_KEY_SECRET"):
        cmd.extend([
            "--mode", "AK",
            "--access-key-id", os.environ["ALIYUN_ACCESS_KEY_ID"],
            "--access-key-secret", os.environ["ALIYUN_ACCESS_KEY_SECRET"],
        ])
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise SystemExit(f"aliyun fcsandbox 失败: {res.stdout}\n{res.stderr}")
    return json.loads(res.stdout)


def _build_steps(urls: dict[str, str]) -> list[dict[str, Any]]:
    game = shlex.quote(urls["game"])
    skills = shlex.quote(urls["skills"])
    scripts = shlex.quote(urls["scripts"])
    return [
        {
            "type": "RUN",
            "args": [
                "sudo apt-get update && "
                "sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "
                "ca-certificates curl git less procps psmisc tar unzip xz-utils && "
                "sudo rm -rf /var/lib/apt/lists/*"
            ],
        },
        {
            "type": "RUN",
            "args": [
                "sudo mkdir -p /opt/game-template /opt/skills /opt/sandbox /home/user/workspace && "
                "sudo chown -R user:user /opt/game-template /opt/skills /opt/sandbox /home/user/workspace && "
                f"curl -fsSL {game} -o /tmp/game-template.tar.gz && "
                "tar -xzf /tmp/game-template.tar.gz -C /opt/game-template && "
                f"curl -fsSL {skills} -o /tmp/skills.tar.gz && "
                "tar -xzf /tmp/skills.tar.gz -C /opt/skills && "
                f"curl -fsSL {scripts} -o /tmp/scripts.tar.gz && "
                "tar -xzf /tmp/scripts.tar.gz -C /opt/sandbox && "
                "sudo chmod +x /opt/sandbox/*.sh && "
                "cd /opt/game-template && mkdir -p public && "
                "npm config set registry https://registry.npmmirror.com && "
                "npm ci --no-audit --no-fund && "
                "npm run build && "
                "npm cache clean --force && "
                "rm -f /tmp/*.tar.gz"
            ],
        },
    ]


def main() -> None:
    name = os.environ.get("SANDBOX_TEMPLATE_NAME", "").strip()
    if not name:
        name = f"ai-game-v6-lite-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"

    print(f"[template] 开始构建北京区 Lite 沙盒模板: {name}", flush=True)
    BUILD_DIR.mkdir(exist_ok=True)
    try:
        game_tar = _tar_dir(
            SANDBOX_DIR / "game-template",
            BUILD_DIR / "game-template.tar.gz",
            {"node_modules", ".runtime", "dist", ".git"},
        )
        skills_tar = _tar_dir(SANDBOX_DIR / "assets" / "skills", BUILD_DIR / "skills.tar.gz", set())
        scripts_tar = _tar_scripts(BUILD_DIR / "scripts.tar.gz")

        urls = _upload_assets(
            f"{OSS_PREFIX}/template-build/{name}",
            {"game": game_tar, "skills": skills_tar, "scripts": scripts_tar},
        )
        body = {
            "name": name,
            "teamID": TEAM_ID,
            "runtimeConfig": {
                "cpu": 1.0,
                "memorySize": 1024,
                "diskSize": 10240,
                "internetAccess": True,
                "sandboxConfig": {
                    "generation": 2,
                    "image": BASE_IMAGE,
                    "steps": _build_steps(urls),
                },
            },
        }
        created = _aliyun_fcsandbox("CreateTemplate", "--body", json.dumps(body))
        template_id = created.get("templateID")
        if not template_id:
            raise SystemExit(f"创建模板失败: {created}")
        print(f"[template] templateID={template_id}，轮询构建状态...", flush=True)

        deadline = time.time() + 1200
        while time.time() < deadline:
            got = _aliyun_fcsandbox("GetTemplate", "--teamID", TEAM_ID, "--templateID", template_id)
            status = got.get("status", {})
            state = status.get("state")
            print(f"[template] {datetime.now(UTC).strftime('%H:%M:%S')} state={state}", flush=True)
            if state == "ready":
                print(f"TEMPLATE_ID={template_id}", flush=True)
                if github_out := os.environ.get("GITHUB_OUTPUT"):
                    with open(github_out, "a", encoding="utf-8") as f:
                        f.write(f"template_id={template_id}\n")
                return
            if state == "error":
                raise SystemExit(f"模板构建失败: {status}")
            time.sleep(5)
        raise SystemExit("模板构建等待超时")
    finally:
        shutil.rmtree(BUILD_DIR, ignore_errors=True)


if __name__ == "__main__":
    main()
