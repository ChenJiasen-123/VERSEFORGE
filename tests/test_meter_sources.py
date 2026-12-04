import json,tempfile,unittest
from pathlib import Path
from poetry_agent.meter_sources import discover,http_json,form_name
class SourceTests(unittest.TestCase):
 def test_actual_fetches_are_cached_and_not_marked_verified(self):
  calls=[]
  def fetch(url,**kw):
   calls.append(url)
   if 'action=query' in url:return {'query':{'search':[]}}
   return {'parse':{'revid':123,'text':{'*':'<h4>天淨沙</h4><p>江平亭平遠上樹去殘平霞平韻</p>'}}}
  with tempfile.TemporaryDirectory() as d:
   a=discover({'title':'天净沙·夜渡'},fetch=fetch,cache_dir=Path(d))
   self.assertEqual(a['status'],'sources_found');self.assertIn('oldid=123',a['sources'][0]['url'])
   self.assertTrue(Path(a['sources'][0]['snapshot']).exists())
   self.assertNotIn('complete',a)
   n=len(calls);b=discover({'title':'天净沙·夜渡'},fetch=fetch,cache_dir=Path(d))
   self.assertEqual(n,len(calls));self.assertTrue(b['cache_hit'])
 def test_inspected_primary_source_is_reused_without_external_call(self):
  with tempfile.TemporaryDirectory() as d:
   r=discover({'title':'天净沙·江行'},cache_dir=Path(d))
   self.assertEqual(r['status'],'sources_found')
   self.assertEqual(r['sources'][0]['revision'],36629)
   self.assertEqual(r['retrieved_via'],'previously_inspected_primary_source')
 def test_untrusted_urls_are_rejected_before_network(self):
  for url in ['http://ccddb.net/api.php','https://127.0.0.1/private','https://example.com/']:
   with self.assertRaises(ValueError):http_json(url)
 def test_failure_is_recorded_without_invented_profile(self):
  def fetch(*a,**k):raise TimeoutError()
  with tempfile.TemporaryDirectory() as d:
   r=discover({'title':'天净沙·夜渡'},fetch=fetch,cache_dir=Path(d))
   self.assertEqual(r['status'],'lookup_failed');self.assertFalse(r['sources'])
