import json,unittest
from poetry_agent.conversation import respond
class ConversationTests(unittest.TestCase):
 def test_explanation_keeps_poem_out_of_proposals_and_has_context(self):
  class Client:
   model='original-fixture'
   def complete(self,system,user,**kwargs):
    self.data=json.loads(user)
    return {'content':json.dumps({'reply':'末句以花瓣先落写孩子松手的动作。','proposal':None})}
  c=Client();context={'poem':{'title':'春归','lines':['花先散手空']}}
  messages=[{'role':'user','content':'末句什么意思？'}]
  r=respond(context,messages,c)
  self.assertIsNone(r['proposal']);self.assertEqual(c.data['context'],context)
  self.assertEqual(c.data['messages'],messages)
  self.assertEqual(r['model'],'original-fixture')
 def test_last_unadopted_proposal_is_available_for_meter_questions(self):
  class Client:
   model='fixture'
   def complete(self,*a,**kw):
    self.data=json.loads(a[1]);return {'content':json.dumps({'reply':'按工具报告说明','proposal':None})}
  c=Client();p={'title':'天净沙·江行','lines':['津头细浪孤篷，断芦寒雁疏钟，槽口微灯水东。','橹声初动，半江星影摇风。']}
  r=respond({},[{'role':'assistant','content':'新稿','proposal':p},{'role':'user','content':'核验上一首'}],c)
  self.assertEqual(c.data['rhythm_tool_report']['target_poem'],p)
  self.assertEqual(c.data['rhythm_tool_report']['line_lengths'],[6,6,6,4,6])
  self.assertFalse(r['rhythm_verification']['complete'])
 def test_invalid_proposal_is_not_treated_as_valid(self):
  class Client:
   model='fixture'
   def complete(self,*a,**k):return {'content':json.dumps({'reply':'改好了','proposal':{'title':'','lines':[]}})}
  with self.assertRaises(ValueError):respond({},[],Client())
