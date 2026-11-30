"""Reuse audited senses, without inheriting the old poem's contextual decision."""
import hashlib
import json
import re
from pathlib import Path

from .context_review import body_hash

FIELDS=('character','pinyin','sense','tone','rhyme','source','source_quote')


def collect_packets(root, directories):
    root=Path(root).resolve();cards={};packets=[];keys={}
    for directory in directories:
        folder=(root/directory).resolve()
        if not folder.is_relative_to(root):raise ValueError('packet outside project')
        paths={name:folder/name for name in ('submission-review.json','reading-review.json')}
        raw={name:path.read_bytes() for name,path in paths.items()}
        gate=json.loads(raw['submission-review.json']);ledger=json.loads(raw['reading-review.json'])
        poem=gate.get('poem')
        if gate.get('status')!='ready_to_submit' or not isinstance(poem,dict):
            raise ValueError('packet has no reviewed final body')
        sha=body_hash(poem['lines'])
        if (gate.get('body_sha256')!=sha or ledger.get('body_sha256')!=sha or
            ledger.get('status')!='pass' or ledger.get('reviewer_kind') not in ('assistant','human')):
            raise ValueError('stale or incomplete reading ledger')
        expected={(i,j,c) for i,line in enumerate(poem['lines'],1)
            for j,c in enumerate(re.findall(r'[\u4e00-\u9fff]',line),1)}
        rows=ledger.get('decisions',[])
        actual=[(r.get('line'),r.get('position'),r.get('character')) for r in rows]
        if len(actual)!=len(expected) or set(actual)!=expected:
            raise ValueError('incomplete or duplicate reading positions')
        origin=str(folder.relative_to(root)).replace('\\','/')
        for row in rows:
            card=ledger.get('source_cards',{}).get(row.get('card_id'))
            if (not isinstance(card,dict) or card.get('verified') is not True or
                row.get('source_verified') is not True or card.get('tone') not in ('P','Z') or
                any(not isinstance(card.get(k),str) or not card[k].strip() for k in FIELDS) or
                any(row.get(k)!=card[k] for k in FIELDS)):
                raise ValueError('unbound or unverified source card')
            value={k:card[k] for k in FIELDS}
            key=json.dumps(value,ensure_ascii=False,sort_keys=True)
            cid=keys.setdefault(key,'reviewed-'+hashlib.sha256(key.encode()).hexdigest()[:24])
            if cid not in cards:cards[cid]={**value,'verified':True,'review_origins':[]}
            cards[cid]['review_origins'].append({'packet':origin,'body_sha256':sha,
                'line':row['line'],'position':row['position'],'original_card_id':row['card_id']})
        packets.append({'directory':origin,'body_sha256':sha,'positions':len(rows),
            'file_sha256':{name:hashlib.sha256(value).hexdigest() for name,value in raw.items()}})
    return {'scope':'Audited source senses, not automatic approval for a new poem',
        'context_policy':'Select a fitting sense again in every new body; absence or ambiguity remains unknown',
        'license_note':'Original source URLs and quotations retained per card; CC-CEDICT attribution in third_party/cc-cedict/manifest.json',
        'packets':packets,'cards':cards}
