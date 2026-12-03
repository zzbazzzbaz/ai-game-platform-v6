#!/usr/bin/env bash
# 服务器端部署脚本（由 CD 流水线 scp 后执行，在部署目录下运行）
# 流程: 记录当前版本 → 拉新镜像 → 用新镜像迁移数据库 → 替换容器 → 健康检查 → 失败则回滚
set -euo pipefail

HEALTH_URL="http://127.0.0.1:18080/api/health"

# 记录当前运行镜像 ID（首次部署时容器不存在，则为空）
PREV_API_ID=$(docker inspect --format '{{.Image}}' aigame-v6-api 2>/dev/null || true)
PREV_WEB_ID=$(docker inspect --format '{{.Image}}' aigame-v6-web 2>/dev/null || true)
API_REF=$(docker compose config --images | grep -- '-api' | head -1)
WEB_REF=$(docker compose config --images | grep -- '-web' | head -1)

for attempt in 1 2 3; do
  docker compose pull && break
  echo "docker compose pull 第 $attempt 次失败，5s 后重试..."
  sleep 5
done

rollback() {
  echo "!!! 部署失败，回滚到上一个版本"
  if [ -n "$PREV_API_ID" ] && [ -n "$PREV_WEB_ID" ]; then
    docker tag "$PREV_API_ID" "$API_REF"
    docker tag "$PREV_WEB_ID" "$WEB_REF"
    docker compose up -d --force-recreate --remove-orphans
    echo "已回滚镜像。注意：已执行的数据库迁移不会自动回退，请确认迁移向后兼容。"
  else
    echo "没有上一个版本可回滚（首次部署）"
  fi
}

# 1) 先起 postgres，再用新镜像在独立容器里迁移；失败时旧容器未被替换，线上不受影响
docker compose up -d postgres
if ! docker compose run --rm --no-deps api uv run --no-sync alembic upgrade head; then
  echo "!!! 数据库迁移失败，中止部署；线上仍运行旧版本"
  # 拉下来的新镜像覆盖了 :latest 标签，恢复标签以免后续误重启拉起新版本
  if [ -n "$PREV_API_ID" ] && [ -n "$PREV_WEB_ID" ]; then
    docker tag "$PREV_API_ID" "$API_REF"
    docker tag "$PREV_WEB_ID" "$WEB_REF"
  fi
  exit 1
fi

# 2) 替换容器并健康检查
docker compose up -d --force-recreate --remove-orphans
for i in $(seq 1 30); do
  if curl -fsS "$HEALTH_URL" >/dev/null 2>&1; then
    echo "Health check passed!"
    docker image prune -f >/dev/null 2>&1 || true
    exit 0
  fi
  sleep 2
done

docker compose logs --tail=50
rollback
exit 1
