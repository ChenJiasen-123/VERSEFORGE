"""Live blind rematch with one frozen stock expansion per topic."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import random
import sys

from gen8_human_screen import OUT as ORIGINAL_OUT, TOPICS, m, prepare, render
from experiments.vfse_v2_ga.generator import expand_topic_scene, generate_poem
from poetry_agent.core import load_vfse_v2_expansion_prompt

OUT=m.BASE/"runs"/"gen8-scene-blind-20261203"
REVIEW=Path.home()/"Documents"/"VerseForge Gen8 Scene Review 2026-12-03.html"
BALLOT="verseforge-gen8-scene-ballot.json"
MODE="vfse_v2_expand"

def digest(s):
    return sha256(s.encode()).hexdigest()

class FrozenScene:
    mock=False
    def __init__(self, writer, topic, scene):
        self.writer,self.topic,self.scene=writer,topic,scene
    def call_json(self, **kwargs):
        data=json.loads(kwargs["user"])
        if data.get("topic")!=self.topic:
            raise ValueError("Unexpected topic")
        if kwargs["purpose"]=="vfse_v2_expand_scene":
            if data.get("expansion_mode")!=MODE:
                raise ValueError("Wrong expansion mode")
            anchor=deepcopy(self.scene["anchor"])
            issues=kwargs["validator"](anchor)
            if issues: raise ValueError(issues)
            return anchor,{"source":"frozen_same_topic_anchor"}
        if kwargs["purpose"]!="rpe_generate_poem" or data.get("scene_expansion_anchor")!=self.scene["formatted"]:
            raise ValueError("Missing or changed anchor")
        return self.writer.call_json(**kwargs)

def main():
    cfg,prompts,parent=prepare()
    cfg["generation"]["expansion_mode"]=MODE
    cfg["budget"].update(max_api_calls=12,max_total_tokens=100000,max_parse_retries=0)
    hashes={name:digest(prompt) for name,prompt in prompts.items()}
    old=m.read(ORIGINAL_OUT/"manifest.json")
    assert hashes==old["prompts"] and parent==old["parent_id"] and TOPICS==old["topics"]
    if "--live" not in sys.argv:
        from experiments.vfse_v2_ga.generator import _format_expansion_anchor
        anchor={"topic_route":"concrete_to_abstract","entry_anchor":"纸的触感","world_scale":"触感与记忆",
                "stance_and_relation":"在场","arc_turn":"由触感勾连记忆","avoid":"抽象口号"}
        scen={"anchor":anchor,"formatted":_format_expansion_anchor(anchor)}
        tid,topic=next(iter(TOPICS.items()))
        calls=[]
        class Stub:
            def call_json(self,**kw):
                result={"title":"纸面","lines":["指尖摸到一道边","它比记忆薄"]}
                assert kw["validator"](result)==[]
                calls.append(json.loads(kw["user"]))
                return result,{}
        for prompt in prompts.values():
            d=generate_poem(FrozenScene(Stub(),topic,scen),cfg,prompt,
                {"id":tid,"topic":topic,"genre":"modern","max_lines":12},cache_variant="offline")
            assert d["ok"] and d["form_ok"] and d["expansion_anchor"]==anchor
        assert len(calls)==3 and len({x["scene_expansion_anchor"] for x in calls})==1
        print("Offline test passed: real writer path receives identical expansion for all variants.",flush=True)
        return
    resume="--resume" in sys.argv
    if resume:
        prior=m.read(OUT/"manifest.json")
        if prior["prompts"]!=hashes or prior["expander_prompt_sha256"]!=digest(load_vfse_v2_expansion_prompt()):
            raise SystemExit("Prompt or expansion config changed")
        scenes,results=m.read(OUT/"anchors.json"),m.read(OUT/"drafts.json")
        previous=m.read(OUT/"summary.json")
        old_review=m.read(OUT/"review_key.json")["review_id"]
        if previous["complete_topics"]!=1 or set(scenes)!={"V1"} or len(results)!=3 or (OUT/"resume_started").exists():
            raise SystemExit("Unexpected checkpoint or already resumed")
        if not REVIEW.exists() or old_review not in REVIEW.read_text(encoding="utf-8"):
            raise SystemExit("Expected unpublished partial review")
        (OUT/"resume_started").touch(exist_ok=False)
    else:
        OUT.mkdir(parents=True,exist_ok=False)
        for name,p in prompts.items():
            (OUT/f"{name}.txt").write_text(p+"\n",encoding="utf-8")
        m.write(OUT/"manifest.json",{"parent_id":parent,"prompts":hashes,"topics":TOPICS,
            "expander_prompt_sha256":digest(load_vfse_v2_expansion_prompt()),"shared_expansion":True,
            "generation":cfg["generation"],"api_limit":12,"selection":"human pending"})
        scenes,results={},{}
    writer,_,_=m.make_live_llms(cfg,OUT/"live",project_root=m.ROOT)
    if writer.client.model!=m.read(ORIGINAL_OUT/"summary.json")["model"]:
        raise SystemExit("Writer differs from original fixed trial")
    if resume:
        m.restore_budget_from_ledger(writer.budget,OUT/"live"/"ledger.jsonl")
        print("Resuming only unfinished topics; saved four calls not repeated.",flush=True)
    else:
        print("Running 3 scene expansions and up to 9 writer calls, no paid judge.",flush=True)
    def run_topic(tid,topic):
        task={"id":tid,"topic":topic,"genre":"modern","max_lines":12}
        scen=expand_topic_scene(writer,cfg,task,cache_variant=f"scene-rematch:{tid}")
        if not scen or scen["anchor"].get("topic_route") not in ("abstract_to_concrete","concrete_to_abstract"):
            return tid,None,{}
        def one(name,prompt):
            d=generate_poem(FrozenScene(writer,topic,scen),cfg,prompt,task,
                            cache_variant=f"scene-rematch:{tid}:{hashes[name]}")
            if d.get("ok") and d.get("expansion_anchor")!=scen["anchor"]:
                raise ValueError("Anchor drift")
            return {k:d.get(k) for k in ("title","text","ok","form_ok","form_issues","expansion_mode")}
        with ThreadPoolExecutor(max_workers=3) as sub:
            calls={sub.submit(one,a,p):a for a,p in prompts.items()}
            drafts={}
            for future in as_completed(calls):
                name=calls[future]
                try: drafts[f"{tid}:{name}"]=future.result()
                except Exception as e: drafts[f"{tid}:{name}"]={"error":type(e).__name__}
        return tid,{"anchor":scen["anchor"],"formatted":scen["formatted"]},drafts
    # At most three paid requests simultaneously: complete each topic before starting the next.
    for tid,topic in TOPICS.items():
        if tid in scenes: continue
        try:
            k,scene,ds=run_topic(tid,topic)
        except Exception as e:
            print("Stopped at",tid,type(e).__name__,flush=True)
            break
        if scene: scenes[k]=scene
        results.update(ds)
        m.write(OUT/"anchors.json",scenes)
        m.write(OUT/"drafts.json",results)
        print(tid,"anchor",bool(scene),"valid",sum(bool(x.get("ok") and x.get("form_ok")) for x in ds.values()),flush=True)
    order=list(prompts)
    random.SystemRandom().shuffle(order)
    assignments={tid:dict(zip("ABC",order[i:]+order[:i])) for i,tid in enumerate(TOPICS)
                 if tid in scenes and all(results.get(f"{tid}:{a}",{}).get("form_ok") for a in prompts)}
    bid="vf-scene-"+digest(json.dumps(results,sort_keys=True))[:12]
    m.write(OUT/"review_key.json",{"review_id":bid,"assignments":assignments,"hashes":hashes})
    m.write(OUT/"summary.json",{"complete_topics":len(assignments),"scene_count":len(scenes),"usage":writer.budget.summary(),
          "model":writer.client.model,"valid_drafts":sum(bool(x.get("ok") and x.get("form_ok")) for x in results.values())})
    if assignments:
        page=render(bid,assignments,results).replace("三首短诗，匿名对照","场景扩写版 · 短诗盲评").replace(
                "verseforge-gen8-ballot.json",BALLOT)
        if resume:
            tmp=REVIEW.with_suffix(".html.tmp")
            with tmp.open("x",encoding="utf-8") as f: f.write(page)
            tmp.replace(REVIEW)
        else:
            with REVIEW.open("x",encoding="utf-8") as f: f.write(page)
    print("Complete topics:",len(assignments),flush=True)
if __name__=="__main__": main()

