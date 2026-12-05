import http.client
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch, MagicMock

from web_server import make_server
from tests.test_generation_showcase import FixtureClient
from poetry_agent.generation_showcase import run_generation_showcase
from performance.preview_server import make_preview_server
from tests.test_generation_showcase import ANCHOR
from tests.test_classical_workshop import Client,outputs,ORIGINAL
from poetry_agent.classical_workshop import run_workshop


class FakePerformance:
    def __init__(self):self.rows={};self.calls=[]
    def get_workflow(self,identity):return self.rows.get(identity)
    def start_production_workflow(self,**kwargs):
        self.calls.append(kwargs);identity='wf-'+str(len(self.calls))
        self.rows[identity]={'id':identity,'job_id':kwargs['job_id'],'candidate_id':kwargs.get('candidate_id'),
            'status':'completed','percent':100,'program_dir':'fixture-program',
            'preview_url':'http://127.0.0.1:8766/?id=fixture&mode=local'}
        return identity


class AllInOneConsoleTests(unittest.TestCase):
    def test_classical_uses_training_expansion_without_replacing_upstream_review(self):
        with tempfile.TemporaryDirectory() as folder:
            client=Client([ANCHOR,*outputs()])
            result=run_workshop('写五言绝句，邻家留茶',client=client,directory=folder,expansion_enabled=True,max_rounds=0)
            self.assertEqual(result['expansion']['anchor'],ANCHOR)
            self.assertEqual(result['original'],ORIGINAL)
            self.assertEqual(len(result['rounds']),0)
            self.assertIn('panel',result['versions'][0])
            self.assertEqual(client.requests[1][1]['gen08_expansion']['anchor'],ANCHOR)
            self.assertEqual(client.requests[2][1]['gen08_expansion']['anchor'],ANCHOR)

    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.root=Path(self.folder.name)
        self.server=make_server(0,self.root/'studio.sqlite3')
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.cookie='';self.csrf=''
        _,session,cookie=self.request('GET','/api/session')
        self.cookie=cookie.split(';')[0];self.csrf=session['csrf']
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.server.studio.pool.shutdown(wait=True)
        self.thread.join();self.folder.cleanup()
    def request(self,method,path,data=None):
        conn=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=5)
        headers={'Content-Type':'application/json','Cookie':self.cookie,'X-CSRF-Token':self.csrf}
        conn.request(method,path,json.dumps(data) if data is not None else None,headers)
        response=conn.getresponse();body=response.read();cookie=response.getheader('Set-Cookie');status=response.status;conn.close()
        return status,json.loads(body),cookie
    def create(self):
        def run(prompt,preference,**kwargs):
            return run_generation_showcase(prompt,preference,client=FixtureClient(),directory=self.root/'generation',**kwargs)
        with patch('poetry_agent.generation_showcase.run_generation_showcase',side_effect=run):
            status,data,_=self.request('POST','/api/jobs',{'prompt':'一片树叶','genre':'modern',
                'style_mode':'g08_original','mode':'generation_showcase'})
            self.assertEqual(status,202)
            for _ in range(100):
                _,job,_=self.request('GET','/api/jobs/'+data['id'])
                if job['status'] in ('completed','failed'):break
                time.sleep(.02)
        self.assertEqual(job['status'],'completed');return job
    def test_default_modern_request_produces_21_and_preview_uses_exact_selected_poem(self):
        job=self.create();identity=job['id'];r=job['result']
        self.assertEqual(len(r['candidates']),21)
        self.assertTrue(job['request']['expansion_enabled']);self.assertFalse(job['request']['polish'])
        self.assertIn('expanding',[event['state'] for event in job['timeline']])
        status,selected,_=self.request('POST','/api/jobs/'+identity+'/select',{'candidate_id':'Gen04-2'})
        self.assertEqual(status,200);self.assertEqual(selected['result']['selected_candidate_id'],'Gen04-2')
        performance=FakePerformance();self.server.studio.performance=performance
        for _ in range(2):
            status,w,_=self.request('POST','/api/jobs/'+identity+'/preview',{'robot_mode':'live','password':'do-not-store'})
            self.assertEqual(status,202)
        self.assertEqual(len(performance.calls),1)
        call=performance.calls[0]
        self.assertEqual(call['poem'],selected['result']['poem'])
        self.assertEqual(call['options'],{'robot_mode':'build-only','mock':False})
        self.assertNotIn('password',call)
        status,_,_=self.request('POST','/api/jobs/'+identity+'/preview',{'candidate_id':'Gen03-1'})
        self.assertEqual(status,400)
    def test_preview_rebuilds_when_mouth_pipeline_changes(self):
        job=self.create();identity=job['id']
        performance=FakePerformance();self.server.studio.performance=performance
        self.assertEqual(self.request('POST','/api/jobs/'+identity+'/preview',{})[0],202)
        self.assertEqual(self.request('POST','/api/jobs/'+identity+'/preview',{})[0],202)
        self.assertEqual(len(performance.calls),1)
        with patch('web_server.MOUTH_PIPELINE_REVISION','updated-mouth-code'):
            self.assertEqual(self.request('POST','/api/jobs/'+identity+'/preview',{})[0],202)
            self.assertEqual(self.request('POST','/api/jobs/'+identity+'/preview',{})[0],202)
        self.assertEqual(len(performance.calls),2)
        self.assertEqual(performance.calls[0]['poem'],performance.calls[1]['poem'])

    def test_single_modern_request_uses_one_gen08_poem_without_showcase(self):
        poem={'title':'单首','lines':['山间只有一条路','我沿着它回家']}
        with patch('web_server.run_studio',return_value={'poem':poem,'style_engine':{'mode':'g08_original'}}) as single,patch('poetry_agent.generation_showcase.run_generation_showcase') as showcase:
            self.server.studio.runner=single
            status,data,_=self.request('POST','/api/jobs',{'prompt':'回家','genre':'modern','mode':'single','style_mode':'g08_original','expansion_enabled':True,'polish':False})
            self.assertEqual(status,202)
            for _ in range(100):
                _,job,_=self.request('GET','/api/jobs/'+data['id'])
                if job['status'] in ('completed','failed'):break
                time.sleep(.01)
            self.assertEqual(job['status'],'completed')
            self.assertEqual(job['result']['poem'],poem)
            self.assertNotIn('candidates',job['result'])
            self.assertEqual(single.call_args.kwargs['candidate_count'],1)
            self.assertEqual(single.call_args.kwargs['style_mode'],'g08_original')
            showcase.assert_not_called()

    def test_classical_defaults_require_automatic_panel_iteration_and_expansion(self):
        for polish in (True,False):
            kwargs={}
            def workshop(prompt,preference,**options):kwargs.update(options);return {'poem':{'title':'测试','lines':['山高月小']}}
            with self.subTest(polish=polish),patch('poetry_agent.classical_workshop.run_workshop',side_effect=workshop):
                status,data,_=self.request('POST','/api/jobs',{'prompt':'写一首古诗','mode':'workshop','style_mode':'g08_classical','polish':polish})
                for _ in range(100):
                    _,job,_=self.request('GET','/api/jobs/'+data['id'])
                    if job['status']=='completed':break
                    time.sleep(.01)
                self.assertTrue(kwargs['expansion_enabled']);self.assertEqual(kwargs['max_rounds'],3);self.assertEqual(kwargs['max_calls'],48)
    def test_ssh_credentials_are_transient_and_errors_are_redacted(self):
        secret='fixture-password-only'
        manager=MagicMock();manager.return_value.stdout='VERSEFORGE_SSH_READY'
        with patch('performance.robot_connection.ParamikoRunner',return_value=manager) as constructor:
            status,result,_=self.request('POST','/api/robot/check',{'host':'192.0.2.10','user':'robot','port':22,'password':secret})
            self.assertEqual(status,200);self.assertEqual(result['status'],'connected')
            self.assertEqual(constructor.call_args.args[1],secret)
        with patch('performance.robot_connection.ParamikoRunner',side_effect=RuntimeError('bad '+secret)):
            status,result,_=self.request('POST','/api/robot/check',{'host':'192.0.2.10','user':'robot','port':22,'password':secret})
            self.assertEqual(status,400);self.assertNotIn(secret,json.dumps(result))
        with self.server.studio.connect() as db:
            self.assertNotIn(secret,'\n'.join(db.iterdump()))
    def test_robot_play_requires_a_finished_preview_and_uses_transient_credentials(self):
        service=FakePerformance();self.server.studio.performance=service
        service.rows['ready']={'id':'ready','job_id':'fixture-job','status':'completed','program_dir':'fixture-program','candidate_id':'Gen04-2'}
        status,_,_=self.request('POST','/api/robot/play',{'host':'192.0.2.10','user':'robot','port':22,'password':'temporary-only','performance_id':'missing'})
        self.assertEqual(status,400)
        runner=MagicMock();runner.return_value.stdout='VERSEFORGE_SSH_READY'
        with patch('performance.robot_connection.ParamikoRunner',return_value=runner),patch('performance.robot_connection.RobotDeployer.prepare_playback'):
            status,_,_=self.request('POST','/api/robot/play',{'host':'192.0.2.10','user':'robot','port':22,'password':'temporary-only','performance_id':'ready'})
        self.assertEqual(status,202);self.assertEqual(service.calls[0]['options']['robot_mode'],'live')
        self.assertIs(service.calls[0]['ssh_runner'],runner)
        self.assertNotIn('transient_password',service.calls[0])
        with self.server.studio.connect() as db:self.assertNotIn('temporary-only','\n'.join(db.iterdump()))
    def test_stop_reuses_connected_ssh_without_password_or_work_queue(self):
        runner=MagicMock();runner.return_value.stdout='VERSEFORGE_SSH_READY'
        credentials={'host':'192.0.2.10','user':'robot','port':22,'password':'fixture-password'}
        with patch('performance.robot_connection.ParamikoRunner',return_value=runner) as connect:
            self.assertEqual(self.request('POST','/api/robot/check',credentials)[0],200)
            runner.close.assert_not_called()
            self.assertEqual(self.request('POST','/api/robot/check',{**credentials,'password':''})[0],200)
            runner.close.assert_not_called()
            status,session,_=self.request('GET','/api/session')
            self.assertEqual(session['robot_connection']['host'],'192.0.2.10')
            release=threading.Event();entered=threading.Event()
            def busy():entered.set();release.wait()
            task=self.server.studio.pool.submit(busy);self.assertTrue(entered.wait(2))
            try:
                with patch('performance.robot_connection.RobotDeployer.stop',return_value={'status':'remote_command_completed'}) as stop:
                    status,result,_=self.request('POST','/api/robot/stop',{})
                self.assertFalse(task.done())
            finally:release.set();task.result(timeout=2)
            self.assertEqual(status,200);self.assertEqual(result['status'],'stop_requested')
            stop.assert_called_once();connect.assert_called_once()
        self.assertTrue(next(iter(self.server.studio.robot_connections.values()))['cancel'].is_set())
    def test_stop_requires_connection_and_csrf(self):
        with patch('performance.robot_connection.RobotDeployer.stop') as stop:
            self.assertEqual(self.request('POST','/api/robot/stop',{})[0],400)
            token=self.csrf;self.csrf='invalid'
            self.assertEqual(self.request('POST','/api/robot/stop',{})[0],403)
            self.csrf=token;stop.assert_not_called()
    def test_stop_cannot_use_another_browser_sessions_connection(self):
        runner=MagicMock();runner.return_value.stdout='VERSEFORGE_SSH_READY'
        with patch('performance.robot_connection.ParamikoRunner',return_value=runner):
            self.request('POST','/api/robot/check',{'host':'192.0.2.10','user':'robot','port':22,'password':'fixture-password'})
        self.cookie='';self.csrf=''
        _,session,cookie=self.request('GET','/api/session')
        self.cookie=cookie.split(';')[0];self.csrf=session['csrf']
        with patch('performance.robot_connection.RobotDeployer.stop') as stop:
            self.assertEqual(self.request('POST','/api/robot/stop',{})[0],400)
            stop.assert_not_called()
    def test_stop_cancels_a_pending_play_before_it_can_clear_stop_and_start(self):
        service=FakePerformance();self.server.studio.performance=service
        service.rows['ready']={'id':'ready','job_id':'fixture','status':'completed','program_dir':'fixture-program'}
        runner=MagicMock();runner.return_value.stdout='VERSEFORGE_SSH_READY'
        credentials={'host':'192.0.2.10','user':'robot','port':22,'password':'fixture-password'}
        with patch('performance.robot_connection.ParamikoRunner',return_value=runner):
            self.request('POST','/api/robot/check',credentials)
        entry=next(iter(self.server.studio.robot_connections.values()))
        def stop_during_prepare(*args,**kwargs):entry['cancel'].set()
        with patch('performance.robot_connection.RobotDeployer.prepare_playback',side_effect=stop_during_prepare):
            status,result,_=self.request('POST','/api/robot/play',{**credentials,'password':'','performance_id':'ready'})
        self.assertEqual(status,400);self.assertIn('本次播放未启动',result['error'])
        self.assertEqual(service.calls,[])
    def test_preview_embeds_only_in_the_explicit_local_console(self):
        origin='http://127.0.0.1:'+str(self.server.server_port)
        preview=make_preview_server(self.root/'missing',0,programs_root=self.root/'programs',
            runtime_root=self.root/'runtime',embedding_origins=(origin,))
        thread=threading.Thread(target=preview.serve_forever,daemon=True);thread.start()
        try:
            conn=http.client.HTTPConnection('127.0.0.1',preview.server_port)
            conn.request('GET','/health');response=conn.getresponse();response.read()
            self.assertIn('frame-ancestors '+origin,response.getheader('Content-Security-Policy'))
            self.assertIsNone(response.getheader('X-Frame-Options'));conn.close()
        finally:preview.shutdown();preview.server_close();thread.join()

    def test_robot_play_uses_exact_timeline_program_id_when_switched(self):
        from performance.program import file_hash
        from tests.test_preview_server import create_program

        progs_root=self.root/'programs'
        progs_root.mkdir(parents=True,exist_ok=True)
        first_dir=progs_root/'first-program'
        second_dir=progs_root/'second-program'
        create_program(first_dir,title='旧排演音频')
        create_program(second_dir,title='时间轴新选中音频')
        second_id=file_hash(second_dir/'program_manifest.json')
        second_pcm=json.loads((second_dir/'program_manifest.json').read_text(encoding='utf-8'))['audio']['pcm_sha256']

        service=FakePerformance();service.programs_root=progs_root
        service.rows['wf-old']={'id':'wf-old','job_id':'job-old','candidate_id':'selected','status':'completed','program_dir':str(first_dir)}
        self.server.studio.performance=service
        runner=MagicMock();runner.return_value.stdout='VERSEFORGE_SSH_READY'
        credentials={'host':'192.0.2.10','user':'robot','port':22,'password':'fixture-password'}
        with patch('performance.robot_connection.ParamikoRunner',return_value=runner):
            self.request('POST','/api/robot/check',credentials)
        with patch('performance.robot_connection.RobotDeployer.prepare_playback',return_value={'status':'ok'}):
            status,result,_=self.request('POST','/api/robot/play',{**credentials,'password':'','performance_id':'wf-old','program_id':second_id,'audio_pcm_sha256':second_pcm})
            self.assertEqual(status,202,result)
            self.assertEqual(service.calls[-1]['existing_program_dir'],second_dir.resolve())
            bad_status,_,_=self.request('POST','/api/robot/play',{**credentials,'password':'','performance_id':'wf-old','program_id':'0'*64})
            self.assertEqual(bad_status,400)
            calls=len(service.calls)
            bad_status,error,_=self.request('POST','/api/robot/play',{**credentials,'password':'','performance_id':'wf-old','program_id':second_id,'audio_pcm_sha256':'0'*64})
            self.assertEqual(bad_status,400)
            self.assertIn('时间轴音频与待发送音频不一致',error['error'])
            self.assertEqual(len(service.calls),calls)


if __name__=='__main__':unittest.main()
