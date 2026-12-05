from pathlib import Path
import json

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = ROOT / 'docs/poetry-selection/现代诗重新选读100首.md'

def add(author, entries):
    p = HERE / 'records.json'
    rows = json.loads(p.read_text(encoding='utf-8')) if p.exists() else []
    for title, url, reason in entries:
        assert not any(r['author'] == author and r['title'] == title for r in rows)
        rows.append(dict(author=author, title=title, reading_url=url, reason=reason,
                         training_approved=False, full_text_included=False))
    p.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf-8')
    parts = ['# 现代诗重新选读\n',
             '按新名单重新选材。阅读链接用于查看原作；选入理由是对作品的分析，不是诗歌正文，也不表示已取得训练授权。\n']
    for i, r in enumerate(rows, 1):
        parts += [f'## {i:03d}　{r["title"]}\n',
                  f'[阅读原作或来源页]({r["reading_url"]})\n',
                  '选入理由：' + r['reason'] + '\n']
    OUT.write_text('\n'.join(parts), encoding='utf-8')
    print(f'Wrote {author}: {len(entries)} entries; total {len(rows)}', flush=True)
