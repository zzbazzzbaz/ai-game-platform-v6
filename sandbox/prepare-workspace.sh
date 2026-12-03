#!/usr/bin/env bash
set -euo pipefail

TEMPLATE="/opt/game-template"
WORK="/home/user/workspace"

mkdir -p "$WORK"

if [ ! -f "$WORK/package.json" ] && [ -d "$TEMPLATE" ]; then
  tar --exclude=./node_modules --exclude=./.runtime -C "$TEMPLATE" -cf - . | (cd "$WORK" && tar -xf -)
fi

mkdir -p "$WORK/public" "$WORK/.runtime"

if [ ! -e "$WORK/node_modules" ] && [ -d "$TEMPLATE/node_modules" ]; then
  ln -sfn "$TEMPLATE/node_modules" "$WORK/node_modules"
fi

chown -R user:user "$WORK" 2>/dev/null || true
