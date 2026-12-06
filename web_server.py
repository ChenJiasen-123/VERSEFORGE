"""Loopback-only studio server; no third-party runtime dependencies."""
import argparse
import hashlib
import base64
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from uuid import uuid4
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent / 'var/studio-deps'))
from poetry_agent.client import load_env, DeepSeekClient
from poetry_agent.aesthetics import failure_code
from poetry_agent.studio import run_studio, STUDIO_PROTOCOL

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / 'web'
from performance.mouth_program import SCHEMA as MOUTH_SCHEMA

# Captured at process startup so a later CLI invocation can reject a stale server.
MOUTH_PIPELINE_REVISION = hashlib.sha256(b'\0'.join(
    (ROOT / rel).read_bytes()
    for rel in (
        'performance/mouth_program.py',
        'performance/program.py',
        'performance/program_planner.py',
        'performance/form_catalog.py',
        'performance/body_program.py',
        'performance/live_pipeline.py',
        'performance/audio_auditions.py',
        'performance/recitation_audio.py',
        'performance/ctc_timeline.py',
        'performance/recitation_options.py',
        'performance/audio_revision.py',
        'performance/cangwu_audio.py',
        'performance/preview_server.py',
        'performance/workbench_server.py',
        'performance/robot_connection.py',
        'performance/robot_runtime.py',
        'performance/robot_mouth_overlay.py',
        'web/app.js',
        'web/index.html',
        'web/style.css',
        'poetry_agent/classical_workshop.py',
        'poetry_agent/data/classical-panel-prompts.json',
        'performance/preview_web/app.js',
    )
)).hexdigest()


