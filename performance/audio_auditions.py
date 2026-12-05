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
from .recitation_options import normalize_options, PIPELINE_REVISION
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
    """The default path uses the same gain + CTC flow as explicit controls."""
    yield from render_configured_batch(poem, folder, {})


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
        settings=normalize_options(settings if settings is not None else {})
        digest=fingerprint(poem)
        if self.active:
            current=self.get(self.active)
            if current["job_id"]==job_id and current["poem_sha256"]==digest and normalize_options(current.get('settings') or {})==settings:
                return current
        paths=list(self.root.glob("*/batch.json"))
        for path in sorted(paths,key=lambda item:item.stat().st_mtime,reverse=True):
            if not ID.fullmatch(path.parent.name):
                continue
            row=self.get(path.parent.name)
            if (row["poem_sha256"]==digest and row["status"]=="completed" and row.get("pipeline_revision")==PIPELINE_REVISION and row.get("candidates") and normalize_options(row.get('settings') or {})==settings):
                return row
        return None

    def start(self,job_id,poem,settings=None,*,revision=None):
        implicit_settings=settings is None
        settings=normalize_options(settings if settings is not None else {})
        with self.guard:
            existing=self.find(job_id,poem,settings) if revision is None else None
            if existing:return existing
            if self.active:
                existing=self.get(self.active)
                if (existing["job_id"]==job_id and existing["poem_sha256"]==fingerprint(poem)
                        and revision is None and normalize_options(existing.get('settings') or {})==settings): return existing
                raise ValueError("另一批音频正在生成，请等它完成。")
            batch=uuid4().hex
            root=self.root/batch
            root.mkdir(parents=True)
            data={"id":batch,"job_id":job_id,"poem_sha256":fingerprint(poem),"status":"running","candidates":[],"settings":settings,"pipeline_revision":PIPELINE_REVISION}
            if revision is not None:data['revision']=deepcopy(revision)
            write(root/"batch.json",data)
            self.active=batch
            def worker():
                current=deepcopy(data)
                try:
                    effective=settings
                    if revision is not None:
                        from .audio_revision import plan_adjustment
                        current['stage']='planning_adjustment';write(root/'batch.json',current)
                        effective,summary=plan_adjustment(poem,settings,revision['notes'],model=revision.get('dialogue_model','default'))
                        current.update(settings=effective,adjustment=summary)
                    current['stage']='synthesizing';write(root/'batch.json',current)
                    generated=render_batch(poem,root) if implicit_settings else render_configured_batch(poem,root,effective)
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
