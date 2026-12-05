from pathlib import Path
import json,hashlib,collections,datetime
r=Path('.');out=r/'research/training-material-inventory-20261202'
counts={}
for folder in ['research','runs','experiments','training']:
 fs=[p for p in (r/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts and out not in p.parents and p.suffix in ['.json','.jsonl','.md','.txt']]
 counts[folder]={'files':len(fs),'extensions':dict(collections.Counter(p.suffix for p in fs))}
selected=[r/'WORKS.md',*sorted((r/'research').glob('*.md')),*sorted((r/'research').glob('user*json')),*sorted((r/'research/user-preferences').glob('*.json')),*sorted((r/'training').rglob('*.json*')),r/'poetry_agent/data/aesthetic-examples.json',r/'poetry_agent/data/reviewed-reading-cards.json',r/'experiments/classical_expression/README.md',r/'experiments/modern_poetry_studio/README.md',r/'experiments/classical_expression/allusion-study-01/feedback-phrase-naturalness.json',r/'research/fuzhou-qilv-teaching-01/provenance.json']
entries=[]
for p in sorted(set(selected)):
 if p.is_file():entries.append({'path':p.as_posix(),'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
training=[]
for p in sorted((r/'training').rglob('*.jsonl')):
 rows=[json.loads(s) for s in p.read_text(encoding='utf-8-sig').splitlines() if s.strip()]
 training.append({'path':p.as_posix(),'records':len(rows),'families':len({x.get('family_id') for x in rows}),'approved_flag_true':sum(x.get('approved_for_training') is True for x in rows),'human_quality_label_present':sum(x.get('human_quality_label') is not None for x in rows),'reviewer_kinds':dict(collections.Counter(x.get('reviewer_kind','unspecified') for x in rows))})
d={'date':'2026-12-02','scope':'Local poetry-agent-github working tree only; structural inventory and selected reading, not exhaustive literary review; no remote sync or data curation','file_counts_not_poem_counts':counts,'selected_material_files':entries,'existing_training_records':training,'new_training_records_created':0,'selection_started':False}
(out/'inventory.json').write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'counts':counts,'indexed_files':len(entries),'existing_training':training},ensure_ascii=False))