class Studio:
    def __init__(self, database, runner=run_studio):
        self.database, self.runner = Path(database), runner
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.pool = ThreadPoolExecutor(max_workers=1)
        from performance.audio_auditions import Auditions
        self.audition_pool = ThreadPoolExecutor(max_workers=1)
        self.auditions = Auditions(self.database, self.audition_pool)
        self.tokens = {}
        self.login_failures = {}
        self.performance = None
        self.preview_origins = ()
        self.robot_connections = {}
        self.robot_lock = threading.Lock()
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, created REAL, prompt TEXT, status TEXT, result TEXT, error TEXT, request TEXT)')
            if 'request' not in {row[1] for row in db.execute('PRAGMA table_info(jobs)')}:
                db.execute('ALTER TABLE jobs ADD COLUMN request TEXT')
            db.execute('CREATE TABLE IF NOT EXISTS conversations(id TEXT PRIMARY KEY, created REAL, job_id TEXT, context TEXT, messages TEXT, versions TEXT, status TEXT, error TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS job_events(job_id TEXT, created REAL, state TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS showcase_previews(cache_key TEXT PRIMARY KEY, workflow_id TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS sessions(identity TEXT PRIMARY KEY, created REAL)')
            self.tokens = {row[0]: secrets.token_urlsafe(32) for row in db.execute('SELECT identity FROM sessions')}
            db.execute("UPDATE conversations SET status='idle', error='服务曾重启，上次对话未完成，可以重新发送。' WHERE status='responding'")
            for identity,raw in db.execute("SELECT id,result FROM jobs WHERE status NOT IN ('completed','failed','awaiting_selection')").fetchall():
                # Other console instances may still own a running workshop.
                if (json.loads(raw or '{}')).get('mode')!='workshop':
                    db.execute("UPDATE jobs SET status='failed',error='服务曾重启，请重新生成。' WHERE id=?",(identity,))

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.database)
        try:
            with db:
                yield db
        finally:
            db.close()

    def update(self, identity, state, result=None, error=None):
        with self.connect() as db:
            old=db.execute('SELECT status FROM jobs WHERE id=?',(identity,)).fetchone()
            if old and old[0]!=state:
                db.execute('INSERT INTO job_events VALUES(?,?,?)',(identity,time.time(),state))
            db.execute('UPDATE jobs SET status=?, result=COALESCE(?,result), error=? WHERE id=?',
                       (state, json.dumps(result, ensure_ascii=False) if result is not None else None, error, identity))

    def add(self, data):
        with self.lock, self.connect() as db:
            identity = uuid4().hex
            db.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,?)', (identity, time.time(), data['prompt'], 'queued', None, None, json.dumps(data, ensure_ascii=False)))
            db.execute('INSERT INTO job_events VALUES(?,?,?)',(identity,time.time(),'queued'))
        self.pool.submit(self.work, identity, data)
        return identity

    def work(self, identity, data):
        phase = 'queued'
        def progress(state, partial=None):
            nonlocal phase
            phase = state
            self.update(identity, state, partial)
        try:
            if data.get('mode') == 'generation_showcase':
                from poetry_agent.generation_showcase import run_generation_showcase
                result=run_generation_showcase(data['prompt'],data.get('preference',''),progress=progress,
                    expansion_enabled=data.get('expansion_enabled',True),polish=data.get('polish',False))
            elif data.get('mode') == 'workshop':
                from poetry_agent.classical_workshop import run_workshop
                result=run_workshop(data['prompt'],data.get('preference',''),progress=progress,human_feedback=self.feedback_examples(),previous_round=data.get('previous_round'),expansion_enabled=data.get('expansion_enabled',True),max_rounds=3,max_calls=48)
            elif data.get('mode') == 'duel':
                from poetry_agent.duel import run_duel
                result = run_duel(data['prompt'], data['genre'], data['preference'],
                                  data.get('previous'), progress=progress, style_mode=data.get('style_mode', 'rpe_v6'), qwen_mode=data.get('qwen_mode', 'agent'))
            else:
                options = {'independent_editor': False,'candidate_count':1,'allow_revision':data.get('polish',False),'style_mode':data.get('style_mode', 'g08_classical'),'expansion_mode':'expand_v1' if data.get('expansion_enabled',True) else 'none'} if self.runner is run_studio else {}
                result = self.runner(data['prompt'], data['genre'], data['preference'], data.get('previous'),
                                     progress=progress, **options)
            self.update(identity, 'completed', result)
        except Exception as error:
            if data.get('mode') == 'workshop':
                old=self.jobs(identity)
                partial=(old or {}).get('result') or {}
                if partial.get('original'):
                    partial.update(status='partial',panel_error=str(error)[:350])
                    self.update(identity,'completed',partial)
                else:self.update(identity,'failed',result=partial,error=str(error)[:350])
                return
            if data.get('mode') == 'duel':
                self.update(identity, 'failed', error=str(error)[:400])
                return
            code = failure_code(error)
            messages = {'output_length': '这次创作超出输出上限，请重试或缩短样题。',
                        'workflow_budget_exhausted':'本次创作已达到总预算，未能完成初稿。',
                        'service_error': '创作服务暂时未能完成请求，请稍后再试。'}
            self.update(identity, 'failed', result={'failure_code': code, 'phase': phase},
                        error=messages.get(code, '这次题目理解或生成未完成，请重试。'))

    def feedback_examples(self):
        examples=[]
        with self.connect() as db:
            rows=db.execute("SELECT id,prompt,result FROM jobs WHERE status='completed' ORDER BY created DESC LIMIT 100").fetchall()
        for identity,prompt,raw in rows:
            r=json.loads(raw) if raw else {};h=r.get('human_review')
            if r.get('mode')=='workshop' and h:
                examples.append({'id':identity,'prompt':prompt,'decision':h['decision'],'comment':h.get('comment',''),
                    'original':r['original'],'selected':h.get('poem'),'source':'user_explicit_review'})
            if len(examples)>=8:break
        return examples

    def next_workshop(self, identity):
        row=self.jobs(identity)
        if not row or row['status']!='completed' or (row['result'] or {}).get('mode')!='workshop':raise ValueError('本轮尚未完成。')
        r=row['result'];h=r.get('human_review')
        if not h:raise ValueError('请先保存本轮判断和建议，再继续下一轮。')
        if r.get('acceptance_policy'):
            index=h.get('selected_index')
            if type(index) is not int or not 0<=index<len(r.get('versions',[])) or not r['versions'][index].get('panel_accepted'):
                raise ValueError('优先指标尚未通过，不能进入人工下一代选择。')
        poem=h.get('poem') or r.get('poem') or r['original']
        feedback={k:h.get(k) for k in ('decision','comment','created')}
        previous={'parent_job_id':identity,'iteration_number':r.get('iteration_number',1)+1,'poem':poem,'feedback':feedback}
        request={'prompt':row['prompt'],'genre':'auto','mode':'workshop','style_mode':'g08_classical',
            'preference':(row.get('request') or {}).get('preference',''),'previous_round':previous,
            'expansion_enabled':row.get('request',{}).get('expansion_enabled',True),'polish':True}
        return self.add(request)

    def improve_workshop(self, identity, data):
        from poetry_agent.classical_workshop import optional_improvements
        row=self.jobs(identity);index=data.get('version_index');ids=data.get('suggestion_ids')
        versions=((row or {}).get('result') or {}).get('versions',[])
        if type(index) is not int or not 0<=index<len(versions):raise ValueError('稿件版本不存在。')
        version=versions[index]
        if not version.get('panel_accepted'):raise ValueError('优先指标尚未通过，系统仍须自动修订，不能进入人工提升选择。')
        available={r['id']:r for r in optional_improvements(version)}
        if not isinstance(ids,list) or not ids or not all(isinstance(i,str) for i in ids) or len(ids)!=len(set(ids)) or any(i not in available for i in ids):raise ValueError('请选择本代有效的提升建议。')
        selected=[available[i] for i in ids]
        previous={'parent_job_id':identity,'iteration_number':row['result'].get('iteration_number',1)+1,
            'poem':version['poem'],'selected_improvements':selected,
            'feedback':{'decision':'selected_improvements','selected_suggestion_ids':ids}}
        return self.add({'prompt':row['prompt'],'mode':'workshop','style_mode':'g08_classical','genre':'auto',
            'preference':row.get('request',{}).get('preference',''),'previous_round':previous,
            'expansion_enabled':row.get('request',{}).get('expansion_enabled',True),'polish':True})

    def resume_workshop(self, identity):
        with self.lock:
            row=self.jobs(identity);result=(row or {}).get('result') or {}
            if result.get('mode')!='workshop':raise ValueError('不是古诗工作坊任务。')
            if row['status'] not in ('completed','failed'):return identity
            if result.get('status')=='completed':raise ValueError('该任务已通过验收。')
            self.update(identity,'queued',result)
            self.pool.submit(self.resume_workshop_work,identity,row,result)
        return identity

    def resume_workshop_work(self, identity, row, result):
        from poetry_agent.classical_workshop import run_workshop
        request=row.get('request') or {}
        try:
            final=run_workshop(row['prompt'],request.get('preference',''),resume_record=result,
                previous_round=request.get('previous_round'),directory=result.get('audit_directory'),
                progress=lambda phase,partial:self.update(identity,phase,partial),
                human_feedback=self.feedback_examples(),expansion_enabled=request.get('expansion_enabled',True))
            self.update(identity,'completed',final)
        except Exception as exc:self.update(identity,'failed',error=str(exc)[:350])

    def adopt_workshop_version(self, identity, data):
        row=self.jobs(identity);index=data.get('version_index')
        r=(row or {}).get('result') or {};versions=r.get('versions',[])
        if r.get('mode')!='workshop' or type(index) is not int or not 0<=index<len(versions):raise ValueError('稿件版本不存在。')
        version=versions[index]
        # A separate completed selection snapshot survives concurrent generation.
        selected_id=hashlib.sha256((identity+':'+str(index)+json.dumps(version['poem'],sort_keys=True)).encode()).hexdigest()[:32]
        result={'mode':'workshop_selection','source':'user_selection','poem':version['poem'],
            'task':r.get('task'),'brief':r.get('brief'),'source_job_id':identity,'source_version_index':index,
            'panel_accepted':version.get('panel_accepted',False),'selected_version_review':version.get('panel'),
            'quality_verified':False,'message':'用户选择此代；评审状态与原版本一致。'}
        with self.lock,self.connect() as db:
            db.execute('INSERT OR IGNORE INTO jobs VALUES(?,?,?,?,?,?,?)',(selected_id,time.time(),row['prompt'],'completed',json.dumps(result,ensure_ascii=False),None,
                json.dumps({'mode':'workshop_selection','style_mode':'g08_classical'},ensure_ascii=False)))
        return self.jobs(selected_id)

    def select_candidate(self, identity, candidate_id):
        with self.lock:
            row=self.jobs(identity)
            if not row or row['status']!='completed':raise ValueError('请等待候选创作完成。')
            result=row['result'] or {}
            item=next((x for x in result.get('candidates',[]) if x['id']==candidate_id and x.get('poem')),None)
            if not item:raise ValueError('候选不存在或未生成成功。')
            result.update(poem=item['poem'],selected_candidate_id=candidate_id)
            self.update(identity,'completed',result)
        return self.jobs(identity)

    def performance_service(self):
        with self.lock:
            if self.performance is None:
                from performance.workbench_server import Studio as PerformanceStudio
                from verseforge_config import load_config
                config=load_config();config.update(robot_mode='build-only',auto_open=False)
                from performance.cangwu_audio import enabled as cangwu_audio_enabled
                if cangwu_audio_enabled(): config['voice_engine']='xiamu'
                self.performance=PerformanceStudio(self.database.with_name(self.database.stem+'-performance.sqlite3'),
                    config=config,allow_gui=False,window_mode='none',error_window=False,preview_port=0,
                    preview_embedding_origins=self.preview_origins)
            return self.performance

    def preview_poem(self, identity, data):
        row=self.jobs(identity)
        if not row or row['status']!='completed':raise ValueError('请等待创作完成后预览。')
        result=row['result'] or {};candidate_id=data.get('candidate_id')
        if result.get('mode')=='generation_showcase':
            candidate_id=candidate_id or result.get('selected_candidate_id')
            item=next((x for x in result.get('candidates',[]) if x['id']==candidate_id and x.get('poem')),None)
            if not item:raise ValueError('候选不存在或未生成成功。')
            poem=item['poem']
        elif 'version_index' in data:
            index=data['version_index']
            if type(index) is not int or not 0<=index<len(result.get('versions',[])):raise ValueError('作品版本不存在。')
            poem=result['versions'][index]['poem'];candidate_id='version-'+str(index)
        else:
            poem=(result.get('human_review') or {}).get('poem') or result.get('poem');candidate_id='selected'
        if not poem:raise ValueError('没有可预览的稿件。')
        return result, candidate_id, poem

    def preview(self, identity, data):
        result, candidate_id, poem = self.preview_poem(identity, data)
        options = {'robot_mode':'build-only','mock':False}
        audition = ''
        selected_audio_sha = None
        if 'audio_batch_id' in data or 'audio_candidate_id' in data:
            batch, audio_id = data.get('audio_batch_id'), data.get('audio_candidate_id')
            if not isinstance(batch,str) or not isinstance(audio_id,str):
                raise ValueError('请选择有效的音频候选。')
            folder = self.auditions.selected(batch,audio_id,identity,poem)
            options['audio_dir']=folder
            options['voice_engine']='auto'  # Explicit selected take, including Dongqing.
            wav_file = Path(folder) / 'robot_16k.wav'
            if wav_file.is_file():
                selected_audio_sha = hashlib.sha256(wav_file.read_bytes()).hexdigest()
                audition = ':'+batch+':'+audio_id+':sha-'+selected_audio_sha[:16]
            else:
                audition = ':'+batch+':'+audio_id
        digest=hashlib.sha256(json.dumps(poem,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
        key=identity+':'+str(candidate_id)+':'+digest
        key+=':mouth-'+MOUTH_PIPELINE_REVISION
        key+=audition
        from performance.cangwu_audio import enabled as cangwu_audio_enabled
        if cangwu_audio_enabled():
            from performance.recitation_options import PIPELINE_REVISION
            key+=':'+PIPELINE_REVISION
        service=self.performance_service()
        with self.lock,self.connect() as db:
            saved=db.execute('SELECT workflow_id FROM showcase_previews WHERE cache_key=?',(key,)).fetchone()
            workflow=service.get_workflow(saved[0]) if saved else None
            if workflow and workflow.get('status') != 'failed' and selected_audio_sha:
                prog_dir = workflow.get('program_dir')
                if prog_dir:
                    try:
                        manifest = json.loads((Path(prog_dir) / 'program_manifest.json').read_text(encoding='utf-8'))
                        if (manifest.get('provenance') or {}).get('source_audio_sha256') != selected_audio_sha:
                            workflow = None
                    except (OSError, ValueError, TypeError):
                        workflow = None
            if not workflow or workflow['status']=='failed':
                workflow_id=service.start_production_workflow(job_id=identity,poem=poem,candidate_id=candidate_id,
                    genre=(result.get('task') or {}).get('genre','modern'),options=options)
                db.execute('INSERT OR REPLACE INTO showcase_previews VALUES(?,?)',(key,workflow_id))
                workflow=service.get_workflow(workflow_id)
        playable=getattr(service,'get_playable_workflow',None)
        return playable(workflow['id']) if playable and workflow else workflow

    def close(self):
        self.pool.shutdown(wait=False,cancel_futures=True)
        self.audition_pool.shutdown(wait=False,cancel_futures=True)
        if self.performance:
            self.performance.close_preview_server()
            self.performance.pool.shutdown(wait=False,cancel_futures=True)
        with self.robot_lock:
            for entry in self.robot_connections.values():
                if entry['runner']:entry['runner'].close()
            self.robot_connections.clear()

    @staticmethod
    def robot_credentials(data):
        from performance.robot_connection import RobotConnection
        from verseforge_config import load_config
        config=load_config()
        host=data.get('host','');user=data.get('user','robot');password=data.get('password','');port=data.get('port',22)
        if not isinstance(host,str) or not host.strip() or not isinstance(user,str) or not isinstance(password,str) or len(password)>1000 or type(port) is not int:
            raise ValueError('请填写 HOST、SSH 账户和有效端口。')
        connection=RobotConnection(host=host.strip(),user=user.strip(),port=port,
            identity=config.get('identity') or None,remote_root=config['remote_root'],remote_sdk=config['remote_sdk'],
            domain_id=config['domain_id'],dds_profile=config.get('dds_profile') or None)
        connection.ssh('true')
        return connection,password

    def robot_connection_info(self,session):
        with self.robot_lock:entry=self.robot_connections.get(session)
        if not entry:return None
        connection=entry['connection']
        return {'status':'connected','host':connection.host,'user':connection.user,'port':connection.port}

    def check_robot(self,data,session):
        from performance.robot_connection import ParamikoRunner
        import subprocess
        connection,password=self.robot_credentials(data)
        with self.robot_lock:previous=self.robot_connections.get(session)
        if previous and previous.get('workflow_id') and self.performance:
            workflow=self.performance.get_workflow(previous['workflow_id'])
            if workflow and workflow['status']=='running':raise ValueError('机器人任务正在执行，请使用立即停止按钮。')
        command=connection.ssh('printf VERSEFORGE_SSH_READY')
        runner=previous['runner'] if previous and previous['connection']==connection and not password else None
        if password:
            runner=ParamikoRunner(connection,password)
            runner.client.get_transport().set_keepalive(15)
        if runner:
            try:
                result=runner(command,capture_output=True,text=True,timeout=15,check=True)
            except Exception:
                if not previous or previous['runner'] is not runner:runner.close()
                raise
        else:result=subprocess.run(command,capture_output=True,text=True,timeout=15,check=True)
        if result.stdout.strip()!='VERSEFORGE_SSH_READY':
            if runner and (not previous or previous['runner'] is not runner):runner.close()
            raise ValueError('SSH 检查没有返回预期确认。')
        entry={'connection':connection,'runner':runner,'cancel':threading.Event(),'start_lock':threading.Lock()}
        with self.robot_lock:self.robot_connections[session]=entry
        if previous and previous['runner'] and previous['runner'] is not runner:previous['runner'].close()
        return self.robot_connection_info(session)

    @staticmethod
    def _resolve_program_dir_by_id(service, program_id):
        from performance.program import file_hash
        programs_root = getattr(service, 'programs_root', None)
        if not programs_root:
            return None
        root = Path(programs_root).resolve()
        if not root.is_dir():
            return None
        for manifest in root.rglob('program_manifest.json'):
            pkg_dir = manifest.parent.resolve()
            if any(part.is_symlink() for part in [pkg_dir, *pkg_dir.parents]):
                continue
            try:
                if file_hash(manifest) == program_id:
                    return pkg_dir
            except OSError:
                continue
        return None

    def dispatch_robot(self,data,session):
        from performance.robot_connection import RobotDeployer
        from performance.program import file_hash, load_program
        import re
        connection,password=self.robot_credentials(data)
        service=self.performance_service();workflow=service.get_workflow(data.get('performance_id',''))
        requested_id=data.get('program_id')
        target_dir=None
        if isinstance(requested_id,str) and requested_id.strip():
            requested_id=requested_id.strip()
            if not re.fullmatch(r'[0-9a-f]{64}',requested_id):
                raise ValueError('时间轴当前节目 ID 无效。')
            if workflow and workflow.get('status')=='completed' and workflow.get('program_dir'):
                wf_dir=Path(workflow['program_dir'])
                manifest_file=wf_dir/'program_manifest.json'
                if manifest_file.is_file() and file_hash(manifest_file)==requested_id:
                    target_dir=wf_dir
            if target_dir is None:
                target_dir=self._resolve_program_dir_by_id(service,requested_id)
            if target_dir is None:
                raise ValueError('时间轴当前展示的节目包未找到，请重新载入后再推送。')
        else:
            if not workflow or workflow['status']!='completed' or not workflow.get('program_dir'):
                raise ValueError('请先完成当前稿件的排演制作。')
            target_dir=Path(workflow['program_dir'])
        if target_dir.is_dir():
            program=load_program(target_dir)
            expected_pcm=data.get('audio_pcm_sha256')
            if expected_pcm is not None and (not requested_id or
                    not isinstance(expected_pcm,str) or
                    not re.fullmatch(r'[0-9a-f]{64}',expected_pcm) or
                    program['audio']['pcm_sha256']!=expected_pcm):
                raise ValueError('时间轴音频与待发送音频不一致，请重新载入时间轴。')
        with self.robot_lock:entry=self.robot_connections.get(session)
        if not entry or entry['connection']!=connection or password:
            self.check_robot(data,session)
            with self.robot_lock:entry=self.robot_connections[session]
        with entry['start_lock']:
            previous=service.get_workflow(entry.get('workflow_id',''))
            if previous and previous['status']=='running':raise ValueError('已有机器人播放任务，请先停止或等待结束。')
            entry['cancel'].clear()
            runner=entry['runner']
            RobotDeployer(connection,**({'run':runner,'popen':runner.popen} if runner else {})).prepare_playback()
            if entry['cancel'].is_set():raise ValueError('已请求停止，本次播放未启动。')
            identity=service.start_production_workflow(job_id=workflow['job_id'] if workflow else target_dir.name,poem=None,
                candidate_id=workflow.get('candidate_id') if workflow else None,genre='modern',existing_program_dir=target_dir,
                options={'robot_mode':'live','host':connection.host,'user':connection.user,'port':connection.port,
                         'remote_root':connection.remote_root,'remote_sdk':connection.remote_sdk},
                ssh_runner=runner,cancel_event=entry['cancel'])
            entry['workflow_id']=identity
        return {'id':identity,'robot_connection':self.robot_connection_info(session)}

    def stop_robot(self,session):
        from performance.robot_connection import RobotDeployer
        with self.robot_lock:entry=self.robot_connections.get(session)
        if not entry:raise ValueError('请先检查 SSH 连接，再使用立即停止。')
        entry['cancel'].set()
        runner=entry['runner']
        result=RobotDeployer(entry['connection'],**({'run':runner,'popen':runner.popen} if runner else {})).stop()
        return {'status':'stop_requested','target':self.robot_connection_info(session),'command_result':result,
                'message':'远端停止请求已送达，等待播放器停止回执。'}

    def review_workshop(self, identity, data):
        from poetry_agent.core import Poem
        from poetry_agent.rhythm_gate import audit
        decision=data.get('decision');comment=data.get('comment','')
        if decision not in ('original','candidate','merge','rewrite','revise'):raise ValueError('请选择保留原稿、采用候选、合并或打回。')
        if not isinstance(comment,str) or len(comment)>6000:raise ValueError('评语须在6000字以内。')
        with self.lock:
            row=self.jobs(identity)
            if not row or row['status']!='completed' or (row['result'] or {}).get('mode')!='workshop':raise ValueError('尚无可审稿件。')
            r=row['result'];versions=r['versions'];index=data.get('selected_index',r.get('recommended_index') or 0);poem=None
            if decision in ('original','candidate','revise'):
                if decision=='original':index=0
                if type(index) is not int or not 0<=index<len(versions):raise ValueError('稿件版本不存在。')
                poem=versions[index]['poem']
            elif decision=='merge':
                poem_data=data.get('poem')
                if len(json.dumps(poem_data,ensure_ascii=False))>20000:raise ValueError('改定稿过长。')
                p=Poem.parse(json.dumps(poem_data,ensure_ascii=False),allow_stanza_breaks=True);poem={'title':p.title,'lines':p.lines};index=None
            else:index=None
            h={'decision':decision,'selected_index':index,'poem':poem,'comment':comment,'created':time.time(),
               'literary_status':'rewrite_requested' if decision=='rewrite' else 'revision_requested' if decision=='revise' else 'accepted_by_user',
               'rhythm_report':audit(poem,r.get('task'),row['prompt']) if poem else None}
            r.setdefault('human_review_history',[]).append(h);r['human_review']=h
            # Literary selection is distinct from technical certification, never training approval.
            self.update(identity,'completed',r)
        saved=self.jobs(identity)
        if decision in ('original','candidate','merge') and poem:
            from performance.cangwu_audio import enabled
            if enabled():
                try:
                    if 'audio_settings' in data:
                        saved['audio_batch']=self.auditions.start(identity,poem,settings=data['audio_settings'])
                    else:
                        saved['audio_batch']=self.auditions.start(identity,poem)
                except (ValueError,RuntimeError,OSError) as exc:
                    saved['audio_batch_error']=str(exc)
        return saved

    def conversation(self, identity=None):
        with self.connect() as db:
            db.row_factory=sqlite3.Row
            if identity:
                row=db.execute('SELECT * FROM conversations WHERE id=?',(identity,)).fetchone()
                if not row:return None
                row=dict(row)
                for key in ('context','messages','versions'):row[key]=json.loads(row[key])
                # Keep provider audit data off the display API.
                for m in row['messages']:m.pop('raw_response',None)
                return row
            rows=db.execute('SELECT id,created,job_id,context FROM conversations ORDER BY created DESC LIMIT 80').fetchall()
            return [{'id':r['id'],'created':r['created'],'job_id':r['job_id'],'title':json.loads(r['context']).get('topic') or '自由对话'} for r in rows]

    def new_conversation(self, job_id=None):
        context={'topic':'','poem':None,'style_mode':'g08_classical'}
        if job_id is not None and (not isinstance(job_id,str) or len(job_id)!=32):raise ValueError('作品标识无效。')
        if job_id:
            job=self.jobs(job_id)
            if not job or job['status']!='completed':raise ValueError('作品尚未完成或不存在。')
            result=job['result'] or {}
            context={'topic':job['prompt'],'poem':result.get('poem'),
                'preference':job.get('request',{}).get('preference',''),
                'brief':result.get('brief',{}),'task':result.get('task'),'style_mode':job.get('request',{}).get('style_mode','g08_classical')}
        identity=uuid4().hex
        versions=[{'poem':context['poem'],'source':'original'}] if context.get('poem') else []
        with self.connect() as db:
            db.execute('INSERT INTO conversations VALUES(?,?,?,?,?,?,?,?)',(identity,time.time(),job_id,json.dumps(context,ensure_ascii=False),'[]',json.dumps(versions,ensure_ascii=False),'idle',None))
        return self.conversation(identity)

    def message(self, identity, content):
        if not isinstance(content,str) or not 1<=len(content.strip())<=6000:raise ValueError('请输入1—6000字的消息。')
        with self.lock,self.connect() as db:
            row=db.execute('SELECT messages,status FROM conversations WHERE id=?',(identity,)).fetchone()
            if not row:raise ValueError('对话不存在。')
            if row[1]!='idle':raise ValueError('Agent正在回复，请稍候。')
            active=db.execute("SELECT count(*) FROM conversations WHERE status='responding'").fetchone()[0]
            if active>=3:raise ValueError('已有对话排队，请稍候。')
            messages=json.loads(row[0]);messages.append({'id':uuid4().hex,'role':'user','content':content.strip(),'created':time.time()})
            db.execute("UPDATE conversations SET messages=?,status='responding',error=NULL WHERE id=?",(json.dumps(messages,ensure_ascii=False),identity))
        self.pool.submit(self.message_work,identity)

    def message_work(self, identity):
        from poetry_agent.conversation import respond
        row=self.conversation(identity)
        if row.get('job_id') and not row['context'].get('task'):
            original_job=self.jobs(row['job_id'])
            row['context']['task']=(original_job.get('result') or {}).get('task') if original_job else None
        try:
            answer=respond(row['context'],row['messages'])
            # Read full stored messages so previous raw audit data is retained.
            with self.connect() as db:
                messages=json.loads(db.execute('SELECT messages FROM conversations WHERE id=?',(identity,)).fetchone()[0])
                messages.append({'id':uuid4().hex,'role':'assistant','content':answer['reply'],
                    'proposal':answer['proposal'],'model':answer['model'],'rhythm_verification':answer.get('rhythm_verification'),'reference_learning':answer.get('reference_learning'),'reference_overlap':answer.get('reference_overlap'),'raw_response':answer['raw_response'],'created':time.time()})
                db.execute("UPDATE conversations SET messages=?,status='idle',error=NULL WHERE id=?",(json.dumps(messages,ensure_ascii=False),identity))
        except Exception:
            with self.connect() as db:
                db.execute("UPDATE conversations SET status='idle',error='这次回复未完成，消息和原作已保留，请重新发送。' WHERE id=?",(identity,))

    def adopt(self, identity, message_id):
        with self.lock,self.connect() as db:
            row=db.execute('SELECT context,messages,versions,status FROM conversations WHERE id=?',(identity,)).fetchone()
            if not row or row[3]!='idle':raise ValueError('对话尚未就绪。')
            context,messages,versions=(json.loads(x) for x in row[:3])
            item=next((m for m in messages if m.get('id')==message_id and m.get('role')=='assistant' and m.get('proposal')),None)
            if not item:raise ValueError('候选作品不存在。')
            from poetry_agent.rhythm_gate import audit
            original_job=self.jobs(self.conversation(identity).get('job_id')) if self.conversation(identity).get('job_id') else None
            task=context.get('task') or ((original_job.get('result') or {}).get('task') if original_job else None)
            meter=audit(item['proposal'],task,context.get('topic',''))
            if not meter['complete']:raise ValueError(meter['summary'])

            if not any(v.get('source')==message_id for v in versions):versions.append({'poem':item['proposal'],'source':message_id})
            context['poem']=item['proposal']
            db.execute('UPDATE conversations SET context=?,versions=? WHERE id=?',(json.dumps(context,ensure_ascii=False),json.dumps(versions,ensure_ascii=False),identity))
        return self.conversation(identity)

    def guide(self, identity):
        with self.lock:
            row=self.jobs(identity)
            if not row or row['status']!='completed':
                raise ValueError('请先完成两版创作。')
            result=row['result']
            if not all(k in result.get('sides',{}) for k in ('original','qwen')):
                raise ValueError('需要两版作品都生成成功。')
            if result.get('teaching',{}).get('status') in ('pending','approved','rejected'):
                raise ValueError('本题已有教师反馈，请直接审定。')
            self.update(identity,'teaching',result)
            self.pool.submit(self.guide_work,identity,row['prompt'],result)

    def guide_work(self, identity, prompt, result):
        try:
            from poetry_agent.teaching import teach
            result['teaching']=teach(prompt,result)
        except Exception as exc:
            result['teaching']={'status':'failed','error':str(exc)[:300]}
        self.update(identity,'completed',result)

    def jobs(self, identity=None):
        with self.connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute('SELECT * FROM jobs WHERE id=?', (identity,)).fetchall() if identity else db.execute('SELECT id,created,prompt,status,error,result FROM jobs ORDER BY created DESC LIMIT 60').fetchall()
        values = [dict(row) for row in rows]
        for row in values:
            if 'result' in row:
                row['result'] = json.loads(row['result']) if row['result'] else None
                if identity and (row['result'] or {}).get('poem') and not row['result'].get('rhythm_verification'):
                    from poetry_agent.rhythm_gate import audit
                    row['result']['rhythm_verification']=audit(row['result']['poem'],row['result'].get('task'),row['prompt'])
                    row['result']['delivery_status']='ready' if row['result']['rhythm_verification']['complete'] else 'pending_rhythm'

                if not identity:
                    row['title'] = ((row['result'] or {}).get('poem') or {}).get('title')
                    del row['result']
            if 'request' in row:
                row['request'] = json.loads(row['request']) if row['request'] else {}
            if identity:
                with self.connect() as db:
                    row['timeline']=[{'created':stamp,'state':state} for stamp,state in db.execute('SELECT created,state FROM job_events WHERE job_id=? ORDER BY created',(identity,))]
        return values[0] if identity and values else None if identity else values


class Handler(BaseHTTPRequestHandler):
    server_version = 'VERSEFORGE'
    def log_message(self, *_):
        pass

    @property
    def studio(self):
        return self.server.studio

    def send(self, code, payload, content_type='application/json; charset=utf-8', cookie=None, *, extra=None):
        body = payload.encode('utf-8') if isinstance(payload, str) else payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; frame-src http://127.0.0.1:* http://localhost:*; frame-ancestors 'none'; base-uri 'none'")
        if cookie:
            self.send_header('Set-Cookie', cookie)
        for name,value in (extra or {}).items(): self.send_header(name,value)
        self.end_headers()
        if self.command!='HEAD': self.wfile.write(body)

    def allowed_origins(self):
        origins={f'http://localhost:{self.server.server_port}',f'http://127.0.0.1:{self.server.server_port}'}
        public=os.environ.get('VERSEFORGE_PUBLIC_ORIGIN','').rstrip('/')
        if public:origins.add(public)
        return origins

    def valid_host(self):
        return self.headers.get('Host') in {urlsplit(x).netloc for x in self.allowed_origins()}

    def login_page(self, message=''):
        return self.send(200,'<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>VERSEFORGE 登录</title><body style="font:18px system-ui;max-width:400px;margin:15vh auto;padding:24px"><h2>古诗批改台</h2><p>'+message+'</p><form method="post" action="/login"><label>访问口令<input type="password" name="password" autocomplete="current-password" required style="display:block;width:100%;box-sizing:border-box;padding:12px;margin:12px 0"></label><button style="padding:12px 24px">进入</button></form></body></html>','text/html; charset=utf-8')

    def login(self, raw):
        if self.headers.get('Origin') not in self.allowed_origins():return self.send(403,{'error':'登录来源无效。'})
        now=time.time();ip=self.client_address[0]
        with self.studio.lock:
            self.studio.login_failures={k:[t for t in v if now-t<300] for k,v in self.studio.login_failures.items() if any(now-t<300 for t in v)}
            if len(self.studio.login_failures.get(ip,[]))>=5:return self.send(429,{'error':'尝试过多，请五分钟后重试。'})
        password=parse_qs(raw.decode('utf-8')).get('password',[''])[0]
        try:
            scheme,rounds,salt,expected=os.environ['VERSEFORGE_ACCESS_PASSWORD_HASH'].split('$')
            assert scheme=='pbkdf2_sha256' and 100000<=int(rounds)<=1000000
            actual=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),int(rounds)).hex()
            valid=secrets.compare_digest(actual,expected)
        except (KeyError,ValueError,AssertionError):valid=False
        if not valid:
            with self.studio.lock:self.studio.login_failures.setdefault(ip,[]).append(now)
            return self.login_page('口令不正确。')
        identity=secrets.token_urlsafe(32)
        with self.studio.lock:
            if len(self.studio.tokens)>=128:return self.send(429,{'error':'会话数量已满。'})
            self.studio.tokens[identity]=secrets.token_urlsafe(32);self.studio.login_failures.pop(ip,None)
        secure='; Secure' if os.environ.get('VERSEFORGE_PUBLIC_ORIGIN','').startswith('https://') else ''
        self.send_response(303);self.send_header('Location','/');self.send_header('Set-Cookie',f'verseforge={identity}; HttpOnly; SameSite=Strict; Path=/'+secure);self.send_header('Content-Length','0');self.end_headers()


    def session(self):
        try:
            cookie = SimpleCookie(self.headers.get('Cookie', ''))
            value = cookie.get('verseforge')
            return value.value if value and value.value in self.studio.tokens else None
        except Exception:
            return None

    def do_HEAD(self):
        path=urlsplit(self.path).path
        if path.startswith('/api/audio-batches/') and path.endswith('/audio'):
            return self.do_GET()
        return self.send(405,{'error':'不支持 HEAD。'})

    def send_audition_audio(self, file):
        from performance.preview_server import parse_range
        body=file.read_bytes()
        tag='"'+hashlib.sha256(body).hexdigest()+'"'
        headers={'Accept-Ranges':'bytes','ETag':tag}
        requested=self.headers.get('Range')
        if requested and self.headers.get('If-Range',tag)==tag:
            try:
                first,last=parse_range(requested,len(body))
            except ValueError:
                headers['Content-Range']=f'bytes */{len(body)}'
                return self.send(416,b'','audio/wav',extra=headers)
            headers['Content-Range']=f'bytes {first}-{last}/{len(body)}'
            return self.send(206,body[first:last+1],'audio/wav',extra=headers)
        return self.send(200,body,'audio/wav',extra=headers)

    def do_GET(self):
        if not self.valid_host():
            return self.send(403, {'error': '仅允许本机访问。'})
        path = urlsplit(self.path).path
        if os.environ.get('VERSEFORGE_ACCESS_PASSWORD_HASH') and not self.session():
            return self.login_page() if path=='/' else self.send(401,{'error':'请先登录。'})
        if path == '/health':
            from performance.cangwu_audio import enabled as cangwu_audio_enabled
            return self.send(200, {'audio_selector':cangwu_audio_enabled(), 'audio_backend': 'cangwu-xiamu-e1' if cangwu_audio_enabled() else 'local', 'application': 'VERSEFORGE', 'pid': os.getpid(), 'workflow_protocol': STUDIO_PROTOCOL, 'dual_model': True,'console_protocol':'gen08-showcase-2', 'mouth_schema':MOUTH_SCHEMA, 'mouth_pipeline_revision':MOUTH_PIPELINE_REVISION})
        if path == '/api/session':
            identity = self.session() or secrets.token_urlsafe(32)
            with self.studio.lock:
                if len(self.studio.tokens) >= 128 and identity not in self.studio.tokens:
                    return self.send(429, {'error': '会话数量已满，请重启本地服务。'})
                if identity not in self.studio.tokens:
                    self.studio.tokens[identity] = secrets.token_urlsafe(32)
                    with self.studio.connect() as db:
                        db.execute('INSERT OR REPLACE INTO sessions(identity, created) VALUES(?,?)',
                                   (identity, time.time()))
            try:
                DeepSeekClient()
                configured = True
            except ValueError:
                configured = False
            from performance.cangwu_audio import enabled as audio_selector_enabled
            from performance.recitation_options import public_options
            return self.send(200, {'audio_settings':public_options(), 'audio_selector':audio_selector_enabled(), 'csrf': self.studio.tokens[identity], 'configured': configured,'robot_connection':self.studio.robot_connection_info(identity)}, cookie=f'verseforge={identity}; HttpOnly; SameSite=Strict; Path=/'+('; Secure' if os.environ.get('VERSEFORGE_PUBLIC_ORIGIN','').startswith('https://') else ''))
        if path.startswith('/api/'):
            if not self.session():
                return self.send(401, {'error': '请刷新页面后重试。'})
            if path == '/api/workshop/calibration':
                return self.send(200,{'examples':self.studio.feedback_examples(),'usage':'供下一轮评审参考，不自动修改评分标准或模型权重'})
            if path == '/api/conversations':
                return self.send(200,self.studio.conversation())
            if path.startswith('/api/conversations/'):
                row=self.studio.conversation(path.rsplit('/',1)[-1])
                return self.send(200,row) if row else self.send(404,{'error':'对话不存在。'})
            if path == '/api/training/export':
                from poetry_agent.teaching import samples
                with self.studio.connect() as db:
                    rows=db.execute("SELECT prompt,result FROM jobs WHERE status='completed'").fetchall()
                output=[]
                for prompt,raw in rows:
                    if raw: output.extend(samples(prompt,json.loads(raw)))
                return self.send(200,'\n'.join(json.dumps(x,ensure_ascii=False) for x in output)+('\n' if output else ''),'application/x-ndjson; charset=utf-8')
            if path == '/api/jobs':
                return self.send(200, self.studio.jobs())
            if path == '/api/audio-dialogue-models':
                from performance.audio_revision import dialogue_models
                return self.send(200, {'models': dialogue_models()})
            if path.startswith('/api/jobs/') and path.endswith('/audio-dialogue'):
                from performance.audio_revision import revision_history
                identity=path.strip('/').split('/')[2]
                return self.send(200, {'turns': revision_history(self.studio, identity)})
            if path.startswith('/api/jobs/') and path.endswith('/saved-audio'):
                identity=path.strip('/').split('/')[2]
                try:
                    result,_,poem=self.studio.preview_poem(identity,{})
                    imported=result.get('imported_audio_batch_id')
                    if imported:
                        batch=self.studio.auditions.get(imported)
                        if batch['candidates']:
                            self.studio.auditions.selected(imported,batch['candidates'][0]['id'],identity,poem)
                        else:
                            from performance.audio_auditions import fingerprint
                            if batch['job_id']!=identity or batch['poem_sha256']!=fingerprint(poem):raise ValueError('音频与稿件不符。')
                    else:
                        batch=self.studio.auditions.find(identity,poem)
                except (OSError,ValueError):
                    batch=None
                return self.send(200,{'batch':batch})
            if path.startswith('/api/audio-batches/'):
                parts=path.strip('/').split('/')
                try:
                    if len(parts)==3:
                        return self.send(200,self.studio.auditions.get(parts[2]))
                    if len(parts)==5 and parts[4] in ('audio','timeline'):
                        folder=self.studio.auditions.selected(parts[2],parts[3])
                        if parts[4]=='audio':
                            return self.send_audition_audio(folder/'robot_16k.wav')
                        timing=folder/'text_timeline.json'
                        if not timing.is_file():timing=folder/'face_timeline.json'
                        return self.send(200,timing.read_bytes())
                except (ValueError,OSError):
                    return self.send(404,{'error':'音频或对应时间轴还不可用。'})
                return self.send(404,{'error':'不存在的音频接口。'})
            if path.startswith('/api/performances/'):
                service=self.studio.performance_service()
                try:
                    row=getattr(service,'get_playable_workflow',service.get_workflow)(path.rsplit('/',1)[-1])
                except (OSError,ValueError):
                    return self.send(409,{'error':'已保存的排演无法重新载入，请重新选择音频制作预览。'})
                return self.send(200,row) if row else self.send(404,{'error':'展示任务不存在。'})
            identity = path.removeprefix('/api/jobs/')
            if len(identity) == 32 and all(c in '0123456789abcdef' for c in identity):
                row = self.studio.jobs(identity)
                return self.send(200, row) if row else self.send(404, {'error': '未找到作品。'})
            return self.send(404, {'error': '不存在的接口。'})
        assets = {'/': ('index.html', 'text/html; charset=utf-8'), '/app.js': ('app.js', 'text/javascript; charset=utf-8'), '/style.css': ('style.css', 'text/css; charset=utf-8')}
        if path not in assets:
            return self.send(404, {'error': '页面不存在。'})
        filename, content_type = assets[path]
        self.send(200, (ASSETS / filename).read_bytes(), content_type)

    def do_POST(self):
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            return self.send(400, {'error': '请求格式无效。'})
        if not 0 < length <= 50000:
            return self.send(400, {'error': '请求内容过长或为空。'})
        raw_body = self.rfile.read(length)
        origin = self.headers.get('Origin')
        expected = self.allowed_origins()
        if self.path=='/login' and os.environ.get('VERSEFORGE_ACCESS_PASSWORD_HASH'):
            if not self.valid_host():return self.send(403,{'error':'访问地址无效。'})
            return self.login(raw_body)
        session = self.session()
        if not self.valid_host() or (origin is not None and origin not in expected):
            return self.send(403, {'error': '访问来源未通过校验。'})
        if not session or not secrets.compare_digest(
                self.headers.get('X-CSRF-Token', ''), self.studio.tokens.get(session, 'invalid')):
            return self.send(403, {'code': 'session_expired', 'error': '请求未通过本机会话校验，请刷新网页。'})
        if self.path in ('/api/robot/check','/api/robot/play','/api/robot/stop'):
            data={}
            try:
                data=json.loads(raw_body)
                if not isinstance(data,dict):raise ValueError('连接请求格式无效。')
                if self.path.endswith('/stop'):result=self.studio.stop_robot(session)
                elif self.path.endswith('/check'):result=self.studio.check_robot(data,session)
                else:result=self.studio.dispatch_robot(data,session)
                return self.send(202 if self.path.endswith('/play') else 200,result)
            except Exception as error:
                from performance.error_window import sanitize_error_text
                message=sanitize_error_text(str(error))
                password=data.get('password') if isinstance(data,dict) else None
                if isinstance(password,str) and password:message=message.replace(password,'[REDACTED]')
                return self.send(400,{'error':message[:500] or 'SSH 连接未完成，请检查 HOST、账户和密码。'})
        if self.path.startswith('/api/jobs/') and self.path.endswith('/iterate'):
            try:
                data=json.loads(raw_body)
                if not isinstance(data,dict):raise ValueError('请求格式无效。')
                return self.send(202,{'id':self.studio.next_workshop(self.path.split('/')[3])})
            except (ValueError,TypeError,KeyError,AttributeError,OverflowError) as exc:
                return self.send(400,{'error':str(exc) or '下一轮未启动。'})
        if self.path.startswith('/api/jobs/') and self.path.rsplit('/',1)[-1] in ('improve','adopt-version','resume'):
            try:
                data=json.loads(raw_body)
                if not isinstance(data,dict):raise ValueError('请求格式无效。')
                identity=self.path.split('/')[3]
                if self.path.endswith('/resume'):return self.send(202,{'id':self.studio.resume_workshop(identity)})
                if self.path.endswith('/improve'):return self.send(202,{'id':self.studio.improve_workshop(identity,data)})
                return self.send(200,self.studio.adopt_workshop_version(identity,data))
            except (ValueError,TypeError,KeyError,OverflowError) as exc:return self.send(400,{'error':str(exc)})
        if self.path.startswith('/api/jobs/') and self.path.endswith('/audio-adjust'):
            try:
                from performance.audio_revision import start_revision
                from performance.cangwu_audio import enabled
                if not enabled():raise ValueError('音频服务器还未配置。')
                data=json.loads(raw_body)
                if not isinstance(data,dict):raise ValueError('调整请求格式无效。')
                return self.send(202,start_revision(self.studio,self.path.strip('/').split('/')[2],data))
            except (ValueError,TypeError,KeyError) as e:
                return self.send(400,{'error':str(e)})
        if self.path.startswith('/api/jobs/') and self.path.endswith('/audio-batch'):
            try:
                from performance.cangwu_audio import enabled
                if not enabled(): raise ValueError('苍梧音频筛选还未配置。')
                identity=self.path.strip('/').split('/')[2]
                data=json.loads(raw_body)
                if not isinstance(data,dict): raise ValueError('音频请求格式无效。')
                _,_,poem=self.studio.preview_poem(identity,data)
                if 'audio_settings' in data:
                    return self.send(202,self.studio.auditions.start(identity,poem,settings=data['audio_settings']))
                return self.send(202,self.studio.auditions.start(identity,poem))
            except (ValueError,TypeError) as e:
                return self.send(400,{'error':str(e)})
        if self.path.startswith('/api/jobs/') and self.path.endswith('/preview'):
            try:
                data=json.loads(raw_body)
                if not isinstance(data,dict):raise ValueError('预览请求格式无效。')
                return self.send(202,self.studio.preview(self.path.split('/')[3],data))
            except (ValueError,TypeError,KeyError,AttributeError) as exc:
                return self.send(400,{'error':str(exc) or '展示台未启动。'})
        if self.path.startswith('/api/jobs/') and self.path.endswith('/review'):
            try:
                data=json.loads(raw_body)
                if not isinstance(data,dict):raise ValueError('评审请求格式无效。')
                return self.send(200,self.studio.review_workshop(self.path.split('/')[3],data))
            except (ValueError,TypeError,KeyError,AttributeError) as exc:
                return self.send(400,{'error':str(exc) or '评审保存失败。'})
        if self.path=='/api/conversations' or self.path.startswith('/api/conversations/'):
            try:
                data=json.loads(raw_body)
                if not isinstance(data,dict):raise ValueError('请求格式无效。')
                if self.path=='/api/conversations':
                    row=self.studio.new_conversation(data.get('job_id'))
                    return self.send(201,row)
                parts=self.path.split('/')
                if len(parts)!=5:raise ValueError('对话接口不存在。')
                identity,action=parts[3:]
                if action=='messages':
                    self.studio.message(identity,data.get('content'))
                    return self.send(202,self.studio.conversation(identity))
                if action=='adopt':return self.send(200,self.studio.adopt(identity,data.get('message_id')))
                raise ValueError('对话接口不存在。')
            except (ValueError,KeyError,TypeError,AttributeError) as exc:
                return self.send(400,{'error':str(exc) or '对话请求无效。'})
        if self.path.startswith('/api/jobs/') and self.path.rsplit('/',1)[-1] in ('teach','approve'):
            identity=self.path.split('/')[3]
            try:
                data=json.loads(raw_body)
                if self.path.endswith('/teach'):
                    self.studio.guide(identity)
                    return self.send(202, self.studio.jobs(identity))
                with self.studio.lock:
                    row=self.studio.jobs(identity)
                    if not row or row['status']!='completed': raise ValueError('任务尚未完成。')
                    result=row['result'];t=result.get('teaching',{})
                    if t.get('status') not in ('pending','approved','rejected'): raise ValueError('请先获取教师反馈。')
                    if type(data.get('approved')) is not bool: raise ValueError('审定选择无效。')
                    from poetry_agent.core import Poem
                    poem=Poem.parse(json.dumps(data['poem']),allow_stanza_breaks=True)
                    if len(json.dumps(data['poem']))>20000: raise ValueError('作品过长。')
                    note=data.get('note','')
                    if not isinstance(note,str) or len(note)>4000: raise ValueError('评语过长。')
                    t['feedback']['revised']={'title':poem.title,'lines':poem.lines}
                    t['status']='approved' if data['approved'] else 'rejected';t['review_note']=note
                    self.studio.update(identity,'completed',result)
                return self.send(200,self.studio.jobs(identity))
            except (ValueError,KeyError,TypeError,AttributeError) as exc:
                return self.send(400,{'error':str(exc) or '请求无效。'})
        if self.path.startswith('/api/jobs/') and self.path.endswith('/select'):
            identity = self.path.split('/')[3]
            try:
                data = json.loads(raw_body)
                if isinstance(data,dict) and 'candidate_id' in data:
                    return self.send(200,self.studio.select_candidate(identity,data['candidate_id']))
                row = self.studio.jobs(identity)
                side = data.get('side')
                version = data.get('version', 'final')
                if not row or row['status'] != 'completed' or version not in ('draft', 'final'):
                    raise ValueError()
                result = row['result']
                item = result.get('sides', {}).get(side)
                if not item:
                    raise ValueError()
                result['selected'] = {'side': side, 'version': version}
                result['poem'] = item[version]
                self.studio.update(identity, 'completed', result)
                return self.send(200, self.studio.jobs(identity))
            except (ValueError, TypeError, AttributeError):
                return self.send(400, {'error': '作品或版本不存在。'})
        if self.path != '/api/jobs':
            return self.send(404, {'error': '不存在的接口。'})
        try:
            if not 0 < length <= 50000 or self.headers.get_content_type() != 'application/json':
                raise ValueError()
            data = json.loads(raw_body)
            if not isinstance(data, dict):
                raise ValueError()
            prompt, genre, preference = data.get('prompt'), data.get('genre', 'auto'), data.get('preference', '')
            if not isinstance(prompt, str) or not 2 <= len(prompt.strip()) <= 10000 or not isinstance(preference, str) or len(preference) > 2000:
                raise ValueError()
            if genre not in ('auto', 'modern', 'wujue', 'qijue', 'wulv', 'qilv', 'ci'):
                raise ValueError()
            style_mode = data.get('style_mode', 'g08_classical')
            if style_mode not in ('rpe_v6', 'vfse_v2', 'g08_original', 'g08_classical', 'standard'):
                raise ValueError()
            qwen_mode = data.get('qwen_mode', 'agent')
            if qwen_mode not in ('agent', 'direct'):
                raise ValueError()
            mode = data.get('mode', 'single')
            if mode not in ('single', 'duel', 'workshop','generation_showcase'):
                raise ValueError()
            expansion_enabled=data.get('expansion_enabled',True)
            polish=data.get('polish',style_mode=='g08_classical')
            if type(expansion_enabled) is not bool or type(polish) is not bool:raise ValueError()
            if mode=='generation_showcase' and style_mode!='g08_original':raise ValueError()
            if mode=='workshop' and style_mode!='g08_classical':raise ValueError()
            previous = data.get('previous')
            if previous is not None:
                from poetry_agent.core import Poem
                previous = {'title': Poem.parse(json.dumps(previous)).title, 'lines': Poem.parse(json.dumps(previous)).lines}
                if len(json.dumps(previous)) > 15000:
                    raise ValueError()
            identity = self.studio.add({'prompt': prompt.strip(), 'genre': genre, 'preference': preference, 'previous': previous, 'mode': mode, 'style_mode': style_mode, 'qwen_mode': qwen_mode,'expansion_enabled':expansion_enabled,'polish':polish})
            self.send(202, {'id': identity})
        except OverflowError as error:
            self.send(429, {'error': str(error)})
        except (ValueError, TypeError, KeyError, UnicodeError):
            self.send(400, {'error': '请填写完整样题，并检查输入长度。'})


