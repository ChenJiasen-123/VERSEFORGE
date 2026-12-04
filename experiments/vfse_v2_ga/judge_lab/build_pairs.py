"""Explicit informative contrasts, not a random population sample; sides seeded."""
import random
from build_pool import load,dump,SEED
SPECS=[('vfse2-p045','g4-C-03'),('vfse2-p146','g4-C-04'),('vfse2-p072','g4-C-07'),('vfse2-p074','g6-C-02'),('g6-C-01','g6-B-01'),('g6-C-02','g6-B-02'),('g6-C-04','g6-B-05'),('g6-C-06','g6-B-07'),('g5-C-07','g4-C-07'),('g6-B-05','g4-C-03'),('g5-C-02','g6-C-04'),('g5-C-04','g4-C-04')]
def find(prefix):
    matches=[p for p in load('pool_v1.json') if p['poem_id'].startswith(prefix)]
    assert len(matches)==1; return matches[0]
def prepare():
    already=set(load('sample_key.json')['mapping'].values())
    needed={find(x)['poem_id'] for spec in SPECS for x in spec}
    needed.update(p['poem_id'] for p in load('pool_v1.json') if p['source_group']=='gen6_C')
    extra=[p for p in load('pool_v1.json') if p['poem_id'] in needed-already]
    random.Random(SEED+1).shuffle(extra)
    dump('supplement_key.json',{f'S{i:02d}':p['poem_id'] for i,p in enumerate(extra,1)})
    anon=[dict(anonymous_id=f'S{i:02d}',title=p['title'],text=p['text']) for i,p in enumerate(extra,1)]
    dump('anonymous_supplement.json',anon)
    print(__import__('json').dumps(anon,ensure_ascii=False,indent=2))
def main():
    scores={load('sample_key.json')['mapping'][s['anonymous_id']]:s for s in load('v7_scores.json')['scores']}
    scores.update({load('supplement_key.json')[s['anonymous_id']]:s for s in load('v7_supplement.json')['scores']})
    rng=random.Random(SEED+2); pairs=[]; keys=[]
    for i,spec in enumerate(SPECS,1):
        poems=[find(x) for x in spec]; rng.shuffle(poems)
        pair={'pair_id':f'Q{i:02d}','category':'诗歌对读','topic':poems[0]['topic'] if poems[0]['topic']==poems[1]['topic'] else '自由对读'}
        key={'pair_id':pair['pair_id'],'design_category':['human_vs_high_v6','gen6_C_vs_B','taste_contrast'][(i-1)//4]}
        for side,p in zip(('left','right'),poems):
            pair[side]={k:p[k] for k in ('title','text')}
            key[side]={k:p[k] for k in ('poem_id','source_group','source_path','source_index','old_v6')}; key[side]['v7']=scores[p['poem_id']]
        for version in ('v6','v7'):
            def val(side):
                return key[side]['old_v6']['score_100'] if version=='v6' and key[side]['old_v6'] else key[side]['v7']['score_100'] if version=='v7' else None
            a,b=val('left'),val('right')
            key[version+'_judgment']=None if a is None or b is None else 'left' if a-b>5 else 'right' if b-a>5 else 'both_good' if min(a,b)>=75 else 'both_weak'
        keys.append(key); pairs.append(pair)
    dump('blind_pairs_v1.json',pairs)
    dump('blind_key_v1.json',{'seed':SEED+2,'policy':'Difference >5/100 gives a winner; otherwise both_good if both >=75, else both_weak. v6 missing for corpus: excluded, never imputed. Four-way exact agreement and directional agreement reported separately.','pairs':keys})
if __name__=='__main__':
    import sys
    prepare() if '--prepare' in sys.argv else main()
