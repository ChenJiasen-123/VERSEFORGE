#!/usr/bin/env bash
# 验证容器内运行环境
set -euo pipefail
CONTAINER="${1:-nezhahal-nx}"
docker exec "$CONTAINER" bash -lc '
source /opt/ros/humble/setup.bash >/dev/null 2>&1
source /opt/nezhahal/install/setup.bash >/dev/null 2>&1
export ROS_DOMAIN_ID=100
echo "nodes:"
timeout 10 ros2 node list 2>/dev/null | grep -E "head_node|s1_control_center|hand_servo|motor_controller|hal_audio" | sort || true
echo "offset topic:"
timeout 8 ros2 topic info /head_node/choreo_offset 2>/dev/null || true
echo "runtime:"
ls -l /tmp/poem_action/runtime/poem_body_head_gallery.py /tmp/poem_action/manifest/actions.json 2>&1
echo "audio files:"
ls /tmp/epic_tts/*.wav 2>/dev/null | wc -l
'
