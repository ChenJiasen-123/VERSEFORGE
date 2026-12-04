#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""诗歌朗诵动作集（身体 10 路舵机）与 9 式完整编排。

动作顺序：L1 L2 L3 L4 | neck | waist | R1 R2 R3 R4
归一化范围 0~1，数值越大越接近对应关节的极限。
运行：nezhahal-nx 容器内，ROS_DOMAIN_ID=100
  python3 poem_action_set.py --list     # 只打印动作集
  python3 poem_action_set.py            # 播放 9 式 × 7s
  python3 poem_action_set.py --no-cue   # 不播开场提示
"""
import argparse
import math
import shutil
import subprocess
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy

from em_msgs.msg import MotorAction
from dgrobot_msgs.msg import ExpressionCtrl

FPS = 30.0
DT = 1.0 / FPS
CUE_WAV = "/tmp/poem_start_cue_loud.wav"
VOLUME_PERCENT = 80

DEFAULT = [0.00, 0.11, 1.00, 0.23, 0.50, 0.50, 0.00, 0.01, 1.00, 0.06]

# 云手横扫（左右各一次）：横扫手抬到最高位，靠腰轴完成大幅度横扫；头随腰微转
SWEEP_R_START = [0.15, 0.55, 0.85, 0.90, 0.64, 0.76, 1.00, 1.00, 1.00, 1.00]
SWEEP_R_END   = [0.08, 0.58, 0.82, 0.88, 0.36, 0.24, 1.00, 1.00, 1.00, 1.00]
SWEEP_L_START = [1.00, 1.00, 1.00, 1.00, 0.36, 0.24, 0.15, 0.55, 0.85, 0.90]
SWEEP_L_END   = [1.00, 1.00, 1.00, 1.00, 0.64, 0.76, 0.08, 0.58, 0.82, 0.88]
SWEEP_KEYS = [
    # 速度提高一倍：整套 14s -> 7s
    (0.00, DEFAULT),
    # 右手横扫：右臂最高位，腰 0.76 → 0.24
    (0.75, SWEEP_R_START),
    (1.10, SWEEP_R_START),
    (2.90, SWEEP_R_END),
    (3.50, SWEEP_R_END),
    # 换手：右臂收回胸前、左臂举到最高，腰保持左侧
    (4.25, SWEEP_L_START),
    (4.60, SWEEP_L_START),
    # 左手横扫：左臂最高位，腰 0.24 → 0.76
    (6.40, SWEEP_L_END),
    (7.00, SWEEP_L_END),
]
RETURN_POSE = [0.00, 0.50, 0.00, 0.50, 0.50, 0.50, 0.00, 0.50, 0.00, 0.50]
# 新的第十一式：横扫 + 慢收 + 快速落回默认位，共 14 秒
SWEEP_FULL_KEYS = SWEEP_KEYS + [
    (9.50, RETURN_POSE),
    (13.20, RETURN_POSE),
    (13.60, DEFAULT),
    (14.00, DEFAULT),
]

# 动作库：所有姿态都控制在已校准动作脚本出现过的范围内
ACTIONS = {
    "READY": {
        "label": "垂手起势",
        "pose": [0.18, 0.35, 0.95, 0.65, 0.52, 0.46, 0.18, 0.35, 0.95, 0.65],
        "desc": "双臂微开、身体放松，用于开场或段落之间的过渡。",
        "expr": "微笑",
    },
    "CROSS": {
        "label": "双手交叠胸前",
        "pose": [0.00, 0.68, 0.90, 1.00, 0.55, 0.43, 0.00, 0.64, 0.84, 0.97],
        "desc": "双手在胸前交叠，身体略向一侧，适合诗句起句、收敛情绪。",
        "expr": "空表情",
    },
    "RAISE_R": {
        "label": "右手高举",
        "pose": [0.00, 0.50, 0.00, 0.50, 0.72, 0.66, 1.00, 1.00, 1.00, 1.00],
        "desc": "右手举到最高，左臂完全垂下，颈轴明显右转，形成大幅不对称造型。",
        "expr": "空表情",
    },
    "OPEN": {
        "label": "双手展开",
        "pose": [1.00, 1.00, 1.00, 1.00, 0.50, 0.40, 1.00, 1.00, 1.00, 1.00],
        "desc": "双臂最大幅度向两侧展开，胸腔打开，适合放句、开阔意境。",
        "expr": "微笑",
    },
    "SIDE": {
        "label": "侧头微笑",
        "pose": [0.98, 0.96, 1.00, 1.00, 0.78, 0.62, 0.92, 0.94, 1.00, 1.00],
        "desc": "双臂舒展，颈轴大幅侧转并微笑，适合温柔、含蓄的诗句。",
        "expr": "微笑",
    },
    "SPEAK": {
        "label": "朗诵舒展",
        "pose": [1.00, 0.98, 1.00, 1.00, 0.74, 0.64, 0.90, 0.92, 1.00, 1.00],
        "desc": "双臂大开展示，身体侧倾，作为朗诵主姿态。",
        "expr": "微笑",
    },
    "RAISE_L": {
        "label": "左手高举",
        "pose": [1.00, 1.00, 1.00, 1.00, 0.15, 0.34, 0.00, 0.50, 0.00, 0.50],
        "desc": "左手举高、右臂垂下、颈轴明显左转，头部转向举起的左手。",
        "expr": "空表情",
    },
    "PALMS": {
        "label": "双手托举",
        "pose": [0.92, 0.92, 0.90, 1.00, 0.50, 0.46, 0.92, 0.92, 0.90, 1.00],
        "desc": "双臂前上方托起，像捧月/托物，适合抒情、祝愿。",
        "expr": "高兴",
    },
    "PRESS": {
        "label": "抚胸",
        "pose": [0.15, 0.60, 0.90, 0.95, 0.44, 0.54, 0.00, 0.50, 0.00, 0.50],
        "desc": "左手收至胸前、右臂垂下，身体微侧，适合内敛、深情的句子。",
        "expr": "害羞",
    },
    "GONG": {
        "label": "拱手",
        "pose": [0.00, 0.58, 0.80, 1.00, 0.52, 0.46, 0.00, 0.58, 0.80, 1.00],
        "desc": "双臂前伸合拢，像拱手/抱拳，适合开场致意或收尾。",
        "expr": "点头",
    },
    "SWEEP": {
        "label": "云手横扫（含收势）",
        "pose": SWEEP_R_START,
        "desc": "右手、左手各横扫一次，随后 2.5 秒慢收、0.4 秒快速落回默认位；共 14 秒。",
        "expr": "空表情",
        "keys": SWEEP_FULL_KEYS,
    },
    "RETURN": {
        "label": "收势垂手",
        "pose": RETURN_POSE,
        "desc": "双臂自然垂下、身体回中，作为十一式内部的收势过渡。",
        "expr": "空表情",
    },
    "DEFAULT_FORM": {
        "label": "默认归位",
        "pose": DEFAULT,
        "desc": "第十二式：默认站立位，作为整套动作的最终归位。",
        "expr": "空表情",
    },
    "NOD": {
        "label": "颔首点头",
        "pose": [0.18, 0.35, 0.95, 0.65, 0.52, 0.46, 0.18, 0.35, 0.95, 0.65],
        "desc": "第十三式：双手维持静止，头部微微点头。",
        "expr": "空表情",
    },
    "TURN_LEFT": {
        "label": "左转",
        "pose": [0.18, 0.35, 0.95, 0.65, 0.50, 0.24, 0.18, 0.35, 0.95, 0.65],
        "desc": "第十四式：双手静止，腰部左转，头部同时左转到最大。",
        "expr": "空表情",
    },
    "TURN_RIGHT": {
        "label": "右转",
        "pose": [0.18, 0.35, 0.95, 0.65, 0.50, 0.76, 0.18, 0.35, 0.95, 0.65],
        "desc": "第十五式：双手静止，腰部右转，头部同时右转到最大。",
        "expr": "空表情",
    },
    "SIDE_FACE_NOD": {
        "label": "左右侧脸点头",
        "pose": [0.18, 0.35, 0.95, 0.65, 0.52, 0.46, 0.18, 0.35, 0.95, 0.65],
        "desc": "第十六式：双手静止，左右侧脸并配合缓慢点头。",
        "expr": "空表情",
    },
    "SWEEP_REVERSE": {
        "label": "反向横扫（左手）",
        "pose": SWEEP_L_START,
        "desc": "第十七式：左手高举，反向从左向右横扫。",
        "expr": "空表情",
    },
    "SWEEP_REVERSE_R": {
        "label": "反向横扫（右手）",
        "pose": SWEEP_R_START,
        "desc": "第十八式：右手高举，反向从右向左横扫。",
        "expr": "空表情",
    },
    "RAISE_LEFT_FAST_RETURN": {
        "label": "左臂快速抬起缓落",
        "pose": [1.00, 1.00, 1.00, 1.00, 0.15, 0.34, 0.00, 0.50, 0.00, 0.50],
        "desc": "第十七式：左手快速抬起，再缓慢回到默认位。",
        "expr": "空表情",
    },
    "RAISE_RIGHT_FAST_RETURN": {
        "label": "右臂快速抬起缓落",
        "pose": [0.00, 0.50, 0.00, 0.50, 0.72, 0.66, 1.00, 1.00, 1.00, 1.00],
        "desc": "第十八式：右手快速抬起，再缓慢回到默认位。",
        "expr": "空表情",
    },
    "RAISE_BOTH_FAST_RETURN": {
        "label": "双臂快速抬起缓落",
        "pose": [1.00, 1.00, 1.00, 1.00, 0.50, 0.44, 1.00, 1.00, 1.00, 1.00],
        "desc": "第十九式：双手快速抬起，再缓慢回到默认位。",
        "expr": "空表情",
    },
    "WAVE_OUT": {
        "label": "双手自内向外摆",
        "pose": [1.00, 1.00, 1.00, 1.00, 0.50, 0.44, 1.00, 1.00, 1.00, 1.00],
        "desc": "第二十式：双手从胸前向内收，再向两侧外摆两次。",
        "expr": "空表情",
    },
    "QUICK_LEFT_FACE": {
        "label": "快速左转回正",
        "pose": [0.18, 0.35, 0.95, 0.65, 0.10, 0.24, 0.18, 0.35, 0.95, 0.65],
        "desc": "第二十一式：快速左转头、左转腰，再缓慢恢复正面。",
        "expr": "空表情",
    },
    "QUICK_RIGHT_FACE": {
        "label": "快速右转回正",
        "pose": [0.18, 0.35, 0.95, 0.65, 0.95, 0.95, 0.18, 0.35, 0.95, 0.65],
        "desc": "第二十二式：快速右转头、右转腰，再缓慢恢复正面。",
        "expr": "空表情",
    },
    "RAISE_FAST_RETURN": {
        "label": "快速抬手缓落",
        "pose": SWEEP_L_END,
        "desc": "保留动作：迅速抬手到最高，再缓慢回到默认位。",
        "expr": "空表情",
    },
}

# 第十四、十五式：腰部左/右转，不再循环
_READY = list(ACTIONS["READY"]["pose"])
def _turn(w, n):
    v = list(_READY)
    v[5] = w  # waist
    v[4] = n  # body neck yaw
    return v
# 腰与身体颈轴同向转动，头部会被颈部明显带过去
TURN_LEFT_KEYS = [
    (0.0, _turn(0.46, 0.52)),
    (3.0, _turn(0.24, 0.10)),
    (7.0, _turn(0.24, 0.10)),
]
TURN_RIGHT_KEYS = [
    (0.0, _turn(0.24, 0.10)),
    (4.0, _turn(0.76, 0.90)),
    (7.0, _turn(0.76, 0.90)),
]
# 第十六式：双手静止，靠身体颈轴做左右回眸
def _neck(n):
    v = list(ACTIONS["READY"]["pose"])
    v[4] = n
    return v
SIDE_FACE_BODY_KEYS = [
    (0.0, _neck(0.90)),
    (0.5, _neck(0.90)),
    (2.0, _neck(0.10)),
    (3.0, _neck(0.10)),
    (4.3, _neck(0.90)),
    (5.3, _neck(0.90)),
    (6.3, _neck(0.52)),
    (7.0, _neck(0.52)),
]

# 第十七式：左手高位的反向横扫
SWEEP_REVERSE_KEYS = [
    (0.0, list(ACTIONS["READY"]["pose"])),
    (1.2, SWEEP_L_START),
    (2.0, SWEEP_L_START),
    (5.5, SWEEP_L_END),
    (7.0, SWEEP_L_END),
]
# 第十八式：右手反向横扫
SWEEP_REVERSE_R_KEYS = [
    (0.0, SWEEP_L_END),
    (1.2, SWEEP_R_START),
    (2.0, SWEEP_R_START),
    (5.5, SWEEP_R_END),
    (7.0, SWEEP_R_END),
]
# 第十七式：左臂快速抬起，缓慢落下
RAISE_LEFT_FAST_RETURN_KEYS = [
    (0.0, list(ACTIONS["READY"]["pose"])),
    (0.8, ACTIONS["RAISE_L"]["pose"]),
    (5.5, DEFAULT),
    (7.0, DEFAULT),
]
# 第十八式：右臂快速抬起，缓慢落下
RAISE_RIGHT_FAST_RETURN_KEYS = [
    (0.0, DEFAULT),
    (0.8, ACTIONS["RAISE_R"]["pose"]),
    (5.5, DEFAULT),
    (7.0, DEFAULT),
]
# 第十九式：双臂快速抬起，缓慢落下
RAISE_BOTH_FAST_RETURN_KEYS = [
    (0.0, DEFAULT),
    (0.8, ACTIONS["OPEN"]["pose"]),
    (5.5, DEFAULT),
    (7.0, DEFAULT),
]
# 保留旧动作
RAISE_FAST_RETURN_KEYS = [
    (0.0, SWEEP_R_END),
    (0.8, ACTIONS["RAISE_R"]["pose"]),
    (5.5, DEFAULT),
    (7.0, DEFAULT),
]

# 第二十式：身前小幅自内向外摆两次
_WAVE_IN = [0.02, 0.56, 0.84, 1.00, 0.50, 0.48, 0.02, 0.56, 0.84, 1.00]
_WAVE_OUT = [0.65, 0.72, 0.94, 1.00, 0.50, 0.47, 0.65, 0.72, 0.94, 1.00]
WAVE_OUT_KEYS = [
    (0.0, DEFAULT),
    (0.8, _WAVE_IN),
    (2.0, _WAVE_OUT),
    (3.0, _WAVE_IN),
    (4.2, _WAVE_OUT),
    (5.2, _WAVE_IN),
    (6.0, list(ACTIONS["READY"]["pose"])),
    (7.0, DEFAULT),
]
# 第二十一式：快速左转头/腰到尽头，再缓慢回正
QUICK_LEFT_FACE_KEYS = [
    (0.0, DEFAULT),
    (0.8, _turn(0.05, 0.05)),
    (1.5, _turn(0.05, 0.05)),
    (5.5, DEFAULT),
    (7.0, DEFAULT),
]
# 第二十二式：快速右转头/腰到尽头，再缓慢回正
QUICK_RIGHT_FACE_KEYS = [
    (0.0, DEFAULT),
    (0.8, _turn(0.95, 0.95)),
    (1.5, _turn(0.95, 0.95)),
    (5.5, DEFAULT),
    (7.0, DEFAULT),
]

# 9 式主编排：每式约 7 秒（含进入、保持和必要的退出）
KEYFRAMES = [
    # 1 双手交叠（0–7s）
    (0.0, DEFAULT),
    (2.0, ACTIONS["CROSS"]["pose"]),
    (7.0, ACTIONS["CROSS"]["pose"]),
    # 2 右手高举（7–14s，最后 1.5s 收回交叠）
    (9.2, ACTIONS["RAISE_R"]["pose"]),
    (12.5, ACTIONS["RAISE_R"]["pose"]),
    (14.0, ACTIONS["CROSS"]["pose"]),
    # 3 双手展开（14–21s，4s 缓慢展开 + 3s 保持）
    (18.0, ACTIONS["OPEN"]["pose"]),
    (21.0, ACTIONS["OPEN"]["pose"]),
    # 4 侧头微笑（21–28s）
    (23.5, ACTIONS["SIDE"]["pose"]),
    (28.0, ACTIONS["SIDE"]["pose"]),
    # 5 朗诵舒展（28–35s）
    (30.5, ACTIONS["SPEAK"]["pose"]),
    (35.0, ACTIONS["SPEAK"]["pose"]),
    # 6 左手高举（35–42s）
    (37.5, ACTIONS["RAISE_L"]["pose"]),
    (42.0, ACTIONS["RAISE_L"]["pose"]),
    # 7 双手托举（42–49s）
    (44.5, ACTIONS["PALMS"]["pose"]),
    (49.0, ACTIONS["PALMS"]["pose"]),
    # 8 抚胸（49–56s）
    (51.5, ACTIONS["PRESS"]["pose"]),
    (56.0, ACTIONS["PRESS"]["pose"]),
    # 9 收势垂手（56–63s）
    (59.0, ACTIONS["RETURN"]["pose"]),
    (63.0, ACTIONS["RETURN"]["pose"]),
]

SEGMENTS = [
    (0, 7, "CROSS", "双手交叠胸前"),
    (7, 14, "RAISE_R", "右手高举"),
    (14, 21, "OPEN", "双手展开"),
    (21, 28, "SIDE", "侧头微笑"),
    (28, 35, "SPEAK", "朗诵舒展"),
    (35, 42, "RAISE_L", "左手高举"),
    (42, 49, "PALMS", "双手托举"),
    (49, 56, "PRESS", "抚胸"),
    (56, 63, "RETURN", "收势垂手"),
]

# 表情触发点（只使用头节点确实存在的表情）
EXPR_EVENTS = [
    (18.0, "微笑"),
    (21.5, "微笑"),
    (24.5, "微笑"),
    (28.5, "微笑"),
    (31.5, "微笑"),
    (42.5, "高兴"),
    (49.5, "害羞"),
]


def smooth(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def base_pose(t, keys=KEYFRAMES):
    if t <= keys[0][0]:
        return list(keys[0][1])
    for (t0, p0), (t1, p1) in zip(keys, keys[1:]):
        if t0 <= t <= t1:
            k = smooth((t - t0) / max(1e-6, t1 - t0))
            return [a + (b - a) * k for a, b in zip(p0, p1)]
    return list(keys[-1][1])


def pose_at(t, keys=KEYFRAMES):
    v = base_pose(t, keys)
    # 朗诵与侧头段加一点很轻的呼吸，保持“活”的感觉
    if 21.0 <= t <= 56.0:
        v[4] = max(0.0, min(1.0, v[4] + 0.008 * math.sin(2 * math.pi * 0.18 * t)))
        v[5] = max(0.0, min(1.0, v[5] + 0.008 * math.sin(2 * math.pi * 0.14 * t)))
    return [max(0.0, min(1.0, x)) for x in v]


def print_catalog():
    print("=" * 74)
    print("诗歌朗诵动作集（身体 10 路：L1 L2 L3 L4 | neck | waist | R1 R2 R3 R4）")
    print("=" * 74)
    for name, item in ACTIONS.items():
        print("\n%-8s %s" % (name, item["label"]))
        print("  姿态: [%s]" % ", ".join("%.2f" % x for x in item["pose"]))
        if name == "SWEEP":
            print("  右手起始: [%s]" % ", ".join("%.2f" % x for x in SWEEP_R_START))
            print("  右手终止: [%s]" % ", ".join("%.2f" % x for x in SWEEP_R_END))
            print("  左手起始: [%s]" % ", ".join("%.2f" % x for x in SWEEP_L_START))
            print("  左手终止: [%s]" % ", ".join("%.2f" % x for x in SWEEP_L_END))
        print("  用途: %s" % item["desc"])
        print("  建议表情: %s" % item["expr"])
    print("\n" + "=" * 74)
    print("9 式主编排（每式约 7 秒）")
    print("=" * 74)
    for i, (a, b, name, label) in enumerate(SEGMENTS, 1):
        star = " ★" if name in ("CROSS", "RAISE_R", "OPEN", "SIDE", "SPEAK") else "  "
        print("  %d. %5.1f–%5.1fs  %-8s %s%s" % (i, a, b, name, label, star))
    print("\n★ = 刚刚已经实际展示过的动作")
    print("扩展动作（可替换主编排中的任意一式）：GONG 拱手、SWEEP 云手横扫、READY 垂手起势")


class ActionSet(Node):
    def __init__(self):
        super().__init__("poem_action_set")
        qos = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE)
        self.body_pub = self.create_publisher(MotorAction, "/body_action", qos)
        self.expr_pub = self.create_publisher(ExpressionCtrl, "/dgrobot/expression_ctrl", qos)
        self.body = MotorAction()
        self.body.convert = False

    def wait_peers(self):
        end = time.monotonic() + 8.0
        while time.monotonic() < end and rclpy.ok():
            rclpy.spin_once(self, timeout_sec=0.05)
            if self.body_pub.get_subscription_count() > 0 and self.expr_pub.get_subscription_count() > 0:
                break
        print("订阅者: body=%d expr=%d" % (
            self.body_pub.get_subscription_count(),
            self.expr_pub.get_subscription_count()), flush=True)

    def send_body(self, vec):
        self.body.data = [float(x) for x in vec]
        self.body_pub.publish(self.body)

    def expression(self, name, ctrl=ExpressionCtrl.START):
        m = ExpressionCtrl()
        m.expression_name = name
        m.expression_id = name
        m.ctrl_type = ctrl
        self.expr_pub.publish(m)
        print("  表情: %s" % (name or "(停止)"), flush=True)

    def play_cue(self):
        if shutil.which("pactl"):
            subprocess.run(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "0"],
                           check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", "%d%%" % VOLUME_PERCENT],
                           check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print("=" * 56, flush=True)
        print("=== 动作开始：语音提示 ===", flush=True)
        print("=" * 56, flush=True)
        if shutil.which("paplay"):
            subprocess.run(["paplay", CUE_WAV], check=False)
        else:
            time.sleep(2.0)
        time.sleep(0.25)

    def run(self, cue=True):
        self.wait_peers()
        if cue:
            self.play_cue()
        print("=== 9 式动作开始（每式约 7 秒） ===", flush=True)
        t0 = time.monotonic()
        next_t = t0
        log = []
        fired = set()
        seg_i = -1

        while rclpy.ok():
            t = time.monotonic() - t0
            if t >= 63.0:
                break

            # 分段日志
            while seg_i + 1 < len(SEGMENTS) and t >= SEGMENTS[seg_i + 1][0]:
                seg_i += 1
                a, b, name, label = SEGMENTS[seg_i]
                print("  [%d/9] %5.1f–%5.1fs  %s (%s)" % (seg_i + 1, a, b, label, name), flush=True)

            # 表情事件
            for et, name in EXPR_EVENTS:
                key = (et, name)
                if key not in fired and t >= et:
                    self.expression(name)
                    fired.add(key)

            v = pose_at(t)
            self.send_body(v)
            log.append((t, v))
            rclpy.spin_once(self, timeout_sec=0.0)

            next_t += DT
            sleep = next_t - time.monotonic()
            if sleep > 0:
                time.sleep(sleep)
            else:
                next_t = time.monotonic()

        # 收势回默认
        for _ in range(int(0.8 * FPS)):
            self.send_body(DEFAULT)
            rclpy.spin_once(self, timeout_sec=0.0)
            time.sleep(DT)
        self.expression("", ExpressionCtrl.STOP)
        time.sleep(0.2)
        with open("/tmp/poem_action_set.csv", "w") as f:
            for t, v in log:
                f.write("%.4f,%s\n" % (t, ",".join("%.3f" % x for x in v)))
        print("完成: %d 帧 / %.2fs，已回默认位" % (len(log), log[-1][0] if log else 0), flush=True)


    def run_demo(self, keys, label, duration, cue=True):
        self.wait_peers()
        if cue:
            self.play_cue()
        print("=== 单式演示：%s（%.1fs） ===" % (label, duration), flush=True)
        t0 = time.monotonic()
        next_t = t0
        log = []
        while rclpy.ok():
            t = time.monotonic() - t0
            if t >= duration:
                break
            v = pose_at(t, keys)
            self.send_body(v)
            log.append((t, v))
            rclpy.spin_once(self, timeout_sec=0.0)
            next_t += DT
            sleep = next_t - time.monotonic()
            if sleep > 0:
                time.sleep(sleep)
            else:
                next_t = time.monotonic()
        for _ in range(int(0.8 * FPS)):
            self.send_body(DEFAULT)
            rclpy.spin_once(self, timeout_sec=0.0)
            time.sleep(DT)
        with open("/tmp/poem_sweep.csv", "w") as f:
            for t, v in log:
                f.write("%.4f,%s\n" % (t, ",".join("%.3f" % x for x in v)))
        print("完成: %d 帧 / %.2fs" % (len(log), log[-1][0] if log else 0), flush=True)


def main():
    ap = argparse.ArgumentParser(description="诗歌朗诵动作集")
    ap.add_argument("--list", action="store_true", help="只打印动作集，不执行")
    ap.add_argument("--no-cue", action="store_true", help="不播开场提示音")
    ap.add_argument("--demo", choices=["SWEEP"], help="单独演示一个动态动作")
    args = ap.parse_args()

    if args.list:
        print_catalog()
        return 0

    rclpy.init()
    n = ActionSet()
    try:
        if args.demo == "SWEEP":
            n.run_demo(SWEEP_FULL_KEYS, "云手横扫（含收势）", 14.0, cue=not args.no_cue)
        else:
            n.run(cue=not args.no_cue)
    finally:
        n.destroy_node()
        rclpy.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
