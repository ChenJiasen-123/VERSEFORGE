"""ROS-free last-stage mouth/body overlay, installed beside em_head's node.

Non-mouth head channels always come from the robot's existing head controller.
Two KEEP_LAST=1 ROS topics carry 12 mouth and 9 body normals respectively.
An empty array releases that overlay; a 0.5 s lease also releases on disconnect.
"""
import math
import time

MOUTH_CHANNELS = (12, 13, 14, 15, 16, 17, 18, 19, 21, 23, 24, 25)
BODY_CHANNELS = (0, 1, 2, 3, 5, 6, 7, 8, 9)
MOUTH_TOPIC = "/verseforge/mouth_only_v1"
BODY_TOPIC = "/verseforge/body_without_neck_v1"


class MouthBodyOverlay:
    def __init__(self, clock=time.monotonic, ttl=0.5):
        self.clock, self.ttl = clock, ttl
        self.mouth = self.body = None
        self.mouth_until = self.body_until = 0.0

    def update(self, kind, values):
        if kind not in ("mouth", "body"):
            raise ValueError("unknown overlay")
        channels = MOUTH_CHANNELS if kind == "mouth" else BODY_CHANNELS
        values = [float(v) for v in values]
        if values and (len(values) != len(channels) or any(
                not math.isfinite(v) or not 0 <= v <= 1 for v in values)):
            raise ValueError("invalid " + kind + " overlay")
        setattr(self, kind, values or None)
        setattr(self, kind + "_until", self.clock() + self.ttl if values else 0.0)

    def compose(self, head, body):
        now = self.clock()
        mouth_active = self.mouth is not None and now < self.mouth_until
        body_active = self.body is not None and now < self.body_until
        head = None if head is None else list(head)
        body = None if body is None else list(body)
        if mouth_active and head is not None:
            if len(head) != 32:
                raise ValueError("mouth overlay requires the reviewed 32-channel head")
            for index, value in zip(MOUTH_CHANNELS, self.mouth):
                head[index] = value
        if body_active and body is not None:
            if len(body) != 10:
                raise ValueError("body overlay requires the reviewed 10-channel body")
            for index, value in zip(BODY_CHANNELS, self.body):
                body[index] = value
        # Neutral is still a neck command: actually omit the motor from dispatch.
        skip = (4,) if mouth_active or body_active else ()
        return head, body, skip
