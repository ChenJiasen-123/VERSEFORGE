import hashlib, json, time, wave
from threading import Event
from unittest.mock import patch
from tests.test_all_in_one_console import AllInOneConsoleTests, FakePerformance

def fake_batch(poem, folder):
    for i in range(1, 4):
        cid=f"cand00{i}"
        take=folder/cid
        take.mkdir()
        wav=take/"robot_16k.wav"
        with wave.open(str(wav),"wb") as s:
            s.setparams((1,2,16000,0,"NONE","not compressed"))
            s.writeframes(bytes((i,0))*16000)
        sha=hashlib.sha256(wav.read_bytes()).hexdigest()
        (take/"audio_report.json").write_text(json.dumps({
            "voice":"xiamu-poetry","engine":"IndexTTS-2.5","audio_sha256":sha,
            "model_revision":"xiamu-e1-20261202","execution_backend":"cangwu-ssh-cuda"}))
        (take/"face_timeline.json").write_text(json.dumps({"audio":wav.name,"duration":1.,
            "lines":poem["lines"],"onsets":[i/len(poem["lines"]) for i in range(len(poem["lines"]))],
            "ends":[(i+.9)/len(poem["lines"]) for i in range(len(poem["lines"]))]}))
        yield {"id":cid,"duration_s":1.0,"timeline_level":"line","audio_sha256":sha}

class AudioRouteTest(AllInOneConsoleTests):
    def test_build_uses_exact_selected_audio(self):
        job=self.create()
        start="/api/jobs/"+job["id"]
        release=Event()
        self.addCleanup(release.set)
        def stream(poem,folder):
            for candidate in fake_batch(poem,folder):
                yield candidate
                if candidate["id"]=="cand002" and not release.wait(10):
                    raise RuntimeError("test timed out")
        with patch("performance.cangwu_audio.enabled",return_value=True), patch("performance.audio_auditions.render_batch",side_effect=stream):
            code,batch,_=self.request("POST", start+"/audio-batch",{"candidate_id":"Gen04-2"})
            self.assertEqual(code,202)
            for _ in range(100):
                code,row,_=self.request("GET","/api/audio-batches/"+batch["id"])
                if len(row["candidates"])>=2:break
                time.sleep(.02)
            self.assertEqual(row["status"],"running")
            self.assertEqual(len(row["candidates"]),2)
            svc=FakePerformance(); self.server.studio.performance=svc
            keys={"audio_batch_id":batch["id"],"audio_candidate_id":"cand002"}
            code,_,_=self.request("POST",start+"/preview",dict(keys,candidate_id="Gen04-1"))
            self.assertEqual(code,400)
            code,result,_=self.request("POST",start+"/preview",dict(keys,candidate_id="Gen04-2"))
            self.assertEqual(code,202,result)
            self.assertEqual(svc.calls[0]["options"]["audio_dir"].name,"cand002")
            release.set()
            for _ in range(100):
                _,row,_=self.request("GET","/api/audio-batches/"+batch["id"])
                if row["status"]!="running":break
                time.sleep(.02)
            self.assertEqual(row["status"],"completed")
            self.assertEqual(len(row["candidates"]),3)

    def test_acceptance_starts_audio_but_revision_comments_do_not(self):
        from tests.test_classical_workshop import ORIGINAL, PLAN
        from uuid import uuid4
        jid=uuid4().hex
        result={"mode":"workshop","versions":[{"poem":ORIGINAL}],"poem":ORIGINAL,
                "original":ORIGINAL,"recommended_index":0,"task":{**PLAN,"genre":"gushi"}}
        with self.server.studio.connect() as db:
            db.execute("INSERT INTO jobs VALUES(?,?,?,?,?,?,?)",
                       (jid,time.time(),"试听测试","completed",json.dumps(result),None,'{}'))
        endpoint="/api/jobs/"+jid+"/review"
        with patch("performance.cangwu_audio.enabled",return_value=True),patch.object(
                self.server.studio.auditions,"start",return_value={"id":"fixture","status":"running"}) as start:
            code,review,_=self.request("POST",endpoint,{"decision":"revise","selected_index":0,"comment":"继续打磨"})
            self.assertEqual(code,200,review)
            self.assertNotIn("audio_batch",review)
            start.assert_not_called()
            code,review,_=self.request("POST",endpoint,{"decision":"original","selected_index":0})
            self.assertEqual(code,200,review)
            self.assertEqual(review["audio_batch"]["id"],"fixture")
            start.assert_called_once_with(jid,ORIGINAL)

    def test_switching_audio_candidates_calls_backend_even_when_cangwu_disabled(self):
        job=self.create()
        start="/api/jobs/"+job["id"]
        def stream(poem,folder):
            yield from fake_batch(poem,folder)
        with patch("performance.cangwu_audio.enabled",return_value=True), patch("performance.audio_auditions.render_batch",side_effect=stream):
            code,batch,_=self.request("POST",start+"/audio-batch",{"candidate_id":"Gen04-2"})
            self.assertEqual(code,202)
            for _ in range(100):
                _,row,_=self.request("GET","/api/audio-batches/"+batch["id"])
                if row["status"]=="completed":break
                time.sleep(.02)
        svc=FakePerformance(); self.server.studio.performance=svc
        with patch("performance.cangwu_audio.enabled",return_value=False):
            c1,r1,_=self.request("POST",start+"/preview",{"candidate_id":"Gen04-2","audio_batch_id":batch["id"],"audio_candidate_id":"cand001"})
            c2,r2,_=self.request("POST",start+"/preview",{"candidate_id":"Gen04-2","audio_batch_id":batch["id"],"audio_candidate_id":"cand002"})
            self.assertEqual(c1,202,r1)
            self.assertEqual(c2,202,r2)
            self.assertNotEqual(r1["id"],r2["id"])
            self.assertEqual([c["options"]["audio_dir"].name for c in svc.calls],["cand001","cand002"])

    def test_accepts_eighteen_line_poem_and_reports_readable_limit_error(self):
        from performance.audio_auditions import render_batch
        long_poem={"title":"海边","lines":[f"第{i}句短诗" for i in range(1,19)]}
        with patch("performance.cangwu_audio.config_path") as mock_cfg:
            mock_cfg.side_effect=RuntimeError("reached_remote_step")
            with self.assertRaisesRegex(RuntimeError,"reached_remote_step"):
                list(render_batch(long_poem,self.root if hasattr(self,"root") else None))
        too_many={"title":"超长","lines":[f"第{i}句" for i in range(1,66)]}
        job=self.create()
        start="/api/jobs/"+job["id"]
        self.server.studio.update(job["id"],"completed",{"poem":too_many,"checks":{"issues":[]}})
        with patch("performance.cangwu_audio.enabled",return_value=True):
            code,batch,_=self.request("POST",start+"/audio-batch",{})
            self.assertEqual(code,202)
            for _ in range(100):
                _,row,_=self.request("GET","/api/audio-batches/"+batch["id"])
                if row["status"]!="running":break
                time.sleep(.02)
            self.assertEqual(row["status"],"failed")
            self.assertIn("1–64 句",row["error"])
