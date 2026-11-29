import io,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from poetry_agent.client import DeepSeekClient
from experiments.classical_evolution.store import RunStore,RecordedClient

class ReasoningEffortTests(unittest.TestCase):
    def test_actual_provider_payload_and_receipt_include_explicit_effort(self):
        class Opener:
            def open(self,request,**kw):
                self.payload=json.loads(request.data)
                return io.BytesIO(json.dumps({'choices':[{'finish_reason':'stop','message':{'content':'{}'}}]}).encode())
        with patch.dict('os.environ',{'DEEPSEEK_API_KEY':'fixture','DEEPSEEK_BASE_URL':'https://api.deepseek.com'}):
            client=DeepSeekClient();opener=Opener()
            with patch('urllib.request.build_opener',return_value=opener):
                result=client.complete('s','u',10,thinking='enabled',reasoning_effort='low')
        self.assertEqual(opener.payload['reasoning_effort'],'low')
        self.assertEqual(result['request_settings']['reasoning_effort'],'low')
        with self.assertRaises(ValueError):client.complete('s','u',10,thinking='disabled',reasoning_effort='low')

    def test_recording_cache_distinguishes_reasoning_settings(self):
        class API:
            model='fixture';mock=True
            def complete(self,*args,**kwargs):self.settings=kwargs;return {'content':'{}'}
        with tempfile.TemporaryDirectory() as directory:
            store=RunStore(Path(directory),{'fixture':True});api=API();recorded=RecordedClient(api,store,max_calls=4,seconds=10)
            recorded.call('one','s',{},thinking='enabled',reasoning_effort='low')
            self.assertEqual(api.settings['reasoning_effort'],'low')
            self.assertEqual(store.load('calls/one.json')['request']['settings']['reasoning_effort'],'low')
            with self.assertRaises(ValueError):recorded.call('one','s',{},thinking='enabled',reasoning_effort='high')

if __name__=='__main__':unittest.main()
