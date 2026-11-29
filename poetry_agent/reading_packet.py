"""Full-poem pronunciation evidence packet; never a meter-driven reading chooser."""
import gzip
import hashlib
import json
import re
from pathlib import Path
from .context_review import body_hash
from .rhyme_data import historical_lexicon

ROOT=Path(__file__).resolve().parents[1]


def choose_contextual_entries(packet,client,*,save_response=lambda _:None):
    """Choose actual dictionary entries without exposing metrical targets."""
    cases=[{'id':c['id'],'line':c['line'],'character':c['character'],'position':c['position'],
            'entries':[{'index':i,**r} for i,r in enumerate(c['modern_dictionary_candidates'])]}
           for c in packet['cases']]
    response=client.complete('逐字按句中实际意义选择字典条目，不推测目标格律。返回JSON {"choices":[{"id":"给定字位","entry_index":0,"definition_index":0,"rationale":"本句为何取此义"}]}。两种index均从0计。definition_index指所选条目definitions数组的下标。不确定时两个index均为null并解释。必须全量覆盖，不补造字典读音，不把普通话声调当历史平仄。',
        json.dumps({'cases':cases},ensure_ascii=False),timeout=90,max_tokens=12000,thinking='disabled')
    save_response(response)
    rows=json.loads(response['content']).get('choices');index={c['id']:c for c in cases};seen=set()
    if not isinstance(rows,list) or len(rows)!=len(cases):raise ValueError('incomplete context reading')
    for row in rows:
        key=row.get('id');entry=row.get('entry_index')
        if key not in index or key in seen:raise ValueError('unknown or duplicate contextual position')
        seen.add(key)
        if not isinstance(row.get('rationale'),str) or not row['rationale'].strip():raise ValueError('missing context reason')
        if entry is None:
            if row.get('definition_index') is not None:raise ValueError('abstention must not select a definition')
            continue
        options=index[key]['entries']
        if type(entry) is not int or not 0<=entry<len(options):raise ValueError('unknown dictionary entry')
        chosen=options[entry];definition=row.get('definition_index')
        if type(definition) is not int or not 0<=definition<len(chosen['definitions']):
            raise ValueError('unknown dictionary definition')
        row['sense']=chosen['definitions'][definition]
        row['dictionary_entry']=chosen
    return {'body_sha256':packet['body_sha256'],'choices':rows,'response':response,
            'status':'context_proposed','historical_readings_verified':False,
            'scope':'dictionary selection with actual definition evidence; historical mapping still separate'}


def dictionary_index(directory=None):
    directory=Path(directory or ROOT/'third_party/cc-cedict')
    manifest=json.loads((directory/'manifest.json').read_text(encoding='utf-8'))
    raw=(directory/'cedict.txt.gz').read_bytes()
    if hashlib.sha256(raw).hexdigest()!=manifest['sha256_gzip']:
        raise ValueError('dictionary snapshot hash mismatch')
    decoded=gzip.decompress(raw)
    if hashlib.sha256(decoded).hexdigest()!=manifest['sha256_text']:
        raise ValueError('dictionary text hash mismatch')
    index={}
    for line in decoded.decode('utf-8').splitlines():
        m=re.fullmatch(r'(\S+) (\S+) \[([^]]+)\] /(.*)/',line)
        if not m or len(m[1])!=1 or len(m[2])!=1:continue
        for character in set((m[1],m[2])):
            index.setdefault(character,[]).append({'pinyin_numbered':m[3],
                'definitions':m[4].split('/'),'source_quote':line,'source':manifest['source']})
    return index,manifest


def build_reading_packet(poem,dictionary=None,lexicon=None):
    if dictionary is None:dictionary,manifest=dictionary_index()
    else:manifest=None
    lexicon=historical_lexicon() if lexicon is None else lexicon
    cases=[]
    for i,original in enumerate(poem['lines'],1):
        line=''.join(re.findall(r'[\u4e00-\u9fff]',original))
        for j,character in enumerate(line,1):
            historical=[{'tone':r.tone,'rhyme':r.rhyme,'source':r.source} for r in lexicon.get(character,())]
            cases.append({'id':f'{i}-{j}','line':line,'position':j,'character':character,
                          'modern_dictionary_candidates':dictionary.get(character,[]),
                          'historical_memberships':historical,
                          'historical_scope':'partial inventory; no automatic mapping from modern senses',
                          'requires_contextual_decision':True})
    return {'body_sha256':body_hash(poem['lines']),'cases':cases,'dictionary_snapshot':manifest,
            'status':'evidence_only','reading_verified':False,
            'missing_modern_positions':[c['id'] for c in cases if not c['modern_dictionary_candidates']],
            'missing_historical_positions':[c['id'] for c in cases if not c['historical_memberships']],
            'policy':'No target tone pattern supplied; source evidence does not itself select contextual reading.'}
