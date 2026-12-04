import json,unittest
from poetry_agent.teaching import teach,samples
class TeacherTests(unittest.TestCase):
 def test_teacher_feedback_needs_explicit_approval_for_export(self):
  class Client:
   model='teacher-test'
   def complete(self,*a,**k):return {'content':json.dumps({'strengths':['有细节'],'issues':['结尾重复'],'revision_notes':['删去重复'],'revised':{'title':'新题','lines':['新正文']}})}
  r={'sides':{'original':{'draft':{'title':'教师','lines':['教师正文']}},'qwen':{'draft':{'title':'学生','lines':['学生正文']}}}}
  r['teaching']=teach('题目',r,Client())
  self.assertEqual(samples('题目',r),[])
  r['teaching']['status']='approved';out=samples('题目',r)
  self.assertEqual(len(out),2);self.assertIn('新正文',out[0]['output']);self.assertNotIn('教师正文',out[0]['output'])
  r['teaching']['status']='rejected';self.assertEqual(samples('题目',r),[])
 def test_missing_student_is_rejected(self):
  with self.assertRaises(ValueError):teach('题',{'sides':{}})
