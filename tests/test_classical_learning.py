import json,unittest
from poetry_agent.classical_learning import library,references,overlap
from poetry_agent.conversation import respond
class LearningTests(unittest.TestCase):
 def test_600_real_works_and_named_retrieval(self):
  self.assertEqual(len(library()),600)
  r=references('学习近试上张水部的寄托手法')
  self.assertIn('近试上张水部',[x['title'] for x in r['works']])
  self.assertIn('真实古典作品',r['policy'])
 def test_copied_line_is_reported(self):
  r=overlap({'lines':['床前看月光，']})
  self.assertEqual(r['status'],'needs_review')
  self.assertIn('静夜思',[x['title'] for x in r['matches']])
 def test_copied_chat_proposal_is_not_adoptable(self):
  class Client:
   model='fixture'
   def complete(self,*a,**kw):
    self.payload=json.loads(a[1])
    return {'content':json.dumps({'reply':'候选','proposal':{'title':'新题','lines':['床前看月光','疑是地上霜']}})}
  c=Client();r=respond({},[{'role':'user','content':'写首新诗'}],c)
  self.assertIsNone(r['proposal'])
  self.assertTrue(r['reference_overlap']['matches'])
  self.assertEqual(len(c.payload['learning_references']),4)
