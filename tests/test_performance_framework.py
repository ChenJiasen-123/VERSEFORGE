import copy
import json
from pathlib import Path
import tempfile
import unittest

from performance import (
    BaseUpperLimbBackend,
    LLMChoreographer,
    RuleChoreographer,
    StagePipeline,
    load_poem_packet,
    register_upper_limb_backend,
    validate_score,
    verify_stage_bundle,
)
from performance.modalities.face import DryRunFaceTransport as FaceRecorder
from performance.modalities.upper_limb import DryRunUpperLimbTransport as LimbRecorder


def _sample_studio_modern_output() -> dict:
    """Simulated VF-StyleEngine `run_studio` output with RPE-GA v6 stanza breaks & expand_v1 anchor."""
    return {
        "status": "completed",
        "protocol": "studio-0.9",
        "poem": {
            "title": "夜班后的铁轨",
            "lines": [
                "铁门把下班的人吐向雾里",
                "扳手还在工具袋里发烫",
                "",
                "露水沿着枕木一寸寸漫上来",
                "谁也没有回头看那盏信号灯？",
                "",
                "铁门在身后慢慢合拢",
            ],
        },
        "brief": {
            "genre": "modern",
            "selected_direction": 0,
            "expression_options": [
                {
                    "experience": "交接时刻身体余温与清晨冷雾的对峙",
                    "movement": "从掌心余温推进到枕木露水，最后归于铁门闭合",
                    "rhetoric": "白描节制",
                    "allusion_load": "不用典",
                    "removable_explanation": "不解释辛劳",
                    "present_detail": "发烫的扳手与漫上枕木的露水",
                }
            ],
        },
        "expansion_output": {
            "enabled": True,
            "mode": "expand_v1",
            "adopted_anchor": {
                "entry_anchor": "工具袋里发烫的扳手",
                "world_scale": "站场旷野与清晨大雾",
                "stance_and_relation": "俯身向脚下大地低语",
                "arc_turn": "从器具余温沉入铁门闭合的寂静",
            },
        },
        "style_engine": {
            "mode": "rpe_v4",
            "prompt_version": "v6",
            "final_diagnostics": {
                "attribution": {"label": "beidao", "confidence": 0.72},
            },
        },
    }


