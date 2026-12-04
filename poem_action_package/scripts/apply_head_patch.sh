#!/usr/bin/env bash
# 给 head_node 安装“自主控制 + 编排偏移”补丁并重启容器
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONTAINER="${1:-nezhahal-nx}"
BASE="/opt/nezhahal/install/head_node_py/lib/python3.10/site-packages/head_node_py"
TS="$(date +%Y%m%d-%H%M%S)"
BACKUP="/tmp/head_node_backup_${TS}"

echo "[patch] backup -> ${CONTAINER}:${BACKUP}"
docker exec "$CONTAINER" mkdir -p "$BACKUP/core"
docker exec "$CONTAINER" cp "$BASE/core/manager.py" "$BACKUP/manager.py"
docker exec "$CONTAINER" cp "$BASE/head_node_main.py" "$BACKUP/head_node_main.py"

echo "[patch] install patched files"
docker cp "$HERE/head_node_patch/patched/manager.py" "$CONTAINER:$BASE/core/manager.py"
docker cp "$HERE/head_node_patch/patched/head_node_main.py" "$CONTAINER:$BASE/head_node_main.py"

echo "[patch] restart $CONTAINER"
docker restart "$CONTAINER" >/dev/null
for i in $(seq 1 60); do
  st="$(docker inspect -f '{{.State.Health.Status}}' "$CONTAINER" 2>/dev/null || echo unknown)"
  echo "  wait ${i}: ${st}"
  [ "$st" = "healthy" ] && break
  sleep 2
done
echo "[patch] done; backup inside container: ${BACKUP}"
