import http.client
import json
import tempfile
import threading
import time
from pathlib import Path
import unittest
from web_server import make_server


class WebTests(unittest.TestCase):
    def priority_fixture(self):
        self.session();identity='a'*32
        poem={'title':'已过验收','lines':['测试固定诗句']}
        option={'quote':'测试固定诗句','problem':'可提升','suggestion':'所选方向','preserve':'平仄清晰自然'}
        result={'mode':'workshop','poem':None,'task':{'genre':'modern','topic':'测试'},'iteration_number':1,
            'versions':[{'poem':poem,'panel_accepted':False},{'poem':poem,'panel_accepted':True,'panel':{'review':{'split_raw':{'craft':{'improvement_suggestions':[option,{**option,'suggestion':'未选方向'}]}}}}}]}
        with self.server.studio.connect() as db:
            db.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,?)',(identity,time.time(),'测试','panel_reviewing',json.dumps(result),None,'{}'))
        return identity,poem

    def test_each_version_can_be_adopted_without_overwriting_the_running_parent(self):
        identity,poem=self.priority_fixture()
        status,body,_=self.request('POST','/api/jobs/'+identity+'/adopt-version',{'version_index':0})
        selected=json.loads(body);self.assertEqual(status,200)
        self.assertEqual(selected['result']['poem'],poem);self.assertFalse(selected['result']['panel_accepted'])
        parent=self.server.studio.jobs(identity);self.assertEqual(parent['status'],'panel_reviewing');self.assertIsNone(parent['result']['poem'])
        _,_,chosen=self.server.studio.preview_poem(selected['id'],{});self.assertEqual(chosen,poem)
        conversation=self.server.studio.new_conversation(selected['id']);self.assertEqual(conversation['context']['poem'],poem)

    def test_only_selected_valid_improvements_from_an_accepted_version_are_forwarded(self):
        from unittest.mock import patch
        identity,poem=self.priority_fixture()
        with patch.object(self.server.studio.pool,'submit'):
            self.assertEqual(self.request('POST','/api/jobs/'+identity+'/improve',{'version_index':0,'suggestion_ids':['craft-improve-0']})[0],400)
            self.assertEqual(self.request('POST','/api/jobs/'+identity+'/improve',{'version_index':1,'suggestion_ids':['unknown']})[0],400)
            status,body,_=self.request('POST','/api/jobs/'+identity+'/improve',{'version_index':1,'suggestion_ids':['craft-improve-0']})
        self.assertEqual(status,202)
        request=self.server.studio.jobs(json.loads(body)['id'])['request'];previous=request['previous_round']
        self.assertEqual(previous['poem'],poem);self.assertEqual(len(previous['selected_improvements']),1)
        self.assertEqual(previous['selected_improvements'][0]['suggestion'],'所选方向')

    def test_history_handles_a_workshop_with_no_accepted_poem(self):
        self.session()
        with self.server.studio.connect() as db:
            db.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,?)',('f'*32,time.time(),'中秋七绝','panel_reviewing',json.dumps({'mode':'workshop','poem':None}),None,'{}'))
        status,body,_=self.request('GET','/api/jobs')
        self.assertEqual(status,200)
        self.assertIsNone(json.loads(body)[0]['title'])

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        def runner(prompt, genre, preference, previous, progress):
            progress('writing')
            return {'status': 'completed', 'poem': {'title': '测试诗', 'lines': ['题目：' + prompt]}}
        self.server = make_server(0, Path(self.folder.name) / 'jobs.sqlite', runner)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_port
        self.cookie = None
        self.csrf = None

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.server.studio.pool.shutdown(wait=True)
        self.thread.join()
        self.folder.cleanup()

    def request(self, method, path, data=None, headers=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        supplied = {'Content-Type': 'application/json'}
        if self.cookie: supplied['Cookie'] = self.cookie
        if self.csrf: supplied['X-CSRF-Token'] = self.csrf
        supplied.update(headers or {})
        connection.request(method, path, json.dumps(data).encode('utf-8') if data is not None else None, supplied)
        response = connection.getresponse()
        body, status, cookie = response.read(), response.status, response.getheader('Set-Cookie')
        connection.close()
        return status, body, cookie

    def session(self):
        status, body, cookie = self.request('GET', '/api/session')
        self.assertEqual(status, 200)
        self.cookie, self.csrf = cookie.split(';')[0], json.loads(body)['csrf']

    def test_page_is_served_but_source_and_secrets_are_not(self):
        self.assertEqual(self.request('GET', '/')[0], 200)
        for path in ('/.env', '/web_server.py', '/../.env', '/api/jobs'):
            self.assertIn(self.request('GET', path)[0], (401, 404))

    def test_paid_generation_requires_session_csrf_and_same_origin(self):
        self.assertEqual(self.request('POST', '/api/jobs', {'prompt': '雨后'})[0], 403)
        self.session()
        self.assertEqual(self.request('POST', '/api/jobs', {'prompt': '雨后'}, {'Origin': 'https://foreign.example'})[0], 403)
        self.assertEqual(self.request('POST', '/api/jobs', {'prompt': '雨后'}, {'X-CSRF-Token': 'invalid'})[0], 403)

    def test_host_rebinding_is_rejected(self):
        self.assertEqual(self.request('GET', '/api/session', headers={'Host': 'foreign.example'})[0], 403)

    def test_create_poll_and_history_retain_the_actual_result(self):
        self.session()
        status, body, _ = self.request('POST', '/api/jobs', {'prompt': '一场雨之后', 'genre': 'auto'})
        self.assertEqual(status, 202)
        identity = json.loads(body)['id']
        for _ in range(30):
            status, body, _ = self.request('GET', '/api/jobs/' + identity)
            job = json.loads(body)
            if job['status'] == 'completed': break
            time.sleep(.02)
        self.assertEqual(job['result']['poem']['lines'], ['题目：一场雨之后'])
        self.assertEqual(job['request']['prompt'], '一场雨之后')
        self.assertEqual(len(json.loads(self.request('GET', '/api/jobs')[1])), 1)

    def test_duel_selection_saves_choice_without_overwriting_drafts(self):
        self.session()
        identity = 'a' * 32
        draft = {'title': '原稿', 'lines': ['原句']}
        final = {'title': '修订稿', 'lines': ['修订句']}
        result = {'mode': 'duel', 'sides': {'qwen': {'draft': draft, 'final': final}}, 'poem': draft}
        with self.server.studio.connect() as db:
            db.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,?)',
                       (identity, time.time(), '测试题', 'completed', json.dumps(result), None, '{}'))
        status, body, _ = self.request('POST', '/api/jobs/' + identity + '/select', {'side': 'qwen', 'version': 'final'})
        self.assertEqual(status, 200)
        saved = json.loads(body)['result']
        self.assertEqual(saved['poem'], final)
        self.assertEqual(saved['sides']['qwen']['draft'], draft)
        self.assertEqual(saved['selected'], {'side': 'qwen', 'version': 'final'})
        self.assertEqual(self.request('POST', '/api/jobs/' + identity + '/select', {'side': 'missing'})[0], 400)
        self.assertEqual(self.request('POST', '/api/jobs/' + identity + '/select', {'side': 'qwen'}, {'X-CSRF-Token': 'wrong'})[0], 403)

    def test_teacher_approval_and_export_preserve_originals(self):
        self.session()
        identity='b'*32
        draft={'title':'学生原稿','lines':['原句']}
        result={'mode':'duel','sides':{'qwen':{'draft':draft}},'teaching':{'status':'pending','model':'teacher','feedback':{'revised':{'title':'改定','lines':['改句']},'revision_notes':['修改弱句']}}}
        with self.server.studio.connect() as db:
            db.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,?)',(identity,time.time(),'测试题','completed',json.dumps(result),None,'{}'))
        self.assertEqual(self.request('GET','/api/training/export')[1],b'')
        poem={'title':'用户改题','lines':['用户改句']}
        path='/api/jobs/'+identity+'/approve'
        self.assertEqual(self.request('POST',path,{'approved':True,'poem':poem},{'X-CSRF-Token':'wrong'})[0],403)
        status,body,_=self.request('POST',path,{'approved':True,'poem':poem,'note':'通过'})
        self.assertEqual(status,200)
        self.assertEqual(json.loads(body)['result']['sides']['qwen']['draft'],draft)
        exported=self.request('GET','/api/training/export')[1].decode()
        records=[json.loads(x) for x in exported.splitlines()]
        self.assertEqual(len(records),2)
        self.assertIn('用户改句',records[0]['output'])
        self.assertEqual(self.request('POST',path,{'approved':False,'poem':poem})[0],200)
        self.assertEqual(self.request('GET','/api/training/export')[1],b'')

    def test_conversation_context_persistence_and_explicit_adoption(self):
        from unittest.mock import patch
        self.session()
        identity='c'*32
        original={'title':'原作','lines':['花先散手空']}
        with self.server.studio.connect() as db:
            db.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,?)',(identity,time.time(),'春日归家','completed',json.dumps({'poem':original,'task':{'topic':'现代诗测试','genre':'modern'}}),None,'{}'))
        status,body,_=self.request('POST','/api/conversations',{'job_id':identity})
        self.assertEqual(status,201);cid=json.loads(body)['id']
        proposal={'title':'新题','lines':['新句']}
        answer={'reply':'可以这样改','proposal':proposal,'model':'fixture','raw_response':{'content':'audit'}}
        with patch('poetry_agent.conversation.respond',return_value=answer) as model:
            status,_,_=self.request('POST','/api/conversations/'+cid+'/messages',{'content':'请改末句'})
            self.assertEqual(status,202)
            for _ in range(50):
                state=json.loads(self.request('GET','/api/conversations/'+cid)[1])
                if state['status']=='idle':break
                time.sleep(.02)
        self.assertEqual(state['context']['poem'],original)
        self.assertEqual(state['messages'][0]['content'],'请改末句')
        self.assertNotIn('raw_response',state['messages'][-1])
        self.assertEqual(model.call_args[0][0]['poem'],original)
        mid=state['messages'][-1]['id']
        path='/api/conversations/'+cid+'/adopt'
        self.assertEqual(self.request('POST',path,{'message_id':mid},{'X-CSRF-Token':'wrong'})[0],403)
        status,body,_=self.request('POST',path,{'message_id':mid})
        self.assertEqual(status,200);adopted=json.loads(body)
        self.assertEqual(adopted['context']['poem'],proposal)
        self.assertEqual(adopted['versions'][0]['poem'],original)
        self.assertEqual(self.server.studio.jobs(identity)['result']['poem'],original)
        self.assertEqual(len(json.loads(self.request('GET','/api/conversations')[1])),1)

    def test_human_workshop_review_is_independent_of_meter_and_preserves_drafts(self):
        self.session();identity='d'*32
        original={'title':'原稿','lines':['原作句']};revision={'title':'候选','lines':['候选句']}
        result={'mode':'workshop','original':original,'poem':revision,'task':{'genre':'qu','topic':'小令'},
            'versions':[{'poem':original},{'poem':revision}],'recommended_index':1,'human_review':None}
        with self.server.studio.connect() as db:
            db.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,?)',(identity,time.time(),'古曲试题','completed',json.dumps(result),None,'{}'))
        path='/api/jobs/'+identity+'/review'
        self.assertEqual(self.request('POST',path,{'decision':'candidate','selected_index':1},{'X-CSRF-Token':'wrong'})[0],403)
        status,body,_=self.request('POST',path,{'decision':'original','comment':'原版更有余味'})
        self.assertEqual(status,200);r=json.loads(body)['result']
        self.assertEqual(r['human_review']['poem'],original)
        self.assertFalse(r['human_review']['rhythm_report']['complete'])
        self.assertEqual(r['poem'],revision);self.assertEqual(r['versions'][0]['poem'],original)
        examples=json.loads(self.request('GET','/api/workshop/calibration')[1])['examples']
        self.assertEqual(examples[0]['comment'],'原版更有余味')
        self.assertEqual(examples[0]['source'],'user_explicit_review')
        self.assertEqual(self.request('POST',path,{'decision':'candidate','selected_index':999})[0],400)
        status,body,_=self.request('POST',path,{'decision':'merge','poem':{'title':'合并稿','lines':['我的改句']},'comment':'保留双方所长'})
        self.assertEqual(status,200);r=json.loads(body)['result']
        self.assertEqual(len(r['human_review_history']),2)
        self.assertEqual(r['human_review']['poem']['title'],'合并稿')
        self.assertEqual(self.request('GET','/api/training/export')[1],b'')

    def test_workshop_route_calls_panel_workflow_and_retains_result(self):
        from unittest.mock import patch
        self.session()
        expected={'mode':'workshop','original':{'title':'初稿','lines':['原句']},'poem':{'title':'初稿','lines':['原句']},'versions':[],'human_review':None}
        with patch('poetry_agent.classical_workshop.run_workshop',return_value=expected) as run:
            status,body,_=self.request('POST','/api/jobs',{'prompt':'写一首古体诗','mode':'workshop','style_mode':'g08_classical'})
            self.assertEqual(status,202);identity=json.loads(body)['id']
            for _ in range(50):
                row=json.loads(self.request('GET','/api/jobs/'+identity)[1])
                if row['status']=='completed':break
                time.sleep(.02)
            self.assertEqual(row['result']['mode'],'workshop')
            self.assertIn('human_feedback',run.call_args.kwargs)
            self.assertIsNone(row['result']['human_review'])

    def test_bad_input_is_rejected_before_worker_submission(self):
        self.session()
        for data in ({'prompt': ''}, {'prompt': '诗', 'genre': 'invalid'}, {'prompt': ['not text']}):
            self.assertEqual(self.request('POST', '/api/jobs', data)[0], 400)

    def test_worker_failure_is_bounded_and_keeps_phase_without_raw_exception(self):
        def failing(*args, progress, **kwargs):
            progress('writing')
            raise RuntimeError('private-provider-response')
        self.server.studio.runner = failing
        self.session()
        identity = json.loads(self.request('POST', '/api/jobs', {'prompt': '夜雨'})[1])['id']
        for _ in range(30):
            _, body, _ = self.request('GET', '/api/jobs/' + identity)
            row = json.loads(body)
            if row['status'] == 'failed': break
            time.sleep(.02)
        self.assertEqual(row['result']['phase'], 'writing')
        self.assertNotIn('private-provider-response', body.decode('utf-8'))

    def test_queue_accepts_additional_jobs_while_one_is_running(self):
        release = threading.Event()
        def blocking(*args, progress, **kwargs):
            release.wait(5)
            return {'status': 'completed', 'poem': {'title': '测试', 'lines': ['测试']}}
        self.server.studio.runner = blocking
        self.session()
        try:
            for _ in range(4):
                self.assertEqual(self.request('POST', '/api/jobs', {'prompt': '夜雨'})[0], 202)
        finally:
            release.set()

    def test_iteration_route_requires_saved_feedback_and_protects_csrf(self):
        from unittest.mock import patch
        self.session();identity='e'*32
        poem={'title':'旧稿','lines':['旧句']}
        r={'mode':'workshop','original':poem,'poem':poem,'human_review':None}
        with self.server.studio.connect() as db:db.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,?)',(identity,time.time(),'题','completed',json.dumps(r),None,'{}'))
        path='/api/jobs/'+identity+'/iterate'
        self.assertEqual(self.request('POST',path,{},{'X-CSRF-Token':'bad'})[0],403)
        self.assertEqual(self.request('POST',path,{})[0],400)
        r['human_review']={'decision':'original','comment':'加大用典','poem':poem,'created':1}
        self.server.studio.update(identity,'completed',r)
        with patch.object(self.server.studio,'add',return_value='next') as add:
            status,body,_=self.request('POST',path,{})
        self.assertEqual(status,202);self.assertEqual(json.loads(body)['id'],'next')
        self.assertEqual(add.call_args.args[0]['previous_round']['feedback']['comment'],'加大用典')

    def test_public_login_protects_data_and_validates_origin(self):
        import os,hashlib
        from unittest.mock import patch
        salt='01'*16;hashed=hashlib.pbkdf2_hmac('sha256',b'test-only',bytes.fromhex(salt),100000).hex()
        with patch.dict(os.environ,{'VERSEFORGE_ACCESS_PASSWORD_HASH':'pbkdf2_sha256$100000$'+salt+'$'+hashed,'VERSEFORGE_PUBLIC_ORIGIN':'http://phone.test:18765'}):
            self.assertIn('访问口令',self.request('GET','/')[1].decode())
            self.assertEqual(self.request('GET','/api/session')[0],401)
            conn=http.client.HTTPConnection('127.0.0.1',self.port)
            conn.request('POST','/login',body='password=test-only',headers={'Host':'phone.test:18765','Origin':'http://evil.test','Content-Type':'application/x-www-form-urlencoded'})
            response=conn.getresponse();self.assertEqual(response.status,403);response.read();conn.close()
            conn=http.client.HTTPConnection('127.0.0.1',self.port)
            conn.request('POST','/login',body='password=test-only',headers={'Host':'phone.test:18765','Origin':'http://phone.test:18765','Content-Type':'application/x-www-form-urlencoded'})
            response=conn.getresponse();self.assertEqual(response.status,303);cookie=response.getheader('Set-Cookie');response.read();conn.close()
            self.assertIn('HttpOnly',cookie);self.cookie=cookie.split(';')[0]
            self.assertEqual(self.request('GET','/api/session')[0],200)
