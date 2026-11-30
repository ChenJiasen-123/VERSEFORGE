import hashlib,importlib.util,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
SCRIPTS=ROOT/'recitation/scripts'
sys.path.insert(0,str(SCRIPTS))
from check_assets import verify
import face_director2


class RecitationAssetTests(unittest.TestCase):
    def test_packaged_voice_assets_match_recorded_bytes(self):
        lock=json.loads((ROOT/'recitation/configs/xiamu-assets.lock.json').read_text(encoding='utf-8'))
        self.assertEqual(verify(ROOT/'recitation',lock['files']),[])

    def test_audio_envelope_is_content_bound_and_needs_no_torch(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);audio=root/'audio.wav';audio.write_bytes(b'fixture audio')
            sha=hashlib.sha256(audio.read_bytes()).hexdigest();folder=root/'stage/envelopes';folder.mkdir(parents=True)
            (folder/(sha+'-30.json')).write_text(json.dumps({'audio_sha256':sha,'fps':30,'values':[0,.5,1]}))
            with patch.object(face_director2.paths,'ROOT',root),patch.dict(sys.modules,{'numpy':None,'torchaudio':None}):
                self.assertEqual(face_director2.envelope(audio,30),[0,.5,1])
                audio.write_bytes(b'changed voice')
                with self.assertRaises(ModuleNotFoundError):face_director2.envelope(audio,30)

    def test_corruption_is_not_a_valid_asset(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'sample';p.write_bytes(b'changed')
            self.assertEqual(verify(Path(d),[{'path':'sample','sha256':hashlib.sha256(b'original').hexdigest()}])[0]['error'],'hash_mismatch')

if __name__=='__main__':unittest.main()
