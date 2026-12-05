import json
import unittest
from performance.audio_revision import marked_script, plan_adjustment

class RevisionTests(unittest.TestCase):
    def test_marked_breaks_and_text(self):
        lines, settings=marked_script('海风/轻轻吹来。//\n白马走过。', {})
        self.assertEqual(lines,['海风轻轻吹来。','白马走过。'])
        self.assertEqual([s['gap'] for s in settings['segments']],[0,.18,0])
    def test_invalid_break(self):
        for text in ['/海风','海风////','   ']:
            with self.assertRaises(ValueError):marked_script(text,{})
    def test_notes_are_controls_not_spoken(self):
        lines, settings=marked_script('海风吹来。',{})
        class Client:
            def complete(self,*args,**kw):
                return {'content':json.dumps({'settings':{'gain':.65},'summary':'音量调整为65%','unsupported':[]})}
        actual,note=plan_adjustment({'lines':lines},settings,'小声一点',client=Client())
        self.assertEqual(actual['gain'],.65)
        self.assertEqual(actual['segments'],settings['segments'])
    def test_model_cannot_rewrite_words(self):
        lines, settings=marked_script('海风吹来。',{})
        class Client:
            def complete(self,*args,**kw):
                return {'content':json.dumps({'settings':{},'segments':[{'text':'改写','gap':0}],'summary':'改好了','unsupported':[]})}
        with self.assertRaises(ValueError):plan_adjustment({'lines':lines},settings,'慢点',client=Client())

from unittest.mock import patch
from tests.test_recitation_options import AudioSettingsRoutesTests
from tests.test_audio_auditions import fake_batch
from performance.audio_auditions import write, fingerprint
from performance.recitation_options import normalize_options, PIPELINE_REVISION

class RevisionRouteTests(AudioSettingsRoutesTests):
    def test_edit_creates_separate_job_and_retry_is_idempotent(self):
        job=self.create();poem={'title':'旧稿','lines':['海风吹来']};bid='b'*32
        root=self.server.studio.auditions.root/bid;root.mkdir(parents=True)
        candidate=next(fake_batch(poem,root))
        write(root/'batch.json',{'id':bid,'job_id':job['id'],'status':'completed','poem_sha256':fingerprint(poem),'candidates':[candidate],'pipeline_revision':PIPELINE_REVISION,'settings':normalize_options({})})
        self.server.studio.update(job['id'],'completed',{'source':'user_import','poem':poem,'imported_audio_batch_id':bid})
        data={'parent_batch_id':bid,'parent_candidate_id':'cand001','revision_id':'c'*32,'marked_text':'海风轻轻吹来','adjustment_notes':'','audio_settings':{},'script_edited':True}
        with patch('performance.cangwu_audio.enabled',return_value=True),patch('performance.audio_auditions.render_configured_batch',side_effect=lambda p,f,o:fake_batch(p,f)):
            code, result,_=self.request('POST','/api/jobs/'+job['id']+'/audio-adjust',data)
            self.assertEqual(code,202,result)
            self.assertNotEqual(result['job']['id'],job['id'])
            self.assertEqual(result['job']['result']['poem']['lines'],['海风轻轻吹来'])
            self.assertEqual(self.wait_batch(result['batch']['id'])['status'],'completed')
            code,retry,_=self.request('POST','/api/jobs/'+job['id']+'/audio-adjust',data)
            self.assertEqual(code,202,retry)
            self.assertEqual(retry['job']['id'],result['job']['id'])
            self.assertEqual(self.server.studio.jobs(job['id'])['result']['poem'],poem)

class NativeGainTests(unittest.TestCase):
    def test_remote_pitch_output_is_not_used_for_clock(self):
        import tempfile, subprocess, sys, wave
        from pathlib import Path
        from performance.recitation_audio import GENERATE
        from performance.recitation_options import request_payload
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);script=root/'recitation.py';out=root/'take'
            script.write_text('import wave,array,pathlib\ndef generate(request,out):\n p=pathlib.Path(out)\n with wave.open(str(p/"full.wav"),"wb") as w:\n  w.setparams((1,2,22050,0,"NONE","not compressed"));w.writeframes(array.array("h",[1000,-1000]*100).tobytes())\n return {"params":{}}\n',encoding='utf-8')
            req=root/'request.json';req.write_text(json.dumps(request_payload(['海风'],{'gain':.65})),encoding='utf-8')
            subprocess.run([sys.executable,'-c',GENERATE,str(script),str(req),str(out)],check=True,capture_output=True)
            import array
            with wave.open(str(out/'full_out.wav')) as w:
                self.assertEqual(w.getnframes(),200)
                self.assertEqual(array.array('h',w.readframes(2)).tolist(),[650,-650])

class FinalAudioBindingTests(unittest.TestCase):
    def test_ctc_can_bind_verified_gain_audio(self):
        import tempfile
        from pathlib import Path
        from tests.test_ctc_gain_pipeline import CtcGainTests
        from performance.recitation_audio import publish_take
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);lines,raw,meta=CtcGainTests().fixture(root)
            raw['check']['audio_sha256']=meta['files']['full_out.wav']['sha256']
            (root/'source_timeline_chars.json').write_text(json.dumps(raw),encoding='utf-8')
            self.assertEqual(publish_take(root,lines,normalize_options({'voice':'dongqing'}),meta)['timeline_level'],'ctc')
