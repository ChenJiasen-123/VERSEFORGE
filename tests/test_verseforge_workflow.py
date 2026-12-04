"""Comprehensive tests for VerseForge PowerShell workflow, GA matrix, reuse-first, 3D stage & error window."""
from __future__ import annotations

from http.cookies import SimpleCookie
import http.client
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from performance.console_progress import ConsoleProgressReporter
from performance.error_window import build_error_info, sanitize_error_text, show_error_exit_window
from performance.live_pipeline import find_reusable_program, run_live_pipeline
from performance.program import build_program, file_hash, load_program
from performance.robot_connection import RobotConnection, RobotDeployer, build_deployment
from poetry_agent.ga_matrix import run_ga_poem_matrix
from recitation.scripts.produce_sapi_program import produce_mock_program_audio
from verseforge_cli import main as cli_main
from verseforge_config import load_config, reset_config, update_config
from performance.workbench_server import make_server

REPO_ROOT = Path(__file__).resolve().parents[1]


class VerseForgeWorkflowTests(unittest.TestCase):
    def test_cli_help_and_config_rejects_secrets(self):
        buf = io.StringIO()
        with self.assertRaises(SystemExit) as cm:
            with patch("sys.stdout", buf):
                cli_main(["--help"])
        self.assertEqual(cm.exception.code, 0)
        help_text = buf.getvalue()
        self.assertIn("studio", help_text)
        self.assertIn("run", help_text)
        self.assertIn("play", help_text)
        self.assertIn("config", help_text)

        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "vf_cfg.json"
            with self.assertRaises(ValueError):
                update_config(["api_key=secret"], path=cfg_path)
            with self.assertRaises(ValueError):
                update_config(["ssh_password=1234"], path=cfg_path)
            updated = update_config(["ga_generations=4", "robot_mode=live", "host=192.168.65.123"], path=cfg_path)
            self.assertEqual(updated["ga_generations"], 4)
            self.assertEqual(updated["robot_mode"], "live")
            self.assertEqual(load_config(cfg_path)["host"], "192.168.65.123")
            reset_val = reset_config(cfg_path)
            self.assertEqual(reset_val["ga_generations"], 3)

    def test_ga_matrix_evolves_all_generations_and_preserves_all_candidates(self):
        events = []
        matrix = run_ga_poem_matrix(
            "冬夜独自走过铁轨旁的旧巷",
            genre="modern",
            style_mode="rpe_v6",
            generations=3,
            population_size=3,
            mock=True,
            progress_cb=events.append,
        )
        self.assertEqual(matrix["status"], "awaiting_selection")
        self.assertEqual(matrix["generations"], 3)
        self.assertEqual(matrix["population_size"], 3)
        self.assertEqual(matrix["total_candidates"], 9)
        self.assertEqual(len(matrix["rows"]), 3)
        self.assertEqual(len(matrix["candidates_by_id"]), 9)

        # Gen 1 is init; Gen 2 & 3 include crossover (C1) and mutation (C2, C3) with parent lineage
        g1 = matrix["rows"][0]["candidates"]
        g2 = matrix["rows"][1]["candidates"]
        self.assertTrue(all(c["operator"] == "init" for c in g1))
        self.assertEqual(g2[0]["operator"], "crossover")
        self.assertEqual(len(g2[0]["parents"]), 2)
        self.assertEqual(g2[1]["operator"], "mutation")
        self.assertEqual(len(g2[1]["parents"]), 1)

        cand_events = [e for e in events if e.get("event") == "ga_candidate"]
        self.assertEqual(len(cand_events), 9)
        self.assertEqual(cand_events[-1]["percent"], 98)

        out = io.StringIO()
        err = io.StringIO()
        reporter = ConsoleProgressReporter(stream=out, err_stream=err)
        for ev in events:
            reporter.on_ga_event(ev)
        reporter.print_ga_matrix_summary(matrix)
        console_txt = out.getvalue()
        self.assertIn("[1/5 诗歌遗传矩阵]", console_txt)
        self.assertIn("G3-C3", console_txt)
        self.assertIn("多代遗传算法候选矩阵总览", console_txt)

    def test_mock_audio_build_and_smart_reuse_skips_rebuild(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            programs_root = tmp_path / "programs"
            programs_root.mkdir()
            wd1 = tmp_path / "run-1"
            (wd1 / "creation").mkdir(parents=True)
            poem_obj = {"title": "雪夜孤舟", "lines": ["江风吹冷月", "孤舟系石桥", "夜深霜色重", "一灯照寒潮"]}
            poem1 = wd1 / "creation" / "poem.json"
            poem1.write_text(json.dumps({"poem": poem_obj, **poem_obj}, ensure_ascii=False), encoding="utf-8")

            prog1_out = programs_root / "run-1"
            res1 = run_live_pipeline(
                work_dir=wd1,
                poem_path=poem1,
                program_out=prog1_out,
                genre="gushi",
                voice_engine="mock",
                mode="simulate",
                fast_simulate=True,
                telemetry=tmp_path / "telemetry.jsonl",
                mock_choreography=True,
                programs_root=programs_root,
            )
            self.assertEqual(res1["status"], "completed")
            self.assertFalse(res1["reused_program"])
            self.assertTrue(res1["signal_verification"]["dispatched_verified"])
            loaded = load_program(Path(res1["program_dir"]))
            self.assertGreater(len(loaded["face"]["frames"]), 10)

            # Second run with the SAME poem in a brand-new work_dir should reuse prog1_out without rebuilding!
            wd2 = tmp_path / "run-2"
            (wd2 / "creation").mkdir(parents=True)
            poem2 = wd2 / "creation" / "poem.json"
            poem2.write_text(json.dumps({"poem": poem_obj, **poem_obj}, ensure_ascii=False), encoding="utf-8")

            matched = find_reusable_program(poem_obj["title"], poem_obj["lines"], programs_root)
            self.assertIsNotNone(matched)
            self.assertEqual(matched[0], prog1_out.resolve())

            stage_events = []
            res2 = run_live_pipeline(
                work_dir=wd2,
                poem_path=poem2,
                program_out=programs_root / "run-2",
                genre="gushi",
                voice_engine="mock",
                mode="simulate",
                fast_simulate=True,
                telemetry=tmp_path / "telemetry.jsonl",
                mock_choreography=True,
                programs_root=programs_root,
                progress_cb=stage_events.append,
            )
            self.assertTrue(res2["reused_program"])
            self.assertEqual(Path(res2["program_dir"]).resolve(), prog1_out.resolve())
            audio_skipped = [e for e in stage_events if e["stage"] == "audio" and e["state"] == "skipped"]
            self.assertTrue(audio_skipped)

            # Direct zero-build dispatch via existing_program_dir
            wd3 = tmp_path / "run-3"
            res3 = run_live_pipeline(
                work_dir=wd3,
                existing_program_dir=prog1_out,
                mode="simulate",
                fast_simulate=True,
                telemetry=tmp_path / "telemetry.jsonl",
            )
            self.assertTrue(res3["reused_program"])
            self.assertTrue(res3["signal_verification"]["dispatched_verified"])

    def test_workbench_to_3d_display_stage_and_signal_dispatch_http_e2e(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            programs_root = tmp_path / "programs"
            programs_root.mkdir()
            runtime_root = tmp_path / "runtime"
            runtime_root.mkdir()
            opened_windows = []

            def fake_opener(url, *, title="", window_mode="app", width=1380, height=900):
                opened_windows.append({"url": url, "title": title, "window_mode": window_mode})
                return {"opened": True, "method": "fake", "url": url}

            server = make_server(
                0,
                database=tmp_path / "studio.sqlite3",
                mock_mode=True,
                allow_gui=False,
                window_mode="app",
                error_window=False,
                preview_port=0,
                programs_root=programs_root,
                runtime_root=runtime_root,
                work_root=tmp_path / "work",
                window_opener=fake_opener,
                error_presenter=lambda *a, **kw: {"shown": False},
            )
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            port = server.server_port

            try:
                # 1. Establish session + CSRF
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", "/api/session")
                resp = conn.getresponse()
                raw = resp.read()
                self.assertEqual(resp.status, 200)
                cookie_header = resp.getheader("Set-Cookie")
                cookie = SimpleCookie()
                cookie.load(cookie_header)
                cookie_val = f"verseforge={cookie['verseforge'].value}"
                csrf = json.loads(raw)["csrf"]
                conn.close()

                def req(method, path, body=None):
                    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    headers = {"Cookie": cookie_val, "X-CSRF-Token": csrf}
                    if body is not None:
                        headers["Content-Type"] = "application/json"
                        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
                    else:
                        payload = None
                    c.request(method, path, body=payload, headers=headers)
                    r = c.getresponse()
                    data = r.read()
                    c.close()
                    return r.status, json.loads(data)

                # 2. Submit Step 1 GA matrix job
                st, created = req("POST", "/api/jobs", {
                    "prompt": "雪夜孤舟",
                    "genre": "modern",
                    "style_mode": "rpe_v6",
                    "ga_matrix": True,
                    "ga_generations": 3,
                    "ga_population": 3,
                    "mock": True,
                })
                self.assertEqual(st, 202)
                job_id = created["id"]

                job = None
                for _ in range(80):
                    _, job = req("GET", f"/api/jobs/{job_id}")
                    if job["status"] == "awaiting_selection":
                        break
                    time.sleep(0.05)
                self.assertEqual(job["status"], "awaiting_selection")
                self.assertEqual(job["result"]["total_candidates"], 9)

                # 3. User selects a non-default candidate G2-C2 and triggers production + 3D stage popup + signal dispatch
                st, prod = req("POST", f"/api/jobs/{job_id}/produce", {
                    "candidate_id": "G2-C2",
                    "robot_mode": "simulate",
                    "voice_engine": "mock",
                    "fast_simulate": True,
                    "mock": True,
                })
                self.assertEqual(st, 202)
                wf_id = prod["workflow_id"]

                wf = None
                for _ in range(120):
                    _, wf = req("GET", f"/api/workflows/{wf_id}")
                    if wf["status"] in ("completed", "failed"):
                        break
                    time.sleep(0.05)
                self.assertEqual(wf["status"], "completed", wf.get("error_report"))
                self.assertTrue(wf["signal_verification"]["dispatched_verified"])
                self.assertGreater(wf["signal_verification"]["counts"]["audio_chunks"], 0)
                self.assertGreater(wf["signal_verification"]["counts"]["face"], 0)
                self.assertGreater(wf["signal_verification"]["counts"]["body"], 0)

                # 4. Verify 3D Display Stage window was auto-popped with ?id=<program_id>&mode=robot
                self.assertTrue(opened_windows)
                popup_url = opened_windows[0]["url"]
                self.assertIn(f"id={wf['program_id']}", popup_url)
                self.assertIn("mode=robot", popup_url)

                # 5. Verify 3D Display Stage HTTP server serves the built program & telemetry
                p_port = server.studio.actual_preview_port
                pc = http.client.HTTPConnection("127.0.0.1", p_port, timeout=5)
                pc.request("GET", f"/api/program?id={wf['program_id']}")
                pr = pc.getresponse()
                self.assertEqual(pr.status, 200)
                pr.read()
                pc.request("GET", "/api/runtime?after=0")
                rr = pc.getresponse()
                runtime_data = json.loads(rr.read())
                pc.close()
                self.assertIsNotNone(runtime_data["session"])
                self.assertEqual(runtime_data["session"]["program_id"], wf["program_id"])

                # 6. Verify /api/programs lists it and /api/programs/dispatch reuses it with ZERO rebuild!
                st, progs = req("GET", "/api/programs")
                self.assertEqual(st, 200)
                self.assertEqual(len(progs["programs"]), 1)
                st, disp = req("POST", "/api/programs/dispatch", {
                    "program_id": wf["program_id"],
                    "robot_mode": "simulate",
                    "fast_simulate": True,
                })
                self.assertEqual(st, 202)
                self.assertTrue(disp["reused_program"])
                wf2 = None
                for _ in range(80):
                    _, wf2 = req("GET", f"/api/workflows/{disp['workflow_id']}")
                    if wf2["status"] in ("completed", "failed"):
                        break
                    time.sleep(0.05)
                self.assertEqual(wf2["status"], "completed")
                self.assertTrue(wf2["reused_program"])
                self.assertTrue(wf2["signal_verification"]["dispatched_verified"])
            finally:
                server.studio.close_preview_server()
                server.shutdown()
                server.server_close()
                server.studio.pool.shutdown(wait=False, cancel_futures=True)

    def test_live_ssh_signal_dispatch_streams_hal_feedback_and_verifies(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            pkg = tmp_path / "pkg"
            poem_file = tmp_path / "poem.json"
            poem_file.write_text(json.dumps({"title": "松风", "lines": ["松风吹石阶", "清月照寒溪"]}, ensure_ascii=False), encoding="utf-8")
            audio_dir = tmp_path / "audio"
            produce_mock_program_audio(poem_file, audio_dir, genre="gushi")
            project = tmp_path / "project.json"
            project.write_text(json.dumps({
                "schema": "vf-program-project-1",
                "title": "松风",
                "poem": str(poem_file),
                "audio": str(audio_dir / "robot_16k.wav"),
                "face_timeline": str(audio_dir / "face_timeline.json"),
                "body_profile": str((REPO_ROOT / "examples" / "body-profile-sdk.json").resolve()),
                "body_program": str((REPO_ROOT / "examples" / "body-program-jianggan.json").resolve()),
                "hardware": {"reviewed_for_hardware": False},
            }, ensure_ascii=False), encoding="utf-8")
            # Build simple minimal program using empty body clips so anchors don't fail on 2 lines
            (tmp_path / "body.json").write_text(json.dumps({"neck_owner": "face", "clips": []}), encoding="utf-8")
            proj_data = json.loads(project.read_text(encoding="utf-8"))
            proj_data["body_program"] = str(tmp_path / "body.json")
            # Add cue starting at t=0
            tl = json.loads((audio_dir / "face_timeline.json").read_text(encoding="utf-8"))
            tl["cues"] = [{"kind": "preset", "name": "自然", "t": 0.0, "duration": 0.5, "intensity": 0.2}]
            (audio_dir / "face_timeline.json").write_text(json.dumps(tl, ensure_ascii=False), encoding="utf-8")
            project.write_text(json.dumps(proj_data, ensure_ascii=False), encoding="utf-8")
            build_program(project, pkg, overwrite=True)
            program_id = file_hash(pkg / "program_manifest.json")

            def fake_run(command, **kwargs):
                if kwargs.get("input"):
                    payload = json.loads(kwargs["input"].decode("utf-8"))
                    out = json.dumps({"status": "uploaded", "release": payload["release"]})
                    return subprocess.CompletedProcess(command, 0, stdout=out.encode("utf-8"), stderr=b"")
                return subprocess.CompletedProcess(command, 0, stdout="ready", stderr="")

            class FakePopen:
                def __init__(self, command, **kwargs):
                    lines = [
                        json.dumps({"schema": "vf-runtime-event-1", "session_id": "s-live-1", "program_id": program_id, "mode": "live_ros2", "transport": "native_ros2", "elapsed_s": 0.0, "duration_s": 3.0, "time_utc": "2026-12-01T12:00:00Z", "event": "started"}) + "\n",
                        json.dumps({"schema": "vf-runtime-event-1", "session_id": "s-live-1", "program_id": program_id, "mode": "live_ros2", "elapsed_s": 1.2, "duration_s": 3.0, "time_utc": "2026-12-01T12:00:01Z", "event": "hal_feedback", "feedback_kind": "service_receipt", "command": "head_command"}) + "\n",
                        json.dumps({"schema": "vf-runtime-event-1", "session_id": "s-live-1", "program_id": program_id, "mode": "live_ros2", "elapsed_s": 1.5, "duration_s": 3.0, "time_utc": "2026-12-01T12:00:02Z", "event": "progress", "counts": {"audio_chunks": 15, "face": 45, "body": 1}}) + "\n",
                        json.dumps({"schema": "vf-runtime-event-1", "session_id": "s-live-1", "program_id": program_id, "mode": "live_ros2", "elapsed_s": 3.0, "duration_s": 3.0, "time_utc": "2026-12-01T12:00:03Z", "event": "finished", "status": "dispatched", "counts": {"audio_chunks": 30, "face": 90, "body": 1}}) + "\n",
                    ]
                    self.stdout = io.StringIO("".join(lines))

                def poll(self):
                    return 0

                def wait(self, timeout=None):
                    return 0

            streamed = []
            cfg = RobotConnection("192.168.65.123")
            deployer = RobotDeployer(cfg, run=fake_run, popen=FakePopen, telemetry=tmp_path / "tel.jsonl", on_event=streamed.append)
            dep = build_deployment(pkg)
            up = deployer.upload(dep)
            ck = deployer.check(dep, program=True)
            pl = deployer.play(dep, allow_unreviewed_safe=True)

            self.assertEqual(up["status"], "uploaded")
            self.assertEqual(ck["status"], "remote_command_completed")
            self.assertEqual(pl["status"], "remote_command_completed")
            self.assertEqual(pl["runtime_status"], "dispatched")
            self.assertTrue(any(e.get("event") == "hal_feedback" for e in streamed))

    def test_error_exit_window_sanitizes_secrets_and_writes_report(self):
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "sk-supersecret123456"}):
            info = build_error_info(
                stage="live_play",
                message="DeepSeek HTTP 401 Bearer sk-supersecret123456 password=mysecretpw",
                exit_code=2,
                logs=["token=sk-supersecret123456"],
            )
            self.assertNotIn("sk-supersecret123456", info["summary"])
            self.assertNotIn("mysecretpw", info["summary"])
            self.assertNotIn("sk-supersecret123456", sanitize_error_text("\n".join(info["logs"])))
            self.assertTrue(info["suggestions"])

            with tempfile.TemporaryDirectory() as tmp:
                wd = Path(tmp) / "err-wd"
                res = show_error_exit_window(info, allow_gui=False, work_dir=wd)
                self.assertFalse(res["shown"])
                self.assertTrue((wd / "error_report.json").is_file())
                saved = json.loads((wd / "error_report.json").read_text(encoding="utf-8"))
                self.assertEqual(saved["stage"], "live_play")
                self.assertNotIn("sk-supersecret123456", json.dumps(saved))


if __name__ == "__main__":
    unittest.main()
