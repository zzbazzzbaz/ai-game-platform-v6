#!/usr/bin/env bash
set -euo pipefail

/opt/sandbox/prepare-workspace.sh

cd /home/user/workspace
mkdir -p .runtime

if ! pgrep -f "[d]ev.mjs" >/dev/null 2>&1; then
  setsid npm run dev </dev/null >> .runtime/server.log 2>&1 &
fi

for _ in $(seq 1 40); do
  if curl -sf -m 2 http://127.0.0.1:3000/api/health >/dev/null 2>&1; then
    exit 0
  fi
  sleep 0.5
done

echo "Game dev server failed to start within 20s:" >&2
tail -n 40 .runtime/server.log >&2 || true
exit 1