class PerformanceFrameworkTests(unittest.TestCase):
    def test_studio_modern_poem_intake_and_upstream_signals(self):
        raw = _sample_studio_modern_output()
        packet = load_poem_packet(raw)

        self.assertEqual(packet.genre, "modern")
        self.assertEqual(packet.source_protocol, "studio-0.9")
        # 7 raw lines (with 2 empty stanza separators) -> 5 spoken lines across 3 stanzas
        self.assertEqual(len(packet.raw_lines), 7)
        self.assertEqual(len(packet.spoken_lines), 5)
        self.assertEqual([s.stanza_index for s in packet.spoken_lines], [0, 0, 1, 1, 2])
        self.assertEqual(
            [s.is_stanza_end for s in packet.spoken_lines],
            [False, True, False, True, True],
        )

        # Upstream modern-poetry reference harvested automatically
        self.assertEqual(packet.upstream_ref.stance_and_relation, "俯身向脚下大地低语")
        self.assertEqual(packet.upstream_ref.attribution_label, "beidao")
        self.assertTrue(packet.upstream_ref.line_cues[0]["unpunctuated_break"])
        self.assertTrue(packet.upstream_ref.line_cues[3]["is_question"])

    def test_choreographer_maps_modern_upstream_signals_to_three_tracks(self):
        packet = load_poem_packet(_sample_studio_modern_output())
        score = RuleChoreographer().plan(packet)

        self.assertEqual(score.rhythm_profile, "solemn")  # from beidao attribution
        self.assertEqual(score.global_tone, "俯身向脚下大地低语")

        # Line 0 is unpunctuated mid-stanza -> sustain intonation + carry_over upper-limb retract
        l0 = score.line_scores[0]
        self.assertEqual(l0.voice.intonation, "sustain")
        self.assertEqual(l0.upper_limb.retract_mode, "carry_over")
        # Downward stance bias applied to opening gaze pitch (-0.04 + -0.08 = -0.12)
        self.assertLess(l0.face.gaze_pitch, -0.08)

        # Line 1 ends stanza 0 -> full_neutral retract & longer pause than line 0
        l1 = score.line_scores[1]
        self.assertEqual(l1.upper_limb.retract_mode, "full_neutral")
        self.assertGreater(l1.voice.gap_after_ms, l0.voice.gap_after_ms)

        # Line 3 has '?' -> rise intonation
        self.assertEqual(score.line_scores[3].voice.intonation, "rise")

    def test_end_to_end_pipeline_compile_gate_and_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            pipeline = StagePipeline(voice_backend="mock")
            bundle = pipeline.compile(_sample_studio_modern_output(), tmp)

            self.assertTrue(bundle.gate.passed, msg=f"Gate failed: {bundle.gate.issues}")
            self.assertTrue((Path(tmp) / "bundle_manifest.json").exists())
            self.assertTrue((Path(tmp) / "performance_score.json").exists())
            self.assertTrue((Path(tmp) / "tracks" / "face_track.json").exists())
            self.assertTrue((Path(tmp) / "tracks" / "upper_limb_track.json").exists())

            face_tx = FaceRecorder()
            limb_tx = LimbRecorder()
            result = pipeline.dispatch(
                bundle, face_transport=face_tx, upper_limb_transport=limb_tx, realtime=False, fps=10.0
            )
            self.assertEqual(result["status"], "dispatched")
            self.assertEqual(face_tx.sent_frames, result["frames_sent"])
            self.assertEqual(limb_tx.sent_frames, result["frames_sent"])

    def test_classical_polyphone_bridges_preserve_display_text(self):
        classical = {
            "title": "秋夜",
            "genre": "qijue",
            "lines": [
                "更声欲尽火微红",
                "细雨侵阶湿旧裳",
                "莫忘桥西霜更重",
                "灯前细字不成行",
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            ssml_pipe = StagePipeline(voice_backend="sapi_ssml")
            b_ssml = ssml_pipe.compile(classical, Path(tmp) / "ssml")
            self.assertTrue(b_ssml.gate.passed)
            ssml_content = Path(b_ssml.voice.extra_files["ssml"]).read_text(encoding="utf-8")
            self.assertIn('alias="旧常"', ssml_content)
            self.assertEqual(b_ssml.score.line_scores[1].display_text, "细雨侵阶湿旧裳")

            cosy_pipe = StagePipeline(voice_backend="cosyvoice_config")
            b_cosy = cosy_pipe.compile(classical, Path(tmp) / "cosy")
            self.assertTrue(b_cosy.gate.passed)
            cfg = json.loads(Path(b_cosy.voice.extra_files["cosyvoice_config"]).read_text(encoding="utf-8"))
            self.assertEqual(cfg["display_lines"][3], "灯前细字不成行")
            self.assertEqual(cfg["lines"][3], "灯前细字不成杭")

    def test_gate_rejects_text_tampering_and_excessive_joint_velocity(self):
        with tempfile.TemporaryDirectory() as tmp:
            pipeline = StagePipeline(voice_backend="mock")
            bundle = pipeline.compile(_sample_studio_modern_output(), tmp)

            # 1. Text tampering fails score validation
            tampered_score = copy.deepcopy(bundle.score)
            tampered_score.line_scores[0].display_text = "被篡改的诗句"
            with self.assertRaises(ValueError):
                validate_score(bundle.poem, tampered_score)

            # 2. Excessive upper-limb jump fails safety gate
            bad_limb = copy.deepcopy(bundle.upper_limb)
            bad_limb.keyframes[1].t = bad_limb.keyframes[0].t + 0.05
            bad_limb.keyframes[1].duration = 0.05
            bad_limb.keyframes[1].positions = [1.0] * len(bad_limb.channels)
            report = verify_stage_bundle(bundle.poem, bundle.score, bundle.voice, bundle.face, bad_limb)
            self.assertFalse(report.passed)
            self.assertIn("upper_limb:joint_velocity_limit_exceeded", report.issues)

    def test_custom_modality_plugin_registration(self):
        class CustomArmBackend(BaseUpperLimbBackend):
            backend_id = "custom_test_arm"

            def compile_track(self, score, clock):
                from performance.modalities.upper_limb import DefaultUpperLimbBackend
                track = DefaultUpperLimbBackend().compile_track(score, clock)
                track.backend = self.backend_id
                return track

            def sample_frame(self, track, t):
                return [0.5] * len(track.channels)

        register_upper_limb_backend("custom_test_arm", CustomArmBackend)
        with tempfile.TemporaryDirectory() as tmp:
            pipe = StagePipeline(voice_backend="mock", upper_limb_backend="custom_test_arm")
            bundle = pipe.compile(_sample_studio_modern_output(), tmp)
            self.assertTrue(bundle.gate.passed)
            self.assertEqual(bundle.upper_limb.backend, "custom_test_arm")

    def test_llm_choreographer_falls_back_cleanly_on_invalid_output(self):
        class BrokenClient:
            def complete(self, *args, **kwargs):
                return {"content": "not-json"}

        packet = load_poem_packet(_sample_studio_modern_output())
        score = LLMChoreographer(BrokenClient(), fallback_to_rule=True).plan(packet)
        self.assertEqual(score.body_sha256, packet.body_sha256)
        self.assertEqual(len(score.line_scores), len(packet.spoken_lines))


if __name__ == "__main__":
    unittest.main()
