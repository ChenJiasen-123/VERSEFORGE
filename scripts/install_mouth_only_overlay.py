"""Run on the robot: add a versioned, leased mouth/body overlay.

Uses the existing motor node; does not replace head_node or its default design.
Backups + hashes are written before mutation. Restart em-head only when idle.
"""
from pathlib import Path
import argparse
import hashlib
import json
import time


def patch_node(text):
    if "verseforge_overlay" in text:
        raise ValueError("overlay already installed; inspect version before upgrading")
    pairs = [
        ("from em_msgs.msg import MotorAction", "from em_msgs.msg import MotorAction\nfrom std_msgs.msg import Float64MultiArray\nfrom em_head.verseforge_overlay import MouthBodyOverlay, MOUTH_TOPIC, BODY_TOPIC"),
        ("        self._body_target = None", "        self._body_target = None\n        self._vf_overlay = MouthBodyOverlay()"),
        ("            self._subscribe_actions()", "            self._subscribe_actions()\n            self._subscribe_vf_overlay()"),
        ("    def _on_head_action(self, msg):", '''    def _subscribe_vf_overlay(self):
        if self.head is None or self.body is None:
            raise RuntimeError("mouth-only overlay requires head and body")
        if len(self._motors(self.head)) != 32 or len(self._motors(self.body)) != 10:
            raise RuntimeError("mouth-only overlay requires reviewed head32/body10 mapping")
        if self._motors(self.body)[4].motor_name != "neck_yaw":
            raise RuntimeError("body channel 4 must be neck_yaw")
        self._vf_subs = [self.create_subscription(
            Float64MultiArray, topic,
            lambda msg, kind=kind: self._on_vf_overlay(kind, msg), _ACTION_QOS)
            for kind, topic in (("mouth", MOUTH_TOPIC), ("body", BODY_TOPIC))]
        self._log_info("VerseForge mouth-only v1 ready: autonomous head preserved; body neck excluded")

    def _on_vf_overlay(self, kind, msg):
        try:
            with self._target_lock:
                self._vf_overlay.update(kind, msg.data)
        except (TypeError, ValueError) as exc:
            self._log_warning("Rejected VerseForge overlay: " + str(exc))

    def _on_head_action(self, msg):'''),
        ("            body_target = None if self._body_target is None else list(self._body_target)", "            body_target = None if self._body_target is None else list(self._body_target)\n            head_target, body_target, skip = self._vf_overlay.compose(head_target, body_target)"),
        ("            self.body.set_body_action_by_normal(body_target, all_control=True, over_range=False)", "            self.body.set_body_action_by_normal(body_target, all_control=True, over_range=False, skip_indices=skip)"),
    ]
    for old, new in pairs:
        if text.count(old) != 1:
            raise ValueError("node patch context changed: " + old[:80])
        text = text.replace(old, new, 1)
    return text


def patch_body(text):
    old = '    def set_body_action_by_normal(self, target_list, all_control=False, over_range=False, mode="time", time_or_speed=None):'
    if text.count(old) != 1:
        raise ValueError("body signature changed")
    text = text.replace(old, old[:-2] + ", skip_indices=()):", 1)
    start = text.index("    def set_body_action_by_normal(")
    prefix, method = text[:start], text[start:]
    old = "        angle_list = []\n        motor_list = []"
    if method.count(old) < 1:
        raise ValueError("body motor-list context changed")
    method = method.replace(old, "        skip_indices = frozenset(skip_indices)\n        if not skip_indices.issubset(range(target_num)):\n            raise ValueError('invalid skipped motor index')\n" + old, 1)
    old = "            angle_list.append(self.body_motors[i].normal_to_angle(target_list[i]))"
    if method.count(old) < 1:
        raise ValueError("body dispatch context changed")
    method = method.replace(old, old + "\n            if i in skip_indices:\n                # No command, standby, or history update for the default-owned neck.\n                continue", 1)
    return prefix + method


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--em-root", type=Path, default=Path("/data/program/em"))
    ap.add_argument("--helper", type=Path, required=True)
    ap.add_argument("--check", action="store_true", help="validate patches without writing")
    args = ap.parse_args()
    root = args.em_root.resolve()
    installed = root / "ros2/install/em_head/lib/python3.10/site-packages/em_head"
    node = installed / "motor_controller_node.py"
    body = root / "controllers/body_controller.py"
    source = root / "ros2/src/em_head/em_head/motor_controller_node.py"
    if source.read_bytes() != node.read_bytes():
        raise ValueError("source/install node differ; inspect before patching")
    replacements = {node: patch_node(node.read_text()), source: patch_node(source.read_text()),
                    body: patch_body(body.read_text()),
                    installed / "verseforge_overlay.py": args.helper.read_text(),
                    source.parent / "verseforge_overlay.py": args.helper.read_text()}
    for path, content in replacements.items():
        compile(content, str(path), "exec")
    if args.check:
        print(json.dumps({"checked": True, "files": [str(p) for p in replacements]}))
        return
    backup = root / ("verseforge-mouth-backup-" + time.strftime("%Y%m%d-%H%M%S"))
    backup.mkdir()
    records = []
    for i, (path, content) in enumerate(replacements.items()):
        old = path.read_bytes() if path.exists() else None
        if old is not None:
            (backup / str(i)).write_bytes(old)
        records.append({"path": str(path), "backup": str(i) if old is not None else None,
                        "old_sha256": hashlib.sha256(old).hexdigest() if old is not None else None,
                        "new_sha256": hashlib.sha256(content.encode()).hexdigest()})
    (backup / "manifest.json").write_text(json.dumps(records, indent=2))
    for path, content in replacements.items():
        path.write_text(content)
    print(json.dumps({"backup": str(backup), "restart_required": "em-head.service", "files": records}))


if __name__ == "__main__":
    main()
