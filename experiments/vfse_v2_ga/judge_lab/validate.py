"""Run: python validate.py. Fails closed on changed source or outside tracked diff."""
import json,re,hashlib,subprocess,base64
from build_pool import HERE,ROOT,load,dump,boundary
from rubric_v7 import score_v7_from_dimensions,WEIGHTS,VETO
def main():
    pool=load('pool_v1.json'); scores=load('v7_scores.json'); pairs=load('blind_pairs_v1.json'); key=load('blind_key_v1.json')
    assert abs(sum(WEIGHTS.values())-1)<1e-12
    for flag in VETO:
        assert score_v7_from_dimensions(dict.fromkeys(WEIGHTS,5),[flag])['score_100']<75
    assert len(pool)==76 and len(pairs)==12 and len(scores['scores'])==16
    ids={p['poem_id']:p for p in pool}
    for source in load('source_manifest.json'):
        assert hashlib.sha256((ROOT/source['path']).read_bytes()).hexdigest()==source['sha256']
    for p in pool:
        raw=(ROOT/p['source_path']).read_text(encoding='utf-8')
        if p['source_group'].startswith('corpus_'):
            s=json.loads(raw.splitlines()[p['source_index']-1]); assert p['text']==s['text'] and p['title']==s['title'] and p['old_v6'] is None
        else:
            s=json.loads(raw)['groups'][p['source_group'][-1]]['evaluations'][p['source_index']]
            assert p['text']==s['generation']['text'] and p['old_v6']['judge']==s['judge'] and p['old_v6']['components']==s['components']
    for s in scores['scores']+load('v7_supplement.json')['scores']:
        assert s['rejection_reason'].strip()
        assert score_v7_from_dimensions(s['dimensions'],s['taste_veto_flags'])=={k:s[k] for k in ('raw_100','multiplier','cap','score_100')}
    for p,k in zip(pairs,key['pairs']):
        assert set(p)=={'pair_id','category','topic','left','right'} and p['pair_id']==k['pair_id']
        for side in ('left','right'):
            assert set(p[side])=={'title','text'} and p[side]['text'].strip()
            assert p[side]['text']==ids[k[side]['poem_id']]['text']
    assert not re.search(r'"(?:source\w*|poem_id|author|poet|score\w*|model|group|old_v6|v7)"\s*:',json.dumps(pairs))
    html=(HERE/'poetry_blind_test.html').read_text(encoding='utf-8')
    allowed='https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js'
    assert re.findall(r'https?://[^\s"\'<>]+',html)==[allowed]
    assert ':root' not in html and not re.search(r'#[0-9a-fA-F]{3,8}\b|(?:bg|text)-(?:slate|white|black)',html)
    embedded=re.search(r'<script id="pairsData" type="application/json">(.*?)</script>',html,re.S).group(1)
    assert json.loads(embedded)==pairs
    encoded=re.search(r"const KEY_BASE64='([^']+)'",html).group(1)
    assert json.loads(base64.b64decode(encoded).decode('utf-8'))==key
    js=re.findall(r'<script>(.*?)</script>',html,re.S)[0]
    (HERE/'app.syntax-check.js').write_text(js,encoding='utf-8')
    subprocess.run(['node','--check',str(HERE/'app.syntax-check.js')],check=True)
    # Compare against baseline, not clean HEAD: user's pre-existing edits are allowed.
    before=load('boundary_before.json'); after=boundary(); dump('boundary_after.json',after)
    added=sorted(set(after['outside_status'].splitlines())-set(before['outside_status'].splitlines()))
    removed=sorted(set(before['outside_status'].splitlines())-set(after['outside_status'].splitlines()))
    assert before['outside_diff_sha256']==after['outside_diff_sha256'],'Outside tracked diff changed'
    assert not removed and all(x.startswith('?? ') for x in added),'Outside existing git status changed'
    dump('validation_result.json',{'json':True,'pool_records':len(pool),'primary_scores':16,'pairs':12,'source_integrity':True,'blind_schema_no_leak':True,'single_allowed_external_link':True,'no_root_palette':True,'embedded_data_exact':True,'node_syntax':True,'outside_tracked_diff_unchanged':True,'outside_git_state_unchanged':before==after,'concurrent_outside_untracked_additions':added,'boundary_note':'All agent writes target judge_lab. Other untracked files appeared concurrently; no outside files modified or removed by this task. Do not erase unrelated work.','browser_render':'Browser access host unavailable; Edge headless timed out at both widths. No visual pass claimed.'})
    print('PASS: JSON, sources, score replay, blind schema, HTML, JS syntax, unchanged outside tracked diff')
    if added: print('NOTE: concurrent outside untracked additions:',len(added))
if __name__=='__main__': main()
