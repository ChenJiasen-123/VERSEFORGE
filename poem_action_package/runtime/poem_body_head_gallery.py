#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""身体 + 头部联动版动作展示。

规则：
  - 身体动作仍为每式 7 秒；第十一式合并了横扫+收势，共 14 秒。
  - 身体进入动作时，头部跟随整体趋势转到最大幅度。
  - 双手从下到上的动作（第八式双手托举），头部从最低下视抬到平视。
  - 身体保持静止时，头部向左、向右各做一次最大侧脸；招式名在这一段念出。
  - 第十一式云手横扫时，头部跟随腰轴左右扫到最大。
"""
import argparse
import math
import os
import shutil
import subprocess
import time

import rclpy
from rclpy.node import Node
from scipy.interpolate import PchipInterpolator
from rclpy.qos import QoSProfile, ReliabilityPolicy

from em_msgs.msg import MotorAction
from head_msgs.msg import HeadControl, ServoControl
from std_msgs.msg import Float32MultiArray
from poem_action_set import (ACTIONS, DEFAULT, SWEEP_FULL_KEYS, TURN_LEFT_KEYS, TURN_RIGHT_KEYS,
                             SWEEP_REVERSE_KEYS, SWEEP_REVERSE_R_KEYS, SIDE_FACE_BODY_KEYS,
                             WAVE_OUT_KEYS, QUICK_LEFT_FACE_KEYS, QUICK_RIGHT_FACE_KEYS,
                             RAISE_LEFT_FAST_RETURN_KEYS,
                             RAISE_RIGHT_FAST_RETURN_KEYS, RAISE_BOTH_FAST_RETURN_KEYS, FPS, DT, smooth)

TTS_DIR = "/tmp/epic_tts"
VOLUME_PERCENT = 80

HEAD_NEUTRAL = [
    0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.0, 0.2, 0.2, 0.5, 0.5,
    0.2, 0.5, 0.0, 0.2, 0.2, 0.5, 0.0, 0.2, 0.5, 0.2, 0.5, 0.2,
    0.0, 0.0, 0.5, 0.5, 0.5, 0.0, 0.0, 0.0,
]
G_R, G_L, NECK = 26, 27, 28

ORDER = [
    ("READY", "第一式 · 垂手定乾坤", "poem_epic_01.wav"),
    ("CROSS", "第二式 · 双臂锁山河", "poem_epic_02.wav"),
    ("RAISE_R", "第三式 · 一柱擎天裂苍穹", "poem_epic_03.wav"),
    ("OPEN", "第四式 · 双翼开天吞万里", "poem_epic_04.wav"),
    ("SIDE", "第五式 · 回眸一笑倾九州", "poem_epic_05.wav"),
    ("SPEAK", "第六式 · 一言既出震山河", "poem_epic_06.wav"),
    ("RAISE_L", "第七式 · 左臂托起日和月", "poem_epic_07.wav"),
    ("PALMS", "第八式 · 双手捧起满天星", "poem_epic_08.wav"),
    ("PRESS", "第九式 · 抚胸一腔热血燃", "poem_epic_09.wav"),
    ("GONG", "第十式 · 拱手礼敬八方雄", "poem_epic_10.wav"),
    ("SWEEP", "第十一式 · 云手横扫千军阵，收势定乾坤", "poem_epic_11.wav"),
    ("DEFAULT_FORM", "第十二式 · 收势归元定乾坤", "poem_epic_12.wav"),
    ("NOD", "第十三式 · 颔首定乾坤", "poem_epic_13.wav"),
    ("TURN_LEFT", "第十四式 · 左转撼山河", "poem_epic_14.wav"),
    ("TURN_RIGHT", "第十五式 · 右转扫六合", "poem_epic_15.wav"),
    ("SIDE_FACE_NOD", "第十六式 · 左右回眸动九州", "poem_epic_16.wav"),
    ("RAISE_LEFT_FAST_RETURN", "第十七式 · 左臂擎天缓落", "poem_epic_17.wav"),
    ("RAISE_RIGHT_FAST_RETURN", "第十八式 · 右臂擎天缓落", "poem_epic_18.wav"),
    ("RAISE_BOTH_FAST_RETURN", "第十九式 · 双臂擎天缓落", "poem_epic_19.wav"),
    ("WAVE_OUT", "第二十式 · 双手自内向外摆", "poem_normal_20.wav"),
    ("QUICK_LEFT_FACE", "第二十一式 · 疾转左顾定乾坤", "poem_epic_21.wav"),
    ("QUICK_RIGHT_FACE", "第二十二式 · 疾转右盼定乾坤", "poem_epic_22.wav"),
]

# 头部趋势：yaw 0.95=左，0.05=右；pitch_start 0.05=下视，0.5=平视
# (trend_yaw, pitch_start, trend_pitch)
# yaw 0.95=左，0.05=右；pitch 0.05=下视，0.95=仰视，0.50=平视
HEAD_PROFILE = {
    "READY": (0.50, 0.50, 0.50),
    "CROSS": (0.50, 0.50, 0.05),   # 双手收胸前 -> 头下视到最大
    "RAISE_R": (0.05, 0.50, 0.50), # 右手举高 -> 头右转到最大
    "OPEN": (0.50, 0.50, 0.95),    # 双手展开 -> 头上仰到最大
    "SIDE": (0.05, 0.50, 0.50),    # 侧头向右到最大
    "SPEAK": (0.05, 0.50, 0.50),   # 朗诵主姿态 -> 头右转
    "RAISE_L": (0.95, 0.50, 0.50), # 左手举高 -> 头左转到最大
    "PALMS": (0.50, 0.05, 0.50),   # 双手从下到上 -> 头从下视抬到平视
    "PRESS": (0.50, 0.50, 0.05),   # 抚胸 -> 头下视到最大
    "GONG": (0.50, 0.50, 0.05),    # 拱手 -> 头下视到最大
    "SWEEP": (0.50, 0.50, 0.50),
    "DEFAULT_FORM": (0.50, 0.50, 0.50),
    "NOD": (0.50, 0.50, 0.50),
    "TURN_LEFT": (0.50, 0.50, 0.50),
    "TURN_RIGHT": (0.50, 0.50, 0.50),
    "SIDE_FACE_NOD": (0.50, 0.50, 0.50),
    "SWEEP_REVERSE": (0.50, 0.50, 0.50),
    "SWEEP_REVERSE_R": (0.50, 0.50, 0.50),
    "RAISE_LEFT_FAST_RETURN": (0.95, 0.50, 0.50),
    "RAISE_RIGHT_FAST_RETURN": (0.05, 0.50, 0.50),
    "RAISE_BOTH_FAST_RETURN": (0.50, 0.50, 0.50),
    "RAISE_FAST_RETURN": (0.05, 0.50, 0.50),
    "WAVE_OUT": (0.50, 0.50, 0.50),
    "QUICK_LEFT_FACE": (0.50, 0.50, 0.50),
    "QUICK_RIGHT_FACE": (0.50, 0.50, 0.50),
}


def lerp(a, b, k):
    return a + (b - a) * k


def smoother(t):
    t = max(0.0, min(1.0, t))
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


class BodyHeadGallery(Node):
    def __init__(self):
        super().__init__("poem_body_head_gallery")
        qos = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE)
        self.body_pub = self.create_publisher(MotorAction, "/body_action", qos)
        self.head_cmd = self.create_publisher(HeadControl, "/head_node/head_command", qos)
        self.head_servo = self.create_publisher(ServoControl, "/head_node/servo_command", qos)
        self.offset_pub = self.create_publisher(Float32MultiArray, "/head_node/choreo_offset", qos)
        self.body = MotorAction()
        self.body.convert = False
        self.head_active = False
        self.procs = []
        self.log = []
        self.t0 = None
        self.body_current = list(DEFAULT)
        self.last_head = (0.5, 0.5)
        # 全局低通滤波：让所有头部/颈轴动作都带惯性，避免台阶和停顿
        self.f_neck = 0.5
        self.f_yaw = 0.5
        self.f_gr = 0.5
        self.f_gl = 0.5

    def wait_peers(self):
        end = time.monotonic() + 8.0
        while time.monotonic() < end and rclpy.ok():
            rclpy.spin_once(self, timeout_sec=0.05)
            if (self.body_pub.get_subscription_count() > 0 and
                    self.head_cmd.get_subscription_count() > 0 and
                    self.head_servo.get_subscription_count() > 0):
                break
        print("订阅者: body=%d head_cmd=%d offset=%d" % (
            self.body_pub.get_subscription_count(),
            self.head_cmd.get_subscription_count(),
            self.offset_pub.get_subscription_count()), flush=True)

    def head_on(self):
        # 保持 head_node 自主控制，只叠加编排偏移
        m = HeadControl()
        m.task_name = "body_head_gallery"
        m.interrupt_level = ""
        m.activate_control = "True"
        self.head_cmd.publish(m)
        time.sleep(0.25)
        self.head_active = True
        self.publish_offset(0.0, 0.0, 0.0)

    def publish_offset(self, yaw_off, pitch_off, tilt_off):
        m = Float32MultiArray()
        m.data = [float(yaw_off), float(pitch_off), float(tilt_off)]
        self.offset_pub.publish(m)

    def head_off(self):
        self.publish_offset(0.0, 0.0, 0.0)
        time.sleep(0.15)
        m = HeadControl()
        m.task_name = "body_head_gallery"
        m.state_switch = "Idle"
        m.interrupt_level = "LOCAL"
        m.activate_control = "True"
        self.head_cmd.publish(m)
        self.head_active = False
        time.sleep(0.2)

    def send(self, body_v, head_yaw=0.5, head_pitch=0.5, head_pitch_l=None):
        # 身体颈轴也做低通，避免快速转头出现台阶
        body = [float(x) for x in body_v]
        body[4] = self.f_neck + 0.22 * (body[4] - self.f_neck)
        self.f_neck = body[4]
        self.body.data = body
        self.body_pub.publish(self.body)
        if self.head_active:
            if head_pitch_l is None:
                head_pitch_l = head_pitch
            # 头部 yaw / 双 gimbal 低通
            self.f_yaw += 0.18 * (head_yaw - self.f_yaw)
            self.f_gr += 0.18 * (head_pitch - self.f_gr)
            self.f_gl += 0.18 * (head_pitch_l - self.f_gl)
            # 只发偏移，head_node 自主帧继续负责眨眼/眼球微动
            self.publish_offset(self.f_yaw - 0.5,
                                (self.f_gr + self.f_gl) / 2.0 - 0.5,
                                (self.f_gr - self.f_gl) / 2.0)
            self.last_head = (float(self.f_yaw), float((self.f_gr + self.f_gl) / 2.0))
        if self.t0 is not None:
            self.log.append((time.monotonic() - self.t0, list(body),
                             float(self.f_yaw), float(self.f_gr)))
        rclpy.spin_once(self, timeout_sec=0.0)

    def play_epic(self, title, filename):
        print("\n" + "=" * 64, flush=True)
        print("  %s" % title, flush=True)
        print("=" * 64, flush=True)
        path = os.path.join(TTS_DIR, filename)
        if shutil.which("paplay") and os.path.exists(path):
            self.procs.append(subprocess.Popen(["paplay", path]))

    def build_head_trajectory(self, selected):
        """为整套动作生成一条全局 C1 连续的头部 yaw/pitch 曲线。"""
        yaw = {0.0: 0.5}
        pitch = {0.0: 0.5}
        t = 0.0
        for name, _, _ in selected:
            if name == "SWEEP":
                # 横扫：右端 → 左端 → 收势回中
                yaw[t + 1.1] = 0.05
                yaw[t + 3.5] = 0.05
                yaw[t + 6.4] = 0.95
                yaw[t + 7.0] = 0.95
                yaw[t + 9.5] = 0.5
                yaw[t + 13.2] = 0.5
                yaw[t + 14.0] = 0.5
                pitch[t + 1.1] = 0.5
                pitch[t + 14.0] = 0.5
                t += 14.0
            elif name == "NOD":
                # 第十三式：双手静止，明显但缓慢的两次点头
                yaw[t + 0.5] = 0.5
                yaw[t + 5.5] = 0.5
                pitch[t + 0.5] = 0.5
                pitch[t + 2.0] = 0.25
                pitch[t + 3.5] = 0.5
                pitch[t + 5.0] = 0.25
                pitch[t + 6.5] = 0.5
                pitch[t + 7.0] = 0.5
                t += 7.0
            elif name == "TURN_LEFT":
                # 第十四式：腰部与身体颈轴同向左转；头部节点保持中位
                yaw[t + 0.0] = 0.50
                yaw[t + 3.0] = 0.50
                yaw[t + 5.5] = 0.50
                yaw[t + 7.0] = 0.50
                pitch[t + 0.0] = 0.5
                pitch[t + 7.0] = 0.5
                t += 7.0
            elif name == "TURN_RIGHT":
                # 第十五式：腰部与身体颈轴同向右转；头部节点保持中位
                yaw[t + 0.0] = 0.50
                yaw[t + 3.0] = 0.50
                yaw[t + 5.5] = 0.50
                yaw[t + 7.0] = 0.50
                pitch[t + 0.0] = 0.5
                pitch[t + 7.0] = 0.5
                t += 7.0
            elif name == "SIDE_FACE_NOD":
                # 第十六式由身体颈轴完成左右回眸；头部节点 yaw 保持中位
                yaw[t + 0.0] = 0.5
                yaw[t + 7.0] = 0.5
                pitch[t + 0.0] = 0.5
                pitch[t + 7.0] = 0.5
                t += 7.0
            elif name == "SWEEP_REVERSE":
                # 第十七式：左手反向横扫，左 → 右
                yaw[t + 2.0] = 0.95
                yaw[t + 5.5] = 0.05
                yaw[t + 7.0] = 0.5
                pitch[t + 2.0] = 0.5
                pitch[t + 7.0] = 0.5
                t += 7.0
            elif name == "SWEEP_REVERSE_R":
                # 第十八式：右手反向横扫，右 → 左
                yaw[t + 0.0] = 0.5
                yaw[t + 2.0] = 0.05
                yaw[t + 5.5] = 0.95
                yaw[t + 7.0] = 0.5
                pitch[t + 0.0] = 0.5
                pitch[t + 7.0] = 0.5
                t += 7.0
            elif name == "RAISE_LEFT_FAST_RETURN":
                # 第十七式：左手快速抬起，头部快速左转，再缓慢回中
                yaw[t + 0.0] = 0.5
                yaw[t + 1.0] = 0.95
                yaw[t + 5.5] = 0.5
                pitch[t + 1.0] = 0.5
                pitch[t + 5.5] = 0.5
                t += 7.0
            elif name == "RAISE_RIGHT_FAST_RETURN":
                # 第十八式：右手快速抬起，头部快速右转，再缓慢回中
                yaw[t + 0.0] = 0.5
                yaw[t + 1.0] = 0.05
                yaw[t + 5.5] = 0.5
                pitch[t + 1.0] = 0.5
                pitch[t + 5.5] = 0.5
                t += 7.0
            elif name == "RAISE_BOTH_FAST_RETURN":
                # 第十九式：双手快速抬起，头部快速上仰，再缓慢回中
                yaw[t + 0.0] = 0.5
                yaw[t + 5.5] = 0.5
                pitch[t + 0.0] = 0.5
                pitch[t + 1.0] = 0.95
                pitch[t + 5.5] = 0.5
                t += 7.0
            elif name == "RAISE_FAST_RETURN":
                # 保留动作：快速抬手，头部快速右转，再缓慢回中
                yaw[t + 0.0] = 0.5
                yaw[t + 1.0] = 0.05
                yaw[t + 5.5] = 0.5
                pitch[t + 1.0] = 0.5
                pitch[t + 5.5] = 0.5
                t += 7.0
            elif name == "WAVE_OUT":
                # 第二十式：双手外摆两次，头部随外摆上仰
                yaw[t + 0.0] = 0.5
                yaw[t + 7.0] = 0.5
                # 连续点头 4 次
                pitch[t + 0.0] = 0.50
                pitch[t + 0.8] = 0.35
                pitch[t + 1.6] = 0.50
                pitch[t + 2.4] = 0.35
                pitch[t + 3.2] = 0.50
                pitch[t + 4.0] = 0.35
                pitch[t + 4.8] = 0.50
                pitch[t + 5.6] = 0.35
                pitch[t + 6.4] = 0.50
                pitch[t + 7.0] = 0.50
                t += 7.0
            elif name == "QUICK_LEFT_FACE":
                # 第二十一式：头/腰由身体颈轴完成，头部节点保持中位
                yaw[t + 0.0] = 0.5
                yaw[t + 7.0] = 0.5
                pitch[t + 0.0] = 0.5
                pitch[t + 7.0] = 0.5
                t += 7.0
            elif name == "QUICK_RIGHT_FACE":
                # 第二十二式：头/腰由身体颈轴完成，头部节点保持中位
                yaw[t + 0.0] = 0.5
                yaw[t + 7.0] = 0.5
                pitch[t + 0.0] = 0.5
                pitch[t + 7.0] = 0.5
                t += 7.0
            else:
                ty, ps, tp = HEAD_PROFILE[name]
                if name == "PALMS":
                    # 双手从下到上：先下视，再抬到平视
                    yaw[t + 1.0] = ty
                    yaw[t + 4.5] = ty
                    yaw[t + 5.5] = ty
                    pitch[t + 1.0] = ps
                    pitch[t + 4.5] = tp
                    pitch[t + 5.5] = tp
                else:
                    yaw[t + 4.0] = ty
                    yaw[t + 5.5] = ty
                    pitch[t + 4.0] = tp
                    pitch[t + 5.5] = tp
                t += 7.0
        # 整套结束后的 1.5 秒回中
        yaw[t + 1.5] = 0.5
        pitch[t + 1.5] = 0.5

        def make(d):
            ts = sorted(d)
            return PchipInterpolator(ts, [d[x] for x in ts], extrapolate=True)

        self.yaw_fn = make(yaw)
        self.pitch_fn = make(pitch)
        self.total_action_time = t
        print("头部连续曲线：%d 个 yaw 关键点 / %d 个 pitch 关键点，动作总长 %.1fs" % (
            len(yaw), len(pitch), t), flush=True)

    def head_value(self, g):
        y = float(self.yaw_fn(g))
        p = float(self.pitch_fn(g))
        return max(0.03, min(0.97, y)), max(0.03, min(0.97, p))

    def hold_static_head(self, target, title, wav, duration=7.0,
                         enter_body=True, leave_body=True):
        """身体按 7s 做动作；头部从全局连续曲线采样。"""
        t0 = time.monotonic()
        next_t = t0
        name_played = False
        body_start = list(self.body_current)
        target = list(target)
        while rclpy.ok():
            t = time.monotonic() - t0
            if t >= duration:
                break
            if enter_body and t < 1.5:
                body = [lerp(a, b, smooth(t / 1.5)) for a, b in zip(body_start, target)]
            elif leave_body and t >= 5.5:
                body = [lerp(a, b, smooth((t - 5.5) / 1.5)) for a, b in zip(target, DEFAULT)]
            else:
                body = list(target)

            g = time.monotonic() - self.t0
            hy, hp = self.head_value(g)
            if t >= 2.0 and not name_played:
                self.play_epic(title, wav)
                name_played = True
            self.send(body, hy, hp)
            next_t += DT
            sleep = next_t - time.monotonic()
            if sleep > 0:
                time.sleep(sleep)
            else:
                next_t = time.monotonic()
        self.body_current = list(DEFAULT) if leave_body else list(target)

    def sweep_with_head(self):
        """第十一式：身体横扫；头部直接由全局连续曲线采样。"""
        t0 = time.monotonic()
        next_t = t0
        duration = SWEEP_FULL_KEYS[-1][0]
        while rclpy.ok():
            t = time.monotonic() - t0
            if t >= duration:
                break
            v = list(SWEEP_FULL_KEYS[-1][1])
            for (t0k, p0v), (t1k, p1v) in zip(SWEEP_FULL_KEYS, SWEEP_FULL_KEYS[1:]):
                if t0k <= t <= t1k:
                    k = smooth((t - t0k) / max(1e-6, t1k - t0k))
                    v = [a + (b - a) * k for a, b in zip(p0v, p1v)]
                    break
            g = time.monotonic() - self.t0
            hy, hp = self.head_value(g)
            self.send(v, hy, hp)
            next_t += DT
            sleep = next_t - time.monotonic()
            if sleep > 0:
                time.sleep(sleep)
            else:
                next_t = time.monotonic()
        self.body_current = list(DEFAULT)

    def waist_sweep_body(self, title, wav, duration=7.0):
        """第十四式：双手静止，腰部按横扫速率左右转动；头部走全局连续曲线。"""
        t0 = time.monotonic()
        next_t = t0
        name_played = False
        body_start = list(self.body_current)
        while rclpy.ok():
            t = time.monotonic() - t0
            if t >= duration:
                break
            if t < 0.8:
                v = [lerp(a, b, smooth(t / 0.8)) for a, b in zip(body_start, WAIST_KEYS[1][1])]
            else:
                v = list(WAIST_KEYS[-1][1])
                for (t0k, p0v), (t1k, p1v) in zip(WAIST_KEYS, WAIST_KEYS[1:]):
                    if t0k <= t <= t1k:
                        k = smooth((t - t0k) / max(1e-6, t1k - t0k))
                        v = [a + (b - a) * k for a, b in zip(p0v, p1v)]
                        break
            g = time.monotonic() - self.t0
            hy, hp = self.head_value(g)
            if t >= 2.0 and not name_played:
                self.play_epic(title, wav)
                name_played = True
            self.send(v, hy, hp)
            next_t += DT
            sleep = next_t - time.monotonic()
            if sleep > 0:
                time.sleep(sleep)
            else:
                next_t = time.monotonic()
        self.body_current = list(WAIST_KEYS[-1][1])

    def run_body_keys(self, keys, title, wav, duration=7.0):
        """按身体关键帧执行；头部走全局连续曲线，招式名在 2s 时念出。"""
        t0 = time.monotonic()
        next_t = t0
        name_played = False
        while rclpy.ok():
            t = time.monotonic() - t0
            if t >= duration:
                break
            v = list(keys[-1][1])
            for (t0k, p0v), (t1k, p1v) in zip(keys, keys[1:]):
                if t0k <= t <= t1k:
                    k = smooth((t - t0k) / max(1e-6, t1k - t0k))
                    v = [a + (b - a) * k for a, b in zip(p0v, p1v)]
                    break
            g = time.monotonic() - self.t0
            hy, hp = self.head_value(g)
            if t >= 2.0 and not name_played:
                self.play_epic(title, wav)
                name_played = True
            self.send(v, hy, hp)
            next_t += DT
            sleep = next_t - time.monotonic()
            if sleep > 0:
                time.sleep(sleep)
            else:
                next_t = time.monotonic()
        self.body_current = list(keys[-1][1])

    def turn_with_head(self, keys, waist0, waist1, yaw0, yaw1, title, wav, duration=7.0, tilt=0.0):
        """腰部转多少，头部就同比转多少；上半身保持静止。"""
        t0 = time.monotonic()
        next_t = t0
        name_played = False
        while rclpy.ok():
            t = time.monotonic() - t0
            if t >= duration:
                break
            v = list(keys[-1][1])
            for (t0k, p0v), (t1k, p1v) in zip(keys, keys[1:]):
                if t0k <= t <= t1k:
                    k = smooth((t - t0k) / max(1e-6, t1k - t0k))
                    v = [a + (b - a) * k for a, b in zip(p0v, p1v)]
                    break
            waist = v[5]
            span = waist1 - waist0
            if abs(span) > 1e-6:
                k = (waist - waist0) / span
                hy = yaw0 + (yaw1 - yaw0) * k
            else:
                hy = yaw1
            hy = max(0.03, min(0.97, hy))
            # 两次缓慢点头
            if t < 1.5:
                pitch = 0.5
            elif t < 2.8:
                pitch = 0.5 - 0.25 * smooth((t - 1.5) / 1.3)
            elif t < 4.1:
                pitch = 0.25 + 0.25 * smooth((t - 2.8) / 1.3)
            elif t < 5.4:
                pitch = 0.5 - 0.25 * smooth((t - 4.1) / 1.3)
            elif t < 6.7:
                pitch = 0.25 + 0.25 * smooth((t - 5.4) / 1.3)
            else:
                pitch = 0.5
            # 微微侧倾，首尾平滑归零
            tilt_scale = smooth(t / 1.2) * smooth((7.0 - t) / 1.2)
            gr = pitch + tilt * tilt_scale
            gl = pitch - tilt * tilt_scale
            if t >= 2.0 and not name_played:
                self.play_epic(title, wav)
                name_played = True
            self.send(v, hy, gr, gl)
            next_t += DT
            sleep = next_t - time.monotonic()
            if sleep > 0:
                time.sleep(sleep)
            else:
                next_t = time.monotonic()
        self.body_current = list(keys[-1][1])

    def side_face_nod_form(self, title, wav, duration=7.0):
        """第十六式：双手静止，身体颈轴左右回眸，并配两次点头与微微侧倾。"""
        t0 = time.monotonic()
        next_t = t0
        name_played = False
        body_start = list(self.body_current)
        while rclpy.ok():
            t = time.monotonic() - t0
            if t >= duration:
                break
            if t < 0.4:
                body = [lerp(a, b, smooth(t / 0.4)) for a, b in zip(body_start, SIDE_FACE_BODY_KEYS[0][1])]
            else:
                body = list(SIDE_FACE_BODY_KEYS[-1][1])
                for (t0k, p0v), (t1k, p1v) in zip(SIDE_FACE_BODY_KEYS, SIDE_FACE_BODY_KEYS[1:]):
                    if t0k <= t <= t1k:
                        k = smooth((t - t0k) / max(1e-6, t1k - t0k))
                        body = [a + (b - a) * k for a, b in zip(p0v, p1v)]
                        break
            # 两次点头：左、右各一次
            if 2.0 < t < 3.0:
                pitch = 0.5 - 0.18 * math.sin(math.pi * (t - 2.0) / 1.0)
            elif 4.3 < t < 5.3:
                pitch = 0.5 - 0.18 * math.sin(math.pi * (t - 4.3) / 1.0)
            else:
                pitch = 0.5
            # 头随颈轴方向微微侧倾
            neck = body[4]
            tilt = (0.5 - neck) / 0.4 * 0.10
            tilt = max(-0.12, min(0.12, tilt))
            tilt *= smooth(min(1.0, t / 0.8)) * smooth(min(1.0, (duration - t) / 0.8))
            if t >= 2.0 and not name_played:
                self.play_epic(title, wav)
                name_played = True
            self.send(body, 0.5, 0.5 + tilt, 0.5 - tilt)
            next_t += DT
            sleep = next_t - time.monotonic()
            if sleep > 0:
                time.sleep(sleep)
            else:
                next_t = time.monotonic()
        self.body_current = list(SIDE_FACE_BODY_KEYS[-1][1])

    def quick_left_face_form(self, title, wav, duration=7.0):
        """第二十一式：快速左转头/腰到尽头，微微左歪头，再缓慢回正。"""
        t0 = time.monotonic()
        next_t = t0
        name_played = False
        body_start = list(self.body_current)
        while rclpy.ok():
            t = time.monotonic() - t0
            if t >= duration:
                break
            body = list(QUICK_LEFT_FACE_KEYS[-1][1])
            for (t0k, p0v), (t1k, p1v) in zip(QUICK_LEFT_FACE_KEYS, QUICK_LEFT_FACE_KEYS[1:]):
                if t0k <= t <= t1k:
                    k = smooth((t - t0k) / max(1e-6, t1k - t0k))
                    body = [a + (b - a) * k for a, b in zip(p0v, p1v)]
                    break
            # 微微左歪头：快速起，缓慢回
            ramp = smooth(min(1.0, t / 0.8)) * smooth(max(0.0, min(1.0, (6.0 - t) / 4.5)))
            tilt = 0.30 * ramp
            if t >= 2.0 and not name_played:
                self.play_epic(title, wav)
                name_played = True
            self.send(body, 0.5, 0.5 + tilt, 0.5 - tilt)
            next_t += DT
            sleep = next_t - time.monotonic()
            if sleep > 0:
                time.sleep(sleep)
            else:
                next_t = time.monotonic()
        self.body_current = list(QUICK_LEFT_FACE_KEYS[-1][1])

    def quick_right_face_form(self, title, wav, duration=7.0):
        """第二十二式：快速右转头/腰到尽头，微微右歪头，再缓慢回正。"""
        t0 = time.monotonic()
        next_t = t0
        name_played = False
        while rclpy.ok():
            t = time.monotonic() - t0
            if t >= duration:
                break
            body = list(QUICK_RIGHT_FACE_KEYS[-1][1])
            for (t0k, p0v), (t1k, p1v) in zip(QUICK_RIGHT_FACE_KEYS, QUICK_RIGHT_FACE_KEYS[1:]):
                if t0k <= t <= t1k:
                    k = smooth((t - t0k) / max(1e-6, t1k - t0k))
                    body = [a + (b - a) * k for a, b in zip(p0v, p1v)]
                    break
            ramp = smooth(min(1.0, t / 0.8)) * smooth(max(0.0, min(1.0, (6.0 - t) / 4.5)))
            tilt = -0.30 * ramp
            if t >= 2.0 and not name_played:
                self.play_epic(title, wav)
                name_played = True
            self.send(body, 0.5, 0.5 + tilt, 0.5 - tilt)
            next_t += DT
            sleep = next_t - time.monotonic()
            if sleep > 0:
                time.sleep(sleep)
            else:
                next_t = time.monotonic()
        self.body_current = list(QUICK_RIGHT_FACE_KEYS[-1][1])

    def wave_out_form(self, title, wav, duration=7.0):
        """第二十式：双手身前外摆，头部用连续正弦点头，不停顿。"""
        t0 = time.monotonic()
        next_t = t0
        name_played = False
        while rclpy.ok():
            t = time.monotonic() - t0
            if t >= duration:
                break
            body = list(WAVE_OUT_KEYS[-1][1])
            for (t0k, p0v), (t1k, p1v) in zip(WAVE_OUT_KEYS, WAVE_OUT_KEYS[1:]):
                if t0k <= t <= t1k:
                    k = smooth((t - t0k) / max(1e-6, t1k - t0k))
                    body = [a + (b - a) * k for a, b in zip(p0v, p1v)]
                    break
            # 4 个完整连续点头周期，起止都在 0.50
            pitch = 0.425 + 0.075 * math.cos(2.0 * math.pi * 3.0 * t / duration)
            if t >= 2.0 and not name_played:
                self.play_epic(title, wav)
                name_played = True
            self.send(body, 0.5, pitch)
            next_t += DT
            sleep = next_t - time.monotonic()
            if sleep > 0:
                time.sleep(sleep)
            else:
                next_t = time.monotonic()
        self.body_current = list(WAVE_OUT_KEYS[-1][1])

    def run(self, forms=None, limit=12):
        self.wait_peers()
        if forms:
            selected = [ORDER[i - 1] for i in forms]
            label = "、".join(str(i) for i in forms)
        else:
            selected = ORDER[:limit]
            label = "1–%d" % limit

        if shutil.which("pactl"):
            subprocess.run(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "0"],
                           check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", "%d%%" % VOLUME_PERCENT],
                           check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        # 开场提示
        if len(selected) == 7:
            intro = os.path.join(TTS_DIR, "poem_epic_intro7.wav")
            intro_text = "七式，开演！"
        elif len(selected) == 9:
            intro = os.path.join(TTS_DIR, "poem_epic_intro9.wav")
            intro_text = "九式，开演！"
        elif len(selected) == 12:
            intro = os.path.join(TTS_DIR, "poem_epic_intro.wav")
            intro_text = "十二式，开演！"
        else:
            intro = ""
            intro_text = ""
        if intro and shutil.which("paplay") and os.path.exists(intro):
            print("开场：%s" % intro_text, flush=True)
            subprocess.run(["paplay", intro], check=False)
        else:
            time.sleep(1.0)

        self.build_head_trajectory(selected)
        print("本次展示：第 %s 式（身体 + 头部联动）" % label, flush=True)
        self.head_on()
        self.t0 = time.monotonic()

        for name, title, wav in selected:
            if name == "SWEEP":
                self.play_epic(title, wav)
                print("  第十一式：横扫 + 收势，头部跟随腰轴", flush=True)
                self.sweep_with_head()
            elif name == "TURN_LEFT":
                print("\n  %s（%s）" % (title, name), flush=True)
                print("  腰部左转 + 身体颈轴同向左转，上半身静止", flush=True)
                self.turn_with_head(TURN_LEFT_KEYS, 0.46, 0.24, 0.50, 0.50, title, wav, tilt=0.14)
            elif name == "TURN_RIGHT":
                print("\n  %s（%s）" % (title, name), flush=True)
                print("  腰部右转 + 身体颈轴同向右转，上半身静止", flush=True)
                self.turn_with_head(TURN_RIGHT_KEYS, 0.24, 0.76, 0.50, 0.50, title, wav, tilt=-0.14)
            elif name == "QUICK_LEFT_FACE":
                print("\n  %s（%s）" % (title, name), flush=True)
                print("  快速左转头/腰到尽头，微微左歪头，再缓慢回正", flush=True)
                self.quick_left_face_form(title, wav)
            elif name == "QUICK_RIGHT_FACE":
                print("\n  %s（%s）" % (title, name), flush=True)
                print("  快速右转头/腰到尽头，微微右歪头，再缓慢回正", flush=True)
                self.quick_right_face_form(title, wav)
            elif name == "WAVE_OUT":
                print("\n  %s（%s）" % (title, name), flush=True)
                print("  双手身前外摆，头部连续正弦点头 3 次", flush=True)
                self.wave_out_form(title, wav)
            elif name in ("SWEEP_REVERSE", "SWEEP_REVERSE_R",
                          "RAISE_LEFT_FAST_RETURN", "RAISE_RIGHT_FAST_RETURN",
                          "RAISE_BOTH_FAST_RETURN"):
                keys = {
                    "SWEEP_REVERSE": SWEEP_REVERSE_KEYS,
                    "SWEEP_REVERSE_R": SWEEP_REVERSE_R_KEYS,
                    "RAISE_LEFT_FAST_RETURN": RAISE_LEFT_FAST_RETURN_KEYS,
                    "RAISE_RIGHT_FAST_RETURN": RAISE_RIGHT_FAST_RETURN_KEYS,
                    "RAISE_BOTH_FAST_RETURN": RAISE_BOTH_FAST_RETURN_KEYS,
                }[name]
                print("\n  %s（%s）" % (title, name), flush=True)
                print("  身体关键帧 + 头部全局连续曲线", flush=True)
                self.run_body_keys(keys, title, wav)
            elif name == "SIDE_FACE_NOD":
                print("\n  %s（%s）" % (title, name), flush=True)
                print("  双手静止；身体颈轴左右回眸 + 两次点头 + 微微侧倾", flush=True)
                self.side_face_nod_form(title, wav)
            elif name == "NOD":
                target = ACTIONS[name]["pose"]
                enter = any(abs(a - b) > 1e-6 for a, b in zip(self.body_current, target))
                print("\n  %s（%s）" % (title, name), flush=True)
                print("  双手保持静止；头部全局连续曲线", flush=True)
                self.hold_static_head(target, title, wav, enter_body=enter, leave_body=False)
            else:
                trend_yaw, pitch_start, trend_pitch = HEAD_PROFILE[name]
                print("\n  %s（%s）" % (title, name), flush=True)
                print("  头部趋势：yaw=%.2f，pitch %.2f→%.2f；全局连续曲线" % (
                    trend_yaw, pitch_start, trend_pitch), flush=True)
                self.hold_static_head(ACTIONS[name]["pose"], title, wav)

        # 最后 1.5 秒由全局曲线缓慢回中
        t_ret = time.monotonic()
        next_t = t_ret
        body0 = list(self.body_current)
        head0 = tuple(self.last_head)
        while rclpy.ok() and time.monotonic() - t_ret < 1.5:
            tt = time.monotonic() - t_ret
            body = [lerp(a, b, smooth(tt / 1.5)) for a, b in zip(body0, DEFAULT)]
            k = smooth(tt / 1.5)
            hy = lerp(head0[0], 0.5, k)
            hp = lerp(head0[1], 0.5, k)
            self.send(body, hy, hp)
            next_t += DT
            sleep = next_t - time.monotonic()
            if sleep > 0:
                time.sleep(sleep)
            else:
                next_t = time.monotonic()
        self.head_off()
        for p in self.procs:
            if p.poll() is None:
                try:
                    p.wait(timeout=4.0)
                except subprocess.TimeoutExpired:
                    p.kill()
        with open("/tmp/poem_body_head_gallery.csv", "w") as f:
            for t, v, hy, hp in self.log:
                f.write("%.4f,%s,%.3f,%.3f\n" % (
                    t, ",".join("%.3f" % x for x in v), hy, hp))
        print("\n第 %s 式全部完成，已交还头部自主控制。" % label, flush=True)


def main():
    ap = argparse.ArgumentParser(description="身体+头部联动动作展示")
    ap.add_argument("--forms", help="按原始编号选择，如 1,2,3,4,5,7,8")
    args = ap.parse_args()
    forms = None
    if args.forms:
        forms = []
        for part in args.forms.split(","):
            part = part.strip()
            if not part:
                continue
            try:
                idx = int(part)
            except ValueError:
                continue
            if 1 <= idx <= len(ORDER):
                forms.append(idx)
    rclpy.init()
    n = BodyHeadGallery()
    try:
        n.run(forms=forms)
    finally:
        n.destroy_node()
        rclpy.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
