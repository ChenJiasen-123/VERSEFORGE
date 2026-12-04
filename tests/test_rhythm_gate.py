import unittest
from poetry_agent.rhythm_gate import audit
class RhythmGateTests(unittest.TestCase):
 def test_unknown_curve_has_no_fake_pass(self):
  r=audit({'title':'天净沙·夜渡','lines':['一二三四五六']*3+['一二三四','一二三四五六']})
  self.assertFalse(r['complete']);self.assertIn('中原音韵韵部与读音',r['not_checked'])
 def test_free_verse_does_not_require_classical_meter(self):
  self.assertTrue(audit({'title':'夜','lines':['灯还亮着']},{'genre':'modern'},'现代诗，不押韵')['complete'])
  self.assertFalse(audit({'title':'夜','lines':['灯还亮着']},{'genre':'modern'},'现代诗，要求押韵')['complete'])
 def test_old_report_cannot_certify_changed_body(self):
  a=audit({'title':'甲','lines':['山']});b=audit({'title':'甲','lines':['水']})
  self.assertNotEqual(a['body_sha256'],b['body_sha256'])
 def test_unsupported_ci_remains_pending(self):
  r=audit({'title':'鹧鸪天·夜','lines':['一句']},{'topic':'夜','genre':'ci','ci_open':True})
  self.assertFalse(r['complete']);self.assertEqual(r['status'],'pending')
