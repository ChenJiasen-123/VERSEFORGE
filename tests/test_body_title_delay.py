import unittest
from pathlib import Path
from performance.program import defer_body_until_text
from performance.form_catalog import load_catalog, expand_form_program, CatalogError


class TitleDelayTests(unittest.TestCase):
    def test_real_contiguous_forms_survive_spoken_title(self):
        plan = {'clips': [dict(kind='form', form_id=str(n), at=t, duration_s=d)
                          for n,t,d in [(1,0,7),(9,7,7),(12,14,4.833562)]]}
        fixed = defer_body_until_text(plan, {}, 4.22, 18.8335625)
        self.assertEqual([c['at'] for c in fixed['clips']], [4.22,11.22,18.22])
        self.assertEqual([c['duration_s'] for c in fixed['clips'][:2]], [7,7])
        self.assertLessEqual(sum([18.22,fixed['clips'][2]['duration_s']]),18.8335625)
        self.assertEqual(plan['clips'][0]['at'],0)
        catalog = load_catalog(Path(__file__).resolve().parents[1]/'poem_action_package/manifest/actions.json')
        body,_ = expand_form_program(fixed,catalog,{},18.8335625,max_amplitude=None)
        for a,b in zip(body['clips'],body['clips'][1:]):
            self.assertLessEqual(a['at']+a['duration_s'],b['at']+1e-5)

    def test_already_delayed_plan_is_not_shifted_twice(self):
        plan = {'clips':[dict(kind='form',form_id='9',at=4.22,duration_s=7)]}
        self.assertEqual(defer_body_until_text(plan,{},4.22,18.8),plan)

    def test_true_overlap_is_not_hidden(self):
        catalog = load_catalog(Path(__file__).resolve().parents[1]/'poem_action_package/manifest/actions.json')
        plan={'clips':[dict(kind='form',form_id='1',at=0,duration_s=7),
                       dict(kind='form',form_id='9',at=6,duration_s=7)]}
        fixed=defer_body_until_text(plan,{},1,18.8)
        with self.assertRaises(CatalogError):
            expand_form_program(fixed,catalog,{},18.8)
