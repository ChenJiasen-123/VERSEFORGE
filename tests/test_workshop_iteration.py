import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from web_server import Studio

class IterationTests(unittest.TestCase):
 def test_requires_human_review_and_snapshots_feedback_in_new_job(self):
  with tempfile.TemporaryDirectory() as d:
   studio=Studio(Path(d)/'db.sqlite')
   poem={'title':'旧稿','lines':['诗句']}
   result={'mode':'workshop','original':poem,'poem':poem,'iteration_number':2,'human_review':None}
   with studio.connect() as db:db.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,?)',('old',1,'题','completed',json.dumps(result),None,json.dumps({'preference':'温暖'})))
   with self.assertRaises(ValueError):studio.next_workshop('old')
   result['human_review']={'decision':'original','comment':'不用再写两次箸；加大用典','poem':poem,'created':2}
   studio.update('old','completed',result)
   snapshot=studio.jobs('old')['result']
   with patch.object(studio,'add',return_value='new') as add:
    self.assertEqual(studio.next_workshop('old'),'new')
   data=add.call_args.args[0]
   self.assertEqual(data['previous_round']['iteration_number'],3)
   self.assertEqual(data['previous_round']['feedback']['comment'],result['human_review']['comment'])
   self.assertEqual(data['previous_round']['poem'],poem)
   self.assertEqual(studio.jobs('old')['result'],snapshot)
   studio.pool.shutdown()
