"""Corpus extraction, deterministic splitting, and anonymized reference selection for VFSE-V2.

Reuses ``poetry_agent.style.corpus.load_corpus`` and ``poetry_agent.style.corpus.clean``
for UTF-8 parsing, duplicate detection, normalization, and schema validation.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from poetry_agent.style.corpus import clean, digest, load_corpus
from poetry_agent.style.similarity import Index as SimilarityIndex

DEFAULT_EXTRACT_PATH = Path(r"C:\Users\Linza\Documents\workspace\VFSE-v2\extract.txt")
DEFAULT_CORPUS_PATH = Path(__file__).resolve().parent / "data" / "corpus.jsonl"

TIER_ORDER = {"core": 0, "A": 1, "S": 2}

_DIVIDER_RE = re.compile(r"^[─\-]{10,}$")
_HEADER_RE = re.compile(r"^第\s*(\d+)\s*页[\s\u3000]+《([^》]+)》(?:[\s\u3000]*(.*))?$")
_PAREN_NOTE_RE = re.compile(r"[（(]([^）)]+)[）)]")
_IMAGE_RE = re.compile(r"^图片[：:]\s*(.+)$")


def _clean_title_and_note(raw_title: str, trailing: str) -> tuple[str, list[str]]:
    notes: list[str] = []
    for match in _PAREN_NOTE_RE.finditer(trailing or ""):
        note = match.group(1).strip()
        if note:
            notes.append(note)
    cleaned_title = _PAREN_NOTE_RE.sub("", raw_title).strip()
    return cleaned_title, notes


def parse_extract(extract_path: Path | str = DEFAULT_EXTRACT_PATH) -> list[dict]:
    """Parse ``extract.txt`` into raw poem dicts before train/held_out split assignment."""
    path = Path(extract_path)
    lines = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n").replace("\r", "\n").split("\n")

    records: list[dict] = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i].strip()
        if not _DIVIDER_RE.match(line):
            i += 1
            continue
        if i + 2 >= n or not _DIVIDER_RE.match(lines[i + 2].strip()):
            i += 1
            continue
        header_line = lines[i + 1].strip()
        header_match = _HEADER_RE.match(header_line)
        if not header_match:
            raise ValueError(f"无法解析第 {i + 2} 行标题头：{header_line!r}")
        page = int(header_match.group(1))
        title, notes = _clean_title_and_note(header_match.group(2), header_match.group(3) or "")
        i += 3

        body_lines: list[str] = []
        image_file: str | None = None
        while i < n:
            cur = lines[i].rstrip()
            stripped = cur.strip()
            if _DIVIDER_RE.match(stripped):
                break
            img_match = _IMAGE_RE.match(stripped)
            if img_match:
                image_file = img_match.group(1).strip()
                i += 1
                break
            body_lines.append(stripped)
            i += 1

        while body_lines and not body_lines[0]:
            body_lines.pop(0)
        while body_lines and not body_lines[-1]:
            body_lines.pop()

        text = "\n".join(body_lines)
        if not text:
            raise ValueError(f"第 {page} 页《{title}》正文为空")

        poem_id = f"vfse2-p{page:03d}"
        metadata: dict = {
            "page": page,
            "image_file": image_file,
            "source_verified": True,
            "is_translation": False,
            "is_fragment": False,
            "is_duplicate": False,
            "misattributed": False,
        }
        if notes:
            metadata["notes"] = notes
            metadata["raw_annotation"] = "；".join(notes)
            metadata["untitled_in_source"] = any("原页无标题" in note for note in notes)
            metadata["inverted_photo"] = any("倒置" in note for note in notes)

        records.append({
            "poem_id": poem_id,
            "title": title,
            "text": text,
            "source": "VFSE-v2 extract.txt (同一本诗集单页照片文字提取)",
            "source_url": None,
            "genre": "modern",
            "period": "contemporary",
            "copyright": "user-provided-extract",
            "metadata": metadata,
        })

    return records


def build_corpus_from_extract(
    extract_path: Path | str = DEFAULT_EXTRACT_PATH,
    output_jsonl_path: Path | str = DEFAULT_CORPUS_PATH,
    *,
    train_count: int = 24,
) -> list[dict]:
    """Parse ``extract.txt``, assign deterministic 24/12 sha256-ranked splits, validate, and export JSONL."""
    records = parse_extract(extract_path)
    if len(records) <= train_count:
        raise ValueError(f"语料总数 {len(records)} 不足以切分 {train_count} 篇训练集")

    ranked_ids = sorted(
        (rec["poem_id"] for rec in records),
        key=lambda pid: (hashlib.sha256(pid.encode("utf-8")).hexdigest(), pid),
    )
    train_ids = set(ranked_ids[:train_count])
    for rec in records:
        rec["split"] = "train" if rec["poem_id"] in train_ids else "held_out"

    records.sort(key=lambda rec: rec["metadata"]["page"])

    cleaned, notices = clean(records)
    if notices:
        raise ValueError(f"语料清洗发现异常标记：{notices}")

    train_rows = [r for r in cleaned if r["split"] == "train"]
    held_rows = [r for r in cleaned if r["split"] == "held_out"]
    train_id_set = {r["poem_id"] for r in train_rows}
    held_id_set = {r["poem_id"] for r in held_rows}
    if train_id_set & held_id_set:
        raise ValueError("train 与 held_out 存在重叠 poem_id")

    train_body_hashes = {hashlib.sha256(r["text"].encode("utf-8")).hexdigest() for r in train_rows}
    held_body_hashes = {hashlib.sha256(r["text"].encode("utf-8")).hexdigest() for r in held_rows}
    if train_body_hashes & held_body_hashes:
        raise ValueError("train 与 held_out 存在相同正文 SHA-256")
    if len(train_body_hashes) != len(train_rows) or len(held_body_hashes) != len(held_rows):
        raise ValueError("语料内部存在重复正文 SHA-256")

    out_path = Path(output_jsonl_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        "\n".join(json.dumps(rec, ensure_ascii=False) for rec in records) + "\n",
        encoding="utf-8",
    )
    return records


def _is_excluded(row, exclude_flags) -> bool:
    metadata = row.get("metadata") or {}
    return any(bool(metadata.get(flag)) for flag in exclude_flags)


def _sort_key(row):
    metadata = row.get("metadata") or {}
    tier = metadata.get("tier")
    rank = metadata.get("core_rank")
    return (
        TIER_ORDER.get(tier, 9),
        rank if isinstance(rank, int) else 9999,
        str(row["poem_id"]),
    )


def _public_poem(row):
    text = row["text"]
    return {
        "poem_id": row["poem_id"],
        "title": row.get("title"),
        "text": text,
        "source": row.get("source"),
        "source_url": row.get("source_url"),
        "genre": row.get("genre"),
        "period": row.get("period"),
        "split": row.get("split"),
        "copyright": row.get("copyright"),
        "metadata": row.get("metadata") or {},
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "han_length": len(re.sub(r"[^\u3400-\u9fff]", "", text)),
    }


def _select(rows, *, split, explicit_ids, count, id_prefix, exclude_flags, max_chars, label,
            target_name=None, target_aliases=None, exclude_name=False):
    by_id = {row["poem_id"]: row for row in rows}
    names = [n for n in ([target_name] + list(target_aliases or [])) if n]
    if explicit_ids:
        selected = []
        notices = []
        for poem_id in explicit_ids:
            if poem_id not in by_id:
                raise ValueError(f"{label}：找不到 poem_id {poem_id}")
            row = by_id[poem_id]
            if row.get("split") != split:
                raise ValueError(f"{label}：{poem_id} 的 split 不是 {split}")
            if _is_excluded(row, exclude_flags):
                raise ValueError(f"{label}：{poem_id} 被排除标记命中")
            if max_chars and len(row["text"]) > max_chars:
                notices.append({"poem_id": poem_id, "warning": f"正文超过 max_chars={max_chars}，按原文保留未截断"})
            if exclude_name and any(name in row["text"] for name in names):
                raise ValueError(f"{label}：{poem_id} 正文含诗人姓名；请改用其他作品，或显式关闭 exclude_target_name_in_auto_selection")
            selected.append(row)
        return selected, notices

    candidates = []
    for row in rows:
        if row.get("split") != split:
            continue
        if id_prefix and not str(row["poem_id"]).startswith(id_prefix):
            continue
        if _is_excluded(row, exclude_flags):
            continue
        if max_chars and len(row["text"]) > max_chars:
            continue
        if exclude_name and any(name in row["text"] for name in names):
            continue
        candidates.append(row)
    candidates.sort(key=_sort_key)
    if len(candidates) < count:
        raise ValueError(f"{label}：符合条件的诗只有 {len(candidates)} 篇，少于所需 {count} 篇")
    return candidates[:count], []


def _compute_reference_diversity(texts: list[str]) -> dict:
    try:
        from .metrics import reference_diversity  # type: ignore
        return reference_diversity(texts)
    except ImportError:
        pass

    if len(texts) < 2:
        return {
            "pairs": 0,
            "mean_style_similarity": None,
            "max_style_similarity": None,
            "min_style_similarity": None,
        }
    index = SimilarityIndex(texts)
    scores = []
    for i in range(len(texts)):
        sims = index.similarity(texts[i])
        for j in range(i + 1, len(texts)):
            scores.append(sims[j])
    return {
        "pairs": len(scores),
        "mean_style_similarity": round(sum(scores) / len(scores), 4) if scores else None,
        "max_style_similarity": round(max(scores), 4) if scores else None,
        "min_style_similarity": round(min(scores), 4) if scores else None,
    }


def load_selection(config: dict, project_root: Path) -> dict:
    corpus_cfg = config["corpus"]
    path = Path(corpus_cfg["path"])
    if not path.is_absolute():
        path = project_root / path
    if not path.exists():
        raise FileNotFoundError(f"找不到参考语料：{path}")
    rows, source_notices = load_corpus(path)
    references, ref_notices = _select(
        rows, split=corpus_cfg["reference_split"],
        explicit_ids=corpus_cfg.get("reference_poem_ids") or [],
        count=corpus_cfg["reference_count"],
        id_prefix=corpus_cfg.get("id_prefix"), exclude_flags=corpus_cfg["exclude_flags"],
        max_chars=corpus_cfg.get("max_reference_chars"), label="参考集",
        target_name=corpus_cfg.get("target_name"), target_aliases=corpus_cfg.get("target_aliases"),
        exclude_name=corpus_cfg.get("exclude_target_name_in_auto_selection", True),
    )
    held_out, held_notices = _select(
        rows, split=corpus_cfg["held_out_split"],
        explicit_ids=corpus_cfg.get("held_out_poem_ids") or [],
        count=corpus_cfg["held_out_count"],
        id_prefix=corpus_cfg.get("id_prefix"), exclude_flags=corpus_cfg["exclude_flags"],
        max_chars=corpus_cfg.get("max_held_out_chars"), label="留出集",
        target_name=corpus_cfg.get("target_name"), target_aliases=corpus_cfg.get("target_aliases"),
        exclude_name=corpus_cfg.get("exclude_target_name_in_auto_selection", True),
    )
    ref_ids = {row["poem_id"] for row in references}
    held_ids = {row["poem_id"] for row in held_out}
    overlap = ref_ids & held_ids
    if overlap:
        raise ValueError(f"参考集与留出集重叠：{sorted(overlap)}")
    ref_hashes = {hashlib.sha256(row["text"].encode("utf-8")).hexdigest() for row in references}
    held_hashes = {hashlib.sha256(row["text"].encode("utf-8")).hexdigest() for row in held_out}
    if ref_hashes & held_hashes:
        raise ValueError("参考集与留出集存在正文完全相同的诗")

    public_refs = [_public_poem(row) for row in references]
    public_held = [_public_poem(row) for row in held_out]
    return {
        "source_path": str(path),
        "corpus_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "corpus_manifest_hash": digest([_public_poem(row) for row in rows]),
        "source_notices": source_notices,
        "selection_notices": ref_notices + held_notices,
        "selection_rule": {
            "reference": "split=reference_split; id_prefix; exclude_flags; max_reference_chars; sort by tier/core_rank/poem_id; take reference_count",
            "held_out": "same rule on held_out_split; never used during optimization",
            "explicit_ids": bool(corpus_cfg.get("reference_poem_ids") or corpus_cfg.get("held_out_poem_ids")),
        },
        "references": public_refs,
        "held_out": public_held,
        "reference_diversity": _compute_reference_diversity([p["text"] for p in public_refs]),
        "target_name": corpus_cfg["target_name"],
        "target_aliases": corpus_cfg.get("target_aliases") or [],
    }


def anonymous_references(references: list[dict], include_title=False) -> list[dict]:
    """The only representation sent to initialization/analysis/judging.

    The poet name, source URL, notebook id and split are deliberately omitted.
    """
    rows = []
    for index, poem in enumerate(references, 1):
        row = {"label": f"参考作品{index}", "text": poem["text"]}
        if include_title and poem.get("title"):
            row["title"] = poem["title"]
        rows.append(row)
    return rows


def reference_texts(selection: dict, kind="references") -> list[str]:
    return [poem["text"] for poem in selection[kind]]


def _han_normalize(text: str) -> str:
    return re.sub(r"[^\u3400-\u9fff]", "", text)


def reference_ngrams(references: list[dict], n: int) -> set[str]:
    grams = set()
    for poem in references:
        body = _han_normalize(poem["text"])
        for i in range(max(0, len(body) - n + 1)):
            grams.add(body[i:i + n])
    return grams


def reference_lines(references: list[dict], min_chars=4) -> list[str]:
    result = []
    for poem in references:
        for line in poem["text"].splitlines():
            body = _han_normalize(line)
            if len(body) >= min_chars:
                result.append(body)
    return result


def reference_payload(selection: dict, kind="references") -> dict:
    return {
        "reference_poems": anonymous_references(selection[kind]),
        "reference_count": len(selection[kind]),
    }


if __name__ == "__main__":
    records = build_corpus_from_extract(DEFAULT_EXTRACT_PATH, DEFAULT_CORPUS_PATH)
    train_count = sum(1 for r in records if r["split"] == "train")
    held_out_count = sum(1 for r in records if r["split"] == "held_out")
    print(f"Exported {len(records)} poems to {DEFAULT_CORPUS_PATH} (train={train_count}, held_out={held_out_count})")
