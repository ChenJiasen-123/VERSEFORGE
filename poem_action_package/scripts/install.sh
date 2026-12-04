#!/usr/bin/env bash
# 安装 runtime + manifest + 音频到容器。默认不重启 head_node。
#   ./scripts/install.sh [container] [--patch]
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONTAINER="${1:-nezhahal-nx}"
PATCH="${2:-}"

echo "[install] container=$CONTAINER"
docker exec "$CONTAINER" mkdir -p /tmp/poem_action/runtime /tmp/poem_action/manifest /tmp/poem_action/agent /tmp/epic_tts
docker cp "$HERE/runtime/." "$CONTAINER:/tmp/poem_action/runtime/"
docker cp "$HERE/manifest/actions.json" "$CONTAINER:/tmp/poem_action/manifest/actions.json"
docker cp "$HERE/agent/." "$CONTAINER:/tmp/poem_action/agent/"
docker cp "$HERE/audio/." "$CONTAINER:/tmp/epic_tts/"

echo "[install] files copied"
if [ "$PATCH" = "--patch" ]; then
  "$HERE/scripts/apply_head_patch.sh" "$CONTAINER"
else
  echo "[install] head_node patch not applied (use --patch if needed)"
fi
"$HERE/scripts/verify.sh" "$CONTAINER"
