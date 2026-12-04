"""Resolve candidate line IDs to exact evidence without retyping source text."""
from copy import deepcopy


def evidence_catalog(title, body):
    spans = {"T": title} if title.strip() else {}
    spans.update({f"L{i}": line for i, line in enumerate(body.splitlines(), 1) if line.strip()})
    return spans


def resolve_evidence(catalog, ids):
    if not isinstance(ids, list) or not 1 <= len(ids) <= 3:
        raise ValueError("expected 1–3 evidence IDs")
    if any(not isinstance(i, str) or i not in catalog for i in ids) or len(set(ids)) != len(ids):
        raise ValueError("unknown or repeated evidence ID")
    return [catalog[i] for i in ids]

EVIDENCE_CONTRACT = """评审维度、分数定义与原规则不变。本段只替换引文格式：
每个 dimensions.<维度>.evidence 必须返回 1—3 个不重复的、来自待评诗的
candidate_evidence_spans 键（例如 L2、L4；T 代表标题）。不得抄录诗文、发明 ID，
或以参考作品提供证据。选最能支撑该维度判断的最小行集。请仍在理由中解释
这些行如何支撑你的判断；选中的行由程序回查，禁止把 ID 当作解释。"""

def attach_candidate_evidence(payload, title, body):
    # Do not include source, author identity, benchmark labels, or scores.
    return {**payload, "candidate_evidence_spans": evidence_catalog(title, body)}

def validate_id_evidence(value, validator, catalog):
    """Validate exact IDs against the candidate only; never fail open."""
    issues=list(validator(value))
    dims=value.get("dimensions") if isinstance(value,dict) else None
    if not isinstance(dims,dict):
        return issues
    for key, item in dims.items():
        if not isinstance(item,dict):
            continue
        try:
            resolve_evidence(catalog,item.get("evidence"))
        except ValueError as exc:
            issues.append(f"{key}.evidence: {exc}")
    return issues

def bind_id_evidence(value, validator, catalog):
    issues=validate_id_evidence(value,validator,catalog)
    if issues:
        raise ValueError("; ".join(issues))
    out=deepcopy(value)
    for item in out["dimensions"].values():
        ids=item["evidence"][:]
        item["evidence_ids"]=ids
        item["evidence"]=resolve_evidence(catalog,ids)
    return out

