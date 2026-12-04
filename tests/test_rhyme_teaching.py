import hashlib,unittest,json
from pathlib import Path
from poetry_agent.rhyme_teaching import guide,DATA
from poetry_agent.conversation import respond
class GuideTests(unittest.TestCase):
 def test_original_is_preserved_and_compatibility_notes_are_separate(self):
  g=guide();self.assertIn('七、常见坑',g['document'])
  self.assertEqual(g['source_sha256'],hashlib.sha256((DATA/'rhyme-check-teaching.md').read_bytes()).hexdigest())
  self.assertTrue(any('subgroup' in x for x in g['local_compatibility_notes']))
 def test_agent_receives_real_document_with_local_guards(self):
  class Client:
   model='fixture'
   def complete(self,system,user,**kw):
    self.payload=json.loads(user);return {'content':json.dumps({'reply':'按文档结合实际工具核验。','proposal':None})}
  c=Client();respond({},[{'role':'user','content':'请参考韵律核验教学'}],c)
  self.assertEqual(c.payload['rhyme_teaching_reference']['source_sha256'],guide()['source_sha256'])
