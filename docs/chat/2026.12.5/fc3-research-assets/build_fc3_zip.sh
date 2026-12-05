#!/usr/bin/env bash
# 打一个可直接运行在 FC 3.0 自定义运行时上的游戏代码包。
#
# 用法：
#   ./build_fc3_zip.sh [模板目录] [输出 zip]
#   PROD_NODE_MODULES=/opt/game-runtime/node_modules ./build_fc3_zip.sh
#
# 默认从仓库根目录的 sandbox/game-template 打包，输出到 dist/fc3-game.zip。
# 生产依赖策略（实测 ESM 不读取 NODE_PATH，层挂 /opt 无法被 /code 的 import 解析）：
#   - 默认在临时目录 npm ci --omit=dev，得到干净的生产 node_modules
#   - 或在沙盒镜像预装 /opt/game-runtime/node_modules，通过 PROD_NODE_MODULES 直接复用
set -euo pipefail

ASSETS_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$ASSETS_DIR/../../../.." && pwd)"
SRC="${1:-$REPO_ROOT/sandbox/game-template}"
OUT="${2:-$REPO_ROOT/dist/fc3-game.zip}"

# 统一转成绝对路径，避免 cd 到临时目录后相对路径错位
mkdir -p "$(dirname "$OUT")"
OUT="$(cd "$(dirname "$OUT")" && pwd)/$(basename "$OUT")"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

echo "[build] source=$SRC"
echo "[build] work=$WORK"
cp -R "$SRC"/. "$WORK"/
cd "$WORK"

npm ci --no-audit --no-fund
mkdir -p public
npm run build

STAGE="$WORK/.stage"
mkdir -p "$STAGE"
cp -R dist public index.html server shared db package.json "$STAGE"/

if [[ -n "${PROD_NODE_MODULES:-}" ]]; then
  echo "[build] use production node_modules from $PROD_NODE_MODULES"
  cp -R "$PROD_NODE_MODULES" "$STAGE/node_modules"
else
  echo "[build] install production node_modules"
  mkdir -p "$STAGE/node_modules"
  cp package.json package-lock.json "$STAGE"/
  (cd "$STAGE" && npm ci --omit=dev --no-audit --no-fund)
  rm -f "$STAGE/package-lock.json"
fi

# 只打运行所需内容；src/scripts 是构建期文件，不进 FC 包。
(cd "$STAGE" && zip -qr "$OUT" .)

echo "[build] zip: $OUT"
ls -lh "$OUT"
unzip -l "$OUT" | tail -3
