"""Rebuild the production reading registry from explicit audited packets."""
import json
from pathlib import Path
from poetry_agent.reviewed_registry import collect_packets

ROOT=Path(__file__).resolve().parent
PACKETS=(
    'runs/joy-allusion-revision-01',
    'research/chef-expression-01-final',
    'research/complete-poem-examples-01/original-teaching-v3',
    'research/night-song-teaching-03',
    'research/spring-painting-thinking-final-01',
    'research/poem-only-final-audit-01',
    'research/fuzhou-qilv-teaching-01',
)

if __name__=='__main__':
    registry=collect_packets(ROOT,PACKETS)
    (ROOT/'poetry_agent/data/reviewed-reading-cards.json').write_text(
        json.dumps(registry,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'packets':len(registry['packets']),'cards':len(registry['cards']),
        'characters':len({c['character'] for c in registry['cards'].values()})}))
