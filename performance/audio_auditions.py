"""Three explicit audition candidates; waveform + timing are inseparable."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import shlex
import time
from threading import Lock
from uuid import uuid4
import wave

from poetry_agent.audio_pcm import convert_wav
from . import cangwu_audio as cw
from .program import file_hash
from .recitation_options import normalize_options
from .recitation_audio import render_configured_batch

ID = re.compile(r"[0-9a-f]{32}")
CANDIDATE = re.compile(r"cand00[1-3]")


def fingerprint(poem):
    return hashlib.sha256(json.dumps(poem, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def write(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    # A concurrent Windows reader may briefly deny delete/replace sharing.
    # Retry the atomic rename rather than leaving a finished worker 'running'.
    deadline = time.monotonic() + 2
    while True:
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(.01)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _aligned(chars, lines, duration):
    expected = [ch for line in lines for ch in line if ch.isalnum()]
    rows = [row for row in chars if len(row.get("char", "")) == 1 and row["char"].isalnum()]
    if [row["char"] for row in rows] != expected:
        return None
    prev = 0
    for row in rows:
        a,b = row["start_s"], min(row["end_s"],duration)
        if not prev - .002 <= a < b <= duration or row["end_s"] > duration + .025:
            return None
        row["end_s"] = b
        prev = b
    return rows or None


def render_batch(poem, folder):
    import paramiko
    lines = [line.strip() for line in poem["lines"] if isinstance(line, str) and line.strip()]
    if (not 1 <= len(lines) <= 64
            or any("\n" in line or "\r" in line or len(line) > 180 for line in lines)
            or sum(len(line) for line in lines) > 2400):
        raise ValueError("音频筛选支持 1–64 句，单句不超过 180 字，总字数不超过 2400 字。")
    cfg = read(cw.config_path())
    ssh = paramiko.SSHClient()
    ssh.load_system_host_keys(str(Path.home()/".ssh"/"known_hosts"))
    ssh.set_missing_host_key_policy(paramiko.RejectPolicy())
    password = cw._password()
    tmp = None
    try:
        ssh.connect(cfg["host"], port=int(cfg["port"]), username=cfg["user"],
                    password=password, look_for_keys=password is None, allow_agent=password is None,
                    timeout=8, banner_timeout=8, auth_timeout=8)
        tmp = cw._exec(ssh, "mktemp -d /tmp/verseforge-audio.XXXXXXXX", 12).decode("ascii").strip()
        if not cw.TMP.fullmatch(tmp):
            tmp = None
            raise RuntimeError("Unexpected remote job directory")
        q = shlex.quote
        model = tmp+"/model"
        prepare = ("set -e; cd "+q(cfg["project"])+"; "
                   "printf '%s\\n' "+q(cw.E1_SHA256+"  "+cw.E1_WEIGHT)+" | sha256sum -c -; "
                   "mkdir -- "+q(model)+"; "
                   'for f in "$PWD"/recitation/models/IndexTTS-2.5/*; do '
                   'if [ "${f##*/}" != "gpt.pth" ]; then ln -s -- "$f" '+q(model+"/")+'; fi; done; '
                   'ln -s -- "$PWD/'+cw.E1_WEIGHT+'" '+q(model+"/gpt.pth")+"; ")
        with ssh.open_sftp() as sftp:
            sftp.get_channel().settimeout(25)
            with sftp.open(tmp+"/poem.txt","wb") as stream:
                stream.write("\n".join(lines).encode("utf-8"))
            words = ["env","-u","PYTHONPATH","-u","PYTHONHOME","PYTHONNOUSERSITE=1",
                     "NUMBA_CACHE_DIR="+tmp+"/numba","VERSEFORGE_INDEXTTS_MODEL_DIR="+model,
                     "recitation/vendor/IndexTTS/.venv/bin/python",
                     "recitation/work/indextts25-lora/gen_batch_parallel.py","--text",tmp+"/poem.txt",
                     "--n","3","--parallel","1","--time-budget","300","--line-locked",
                     "--out-dir",tmp+"/batch","--emo","opening",
                     "--duration-factor","1.45,1.65,1.85"]
            _, output, _ = ssh.exec_command(prepare+"timeout -k 15s 720s "+shlex.join(words)+" 2>&1",timeout=750)
            channel=output.channel
            deadline=time.monotonic()+750

            def meta(name):
                path=tmp+"/batch/"+name
                if not 0 < sftp.stat(path).st_size < 1024*1024: raise ValueError("Invalid timing metadata")
                with sftp.open(path,"rb") as stream: return json.loads(stream.read())

            def ready_ids():
                seen=set()
                while True:
                    while channel.recv_ready(): channel.recv(32768)
                    finished=channel.exit_status_ready()
                    for cid in ("cand001","cand002","cand003"):
                        if cid in seen: continue
                        try:
                            marker=meta(cid+"_ready.json")
                        except FileNotFoundError:
                            continue
                        if marker.get("id")!=cid:
                            raise ValueError("Cloud candidate marker does not match")
                        seen.add(cid)
                        yield cid
                    if finished:
                        if channel.recv_exit_status():
                            raise RuntimeError("苍梧批量生成提前结束。")
                        break
                    if time.monotonic()>deadline:
                        channel.close()
                        raise TimeoutError("苍梧音频生成超时。")
                    time.sleep(.8)

            published={}
            for cid in ready_ids():
                d=folder/cid
                d.mkdir()
                path=tmp+"/batch/"+cid+"_full_lufs.wav"
                if not 0 < sftp.stat(path).st_size < 32_000_000: raise ValueError("Invalid audition WAV size")
                raw=d/"source.wav"
                sftp.get(path,str(raw))
                wav=d/"robot_16k.wav"
                convert_wav(raw,wav,gain=1.0,target_rate=16000)
                raw.unlink()
                with wave.open(str(wav),"rb") as stream: duration=stream.getnframes()/stream.getframerate()
                segments=meta(cid+"_timeline.json")["segments"]
                if [s["text"] for s in segments]!=lines: raise ValueError("候选的时间轴与原诗不一致。")
                starts=[s["start_s"] for s in segments]
                ends=[min(s["end_s"],duration) for s in segments]
                if abs(segments[-1]["end_s"]-duration)>.06: raise ValueError("候选音频与时间轴总长不一致。")
                sha=file_hash(wav)
                timeline={"audio":wav.name,"duration":duration,"lines":lines,"onsets":starts,"ends":ends,"line_end":ends[-1],"cues":[]}
                # Character estimates are for captions, not calibrated mouth control.
                report={"audio_sha256":sha,"voice":"xiamu-poetry","engine":"IndexTTS-2.5",
                        "model_revision":cw.MODEL_REVISION,"model_weight_sha256":cw.E1_SHA256,
                        "execution_backend":"cangwu-ssh-cuda","duration_s":duration}
                write(d/"audio_report.json",report)
                write(d/"face_timeline.json",timeline)
                cw._verify(d)
                row={"id":cid,"duration_s":duration,"timeline_level":"line","audio_sha256":sha}
                published[cid]=row
                yield row
            manifest=meta("manifest.json")
            if [segment[0] for segment in manifest["segments"]]!=lines:
                raise ValueError("返回的音频段与所选原稿不一致。")
            if set(published)!={row["id"] for row in manifest["candidates"]}:
                raise ValueError("候选清单与流式传回的音频不一致。")
            # Upgrade only caption metadata; the selected WAV and line timings are immutable.
            for cid,row in published.items():
                duration=row["duration_s"]
                try:
                    chars=_aligned(meta(cid+"_timeline_chars.json")["chars"],lines,duration)
                except (OSError,ValueError,KeyError,TypeError):
                    chars=None
                if chars:
                    write(folder/cid/"text_timeline.json",{"audio_sha256":row["audio_sha256"],
                          "duration":duration,"confidence":"asr_estimate","chars":chars})
                    yield {**row,"timeline_level":"char_estimate"}
    finally:
        if tmp:
            try: cw._exec(ssh,"rm -rf -- "+shlex.quote(tmp),20)
            except Exception: pass
        ssh.close()


class Auditions:
    def __init__(self,database,pool):
        self.root=Path(database).parent/(Path(database).stem+"-auditions")
        self.pool=pool
        self.guard=Lock()
        self.active=None

    def get(self,batch):
        if not ID.fullmatch(batch): raise ValueError("找不到这批音频。")
        path=self.root/batch/"batch.json"
        if not path.is_file(): raise ValueError("找不到这批音频。")
        data=read(path)
        if data["status"]=="running" and self.active != batch:
            data.update(status="failed",error="服务中断，请重新生成候选。")
        return data

    def find(self,job_id,poem,settings=None):
        digest=fingerprint(poem)
        if self.active:
            current=self.get(self.active)
            if current["job_id"]==job_id and current["poem_sha256"]==digest and current.get('settings')==settings:
                return current
        paths=list(self.root.glob("*/batch.json"))
        for path in sorted(paths,key=lambda item:item.stat().st_mtime,reverse=True):
            if not ID.fullmatch(path.parent.name):
                continue
            row=self.get(path.parent.name)
            if (row["poem_sha256"]==digest and row["status"]=="completed" and row.get("candidates") and row.get('settings')==settings):
                return row
        return None

    def start(self,job_id,poem,settings=None):
        settings=normalize_options(settings) if settings is not None else None
        with self.guard:
            existing=self.find(job_id,poem,settings)
            if existing:return existing
            if self.active:
                existing=self.get(self.active)
                if (existing["job_id"]==job_id and existing["poem_sha256"]==fingerprint(poem)
                        and existing.get('settings')==settings): return existing
                raise ValueError("另一批音频正在生成，请等它完成。")
            batch=uuid4().hex
            root=self.root/batch
            root.mkdir(parents=True)
            data={"id":batch,"job_id":job_id,"poem_sha256":fingerprint(poem),"status":"running","candidates":[],"settings":settings}
            write(root/"batch.json",data)
            self.active=batch
            def worker():
                current=deepcopy(data)
                try:
                    generated=render_batch(poem,root) if settings is None else render_configured_batch(poem,root,settings)
                    for candidate in generated:
                        cid=candidate["id"]
                        candidate["audio_url"]=f"/api/audio-batches/{batch}/{cid}/audio"
                        candidate["timeline_url"]=f"/api/audio-batches/{batch}/{cid}/timeline"
                        for index, previous in enumerate(current["candidates"]):
                            if previous["id"]==cid:
                                current["candidates"][index]=candidate
                                break
                        else:
                            current["candidates"].append(candidate)
                        write(root/"batch.json",current)
                    if not current["candidates"]: raise ValueError("没有音频通过技术筛选。")
                    current["status"]="completed"
                except Exception as exc:
                    detail=str(exc).strip() if isinstance(exc,(ValueError,TimeoutError,RuntimeError)) else ""
                    current.update(status="failed",error="苍梧音频未全部生成："+(detail[:200] if detail else type(exc).__name__))
                finally:
                    write(root/"batch.json",current)
                    with self.guard: self.active=None
            self.pool.submit(worker)
            return data

    def selected(self,batch,candidate,job_id=None,poem=None):
        data=self.get(batch)
        if (not CANDIDATE.fullmatch(candidate) or not any(c["id"]==candidate for c in data["candidates"])
                or (job_id is not None and (data["poem_sha256"]!=fingerprint(poem)
                    or (data["status"]!="completed" and data["job_id"]!=job_id)))):
            raise ValueError("音频候选和当前稿件不匹配。")
        folder=self.root/batch/candidate
        cw._verify(folder)
        return folder
