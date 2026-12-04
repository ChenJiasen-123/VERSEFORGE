#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stop/cleanup: 身体回默认位，头部偏移清零，交还自主控制。"""
import time
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from em_msgs.msg import MotorAction
from head_msgs.msg import HeadControl
from std_msgs.msg import Float32MultiArray

DEFAULT = [0.00, 0.11, 1.00, 0.23, 0.50, 0.50, 0.00, 0.01, 1.00, 0.06]


def main():
    rclpy.init()
    n = Node("poem_cleanup")
    qos = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE)
    body = n.create_publisher(MotorAction, "/body_action", qos)
    head = n.create_publisher(HeadControl, "/head_node/head_command", qos)
    offset = n.create_publisher(Float32MultiArray, "/head_node/choreo_offset", qos)

    m = MotorAction()
    m.convert = False
    m.data = DEFAULT
    for _ in range(30):
        body.publish(m)
        rclpy.spin_once(n, timeout_sec=0.0)
        time.sleep(1 / 30)

    off = Float32MultiArray()
    off.data = [0.0, 0.0, 0.0]
    offset.publish(off)

    h = HeadControl()
    h.task_name = "poem_cleanup"
    h.activate_control = "True"
    h.interrupt_level = "LOCAL"
    head.publish(h)

    time.sleep(0.3)
    n.destroy_node()
    rclpy.shutdown()
    print("cleanup done")


if __name__ == "__main__":
    main()
