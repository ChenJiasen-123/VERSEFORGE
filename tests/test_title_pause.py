import json
import unittest
from performance.recitation_options import normalize_options, request_payload
from performance.audio_revision import plan_adjustment


class TitlePauseTests(unittest.TestCase):
    def test_title_pause_is_not_body_text_or_extra_title(self):
        class Client:
            def complete(self, system, user, **kw):
                data=json.loads(user)
                assert data['poem']['title']=='客舍夜听琴'
                assert 'title_pause_s' in system
                return {'content':json.dumps({'settings':{'title_pause_s':1},'summary':'标题后停顿一秒','unsupported':[]})}
        options,_=plan_adjustment({'title':'客舍夜听琴','lines':['孤灯照壁夜三更']},normalize_options({'voice':'dongqing'}),'标题说完后停顿一秒',client=Client())
        payload=request_payload(['孤灯照壁夜三更'],options,title='客舍夜听琴')
        segments=payload['overrides']['segments']
        self.assertEqual([s['text'] for s in segments],['客舍夜听琴','孤灯照壁夜三更'])
        self.assertAlmostEqual(segments[0]['gap']/2**(2/12),1)

    def test_xiamu_and_invalid_pauses(self):
        p=request_payload(['正文'],{'title_pause_s':1},title='题目')
        self.assertEqual(p['overrides']['segments'][0]['gap'],1)
        for value in [-1,3,True,float('nan')]:
            with self.assertRaises(ValueError):normalize_options({'title_pause_s':value})