def make_server(port=8765, database=None, runner=run_studio,host='127.0.0.1'):
    if host not in ('127.0.0.1','0.0.0.0'):raise ValueError('不支持的监听地址')
    if host!='127.0.0.1' and not (os.environ.get('VERSEFORGE_ACCESS_PASSWORD_HASH') and os.environ.get('VERSEFORGE_PUBLIC_ORIGIN')):raise ValueError('公网监听须配置独立访问口令及明确访问地址')
    public=urlsplit(os.environ.get('VERSEFORGE_PUBLIC_ORIGIN',''))
    if public.geturl() and (public.scheme not in ('http','https') or not public.hostname or public.username or public.password or public.path not in ('','/') or public.query or public.fragment):raise ValueError('公网访问地址须为明确的http/https源')
    server = ThreadingHTTPServer((host, port), Handler)
    server.studio = Studio(database or ROOT / 'var/studio.sqlite3', runner)
    server.studio.preview_origins=(f'http://127.0.0.1:{server.server_port}',f'http://localhost:{server.server_port}')
    return server


def main():
    parser = argparse.ArgumentParser(description='VERSEFORGE 本地创作台')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--host',default='127.0.0.1')
    parser.add_argument('--database',type=Path)
    args = parser.parse_args()
    load_env(ROOT / '.env')
    # Preserve the existing studio's provider configuration during migration.
    if not os.environ.get('DEEPSEEK_API_KEY'):
        load_env(ROOT.parent / 'poetry-agent' / '.env')
    server = make_server(args.port,database=args.database,host=args.host)
    print(f'VERSEFORGE http://127.0.0.1:{server.server_port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        server.studio.close()


if __name__ == '__main__':
    main()
