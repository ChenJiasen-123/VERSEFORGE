"""Loopback-only human blind review and explicit, hash-bound acceptance gate."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import random

from .config import load_config
from .discovery_judge import rubric_hash
from .judge_v3_calibration import BASE, CONFIG, LAB, ROOT, build, digest, judge_signature, read, write
from .panel_lab.calibrate_with_human import spearman


def build_review():
    path = LAB / "review_key.json"
    if path.exists():
        return read(path)
    data = build()
    cases = {c["id"]: c for c in data["cases"]}
    pairs = [(p["original"], p["changed"]) for p in data["controlled_pairs"]]
    previews = [c for c in data["cases"] if c["group"] == "gen8_diagnostic"]
    for topic in ("思念", "希望", "半块橡皮", "公交站台"):
        same = [c for c in previews if c["topic"] == topic]
        pairs.append((same[0]["id"], same[-1]["id"]))
    rng = random.Random(20261203)
    rng.shuffle(pairs)
    used = list(dict.fromkeys(x for pair in pairs for x in pair))
    rng.shuffle(used)
    alias = {cid: f"S{i+1:02d}" for i, cid in enumerate(used)}
    public = {"samples": [{"id": alias[cid], **{k: cases[cid][k] for k in ("title", "text", "topic")}} for cid in used], "pairs": []}
    for a, b in pairs:
        if rng.random() < .5:
            a, b = b, a
        public["pairs"].append({"id": f"T{len(public['pairs'])+1:02d}", "left": alias[a], "right": alias[b]})
    key = {"dataset_hash": data["dataset_hash"], "aliases": {v: k for k, v in alias.items()}, "public": public}
    key["review_hash"] = digest(key)
    write(path, key)
    return key


def current_report():
    report = read(LAB / "report.json")
    config = load_config(CONFIG)
    if report["rubric_hash"] != rubric_hash() or report["judge_signature"] != judge_signature(config):
        raise ValueError("评委或配置已变化，需要重新实测")
    return report


def evaluate_human(payload):
    key = build_review()
    samples = {p["id"] for p in key["public"]["samples"]}
    pairs = {p["id"] for p in key["public"]["pairs"]}
    ratings, votes = payload.get("ratings", {}), payload.get("votes", {})
    if not isinstance(ratings, dict) or set(ratings) != samples or any(type(v) is not int or not 1 <= v <= 5 for v in ratings.values()):
        raise ValueError("请完成每首诗1—5分的评分")
    if not isinstance(votes, dict) or set(votes) != pairs or any(v not in ("left", "right", "tie") for v in votes.values()):
        raise ValueError("请完成全部成对比较")
    report = current_report()
    scores = {}
    for sid, cid in key["aliases"].items():
        s = read(LAB / "scores" / f"{cid}.json")
        if s["rubric_hash"] != rubric_hash() or s["judge_signature"] != report["judge_signature"]:
            raise ValueError("实测评分已过期")
        scores[sid] = s
    pw = read(LAB / "pairwise.json") if (LAB / "pairwise.json").exists() else {}
    if pw.get("rubric_hash") != rubric_hash() or pw.get("review_hash") != key["review_hash"]:
        raise ValueError("成对换序验证尚未完成")
    predicted = {p["id"]: p for p in pw["pairs"]}
    details = []
    for pair in key["public"]["pairs"]:
        pred = predicted[pair["id"]]
        details.append({"id": pair["id"], "human": votes[pair["id"]], "judge": pred["winner"],
                        "consistent": pred["consistent"], "agrees": pred["consistent"] and votes[pair["id"]] == pred["winner"],
                        "reason": pred["rationale"]})
    agreement = sum(p["agrees"] for p in details) / len(details)
    corr = spearman(list(ratings.values()), [scores[s]["quality"] for s in ratings])
    labels = dict(ratings=ratings, votes=votes, notes=payload.get("notes", ""),
                  rubric_hash=rubric_hash(), judge_signature=report["judge_signature"],
                  dataset_hash=key["dataset_hash"], review_hash=key["review_hash"],
                  submitted_at=datetime.now(timezone.utc).isoformat())
    write(LAB / "human_review.json", labels)
    # A new submission revokes any earlier approval.
    write(LAB / "acceptance.json", {"accepted": False, "reason": "等待用户查看结果并明确验收"})
    result = dict(pair_agreement=agreement, score_spearman=corr, pairs=details,
                  diagnostic_passed=report["diagnostic_passed"], order_consistency=pw["order_consistency"],
                  can_accept=report["diagnostic_passed"] and agreement >= .8 and (corr or -1) >= .5 and pw["order_consistency"] >= .8,
                  scores={s: {"quality": r["quality"], "dimensions": r["judge"]["dimensions"],
                              "score_kind": r.get("score_kind", "literary_quality"),
                              "literary_quality_raw": r.get("literary_quality_raw", r["quality"]),
                              "reading": r["judge"]["raw"]["reading"], "notes": r["judge"]["overall_notes"],
                              "critic": r["judge"]["raw"].get("critic"),
                              "uncapped_scores": r["judge"]["raw"].get("uncapped_scores")} for s, r in scores.items()})
    write(LAB / "human_result.json", result)
    return result


def accept(approved):
    report = current_report()
    result = read(LAB / "human_result.json")
    labels = read(LAB / "human_review.json")
    key = build_review()
    if labels["rubric_hash"] != rubric_hash() or labels["review_hash"] != key["review_hash"] or labels["judge_signature"] != report["judge_signature"]:
        raise ValueError("人工检验对象已变化，需要重新检验")
    if approved and (not result["can_accept"] or not report["diagnostic_passed"]):
        raise ValueError("仍有验收指标未通过，需要继续优化")
    record = dict(accepted=approved, rubric_hash=rubric_hash(), judge_signature=report["judge_signature"],
                  dataset_hash=key["dataset_hash"], review_hash=key["review_hash"],
                  human_review_hash=digest(labels), report_hash=digest(report), human_result_hash=digest(result),
                  pairwise_hash=digest(read(LAB / "pairwise.json")),
                  decided_at=datetime.now(timezone.utc).isoformat(), source="explicit_human_review_button")
    write(LAB / "acceptance.json", record)
    return {"accepted": approved, "next_generation_started": False}


def assert_judge_accepted(config, project_root=ROOT):
    """Fail closed before any live evolution using the experimental judge."""
    if config["evaluation"].get("judge_mode") not in ("discovery_v1", "calibrated_v2"):
        return
    path = Path(project_root) / config["evaluation"].get("acceptance_path", "experiments/vfse_v2_ga/judge_v3_lab/acceptance.json")
    if not path.exists():
        raise ValueError("新版评委尚未经过用户验收；请先完成评委盲检")
    a = read(path)
    if a.get("accepted") is not True or a.get("rubric_hash") != rubric_hash() or a.get("judge_signature") != judge_signature(config):
        raise ValueError("新版评委未通过验收或版本已变化；禁止开启下一代")
    for filename, field in (("report.json", "report_hash"), ("human_review.json", "human_review_hash"),
                            ("human_result.json", "human_result_hash"), ("pairwise.json", "pairwise_hash")):
        f = path.parent / filename
        if not f.exists() or digest(read(f)) != a.get(field):
            raise ValueError("评委验收证据已变化；请重新检验")


def serve(port=8776):
    class Handler(BaseHTTPRequestHandler):
        def send(self, status, data):
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/api/review":
                self.send(200, {"review_hash": build_review()["review_hash"], **build_review()["public"]})
            elif self.path == "/api/health":
                self.send(200, {"ok": True, "next_generation_started": False})
            elif self.path in ("/", "/index.html"):
                body = (LAB / "review.html").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send(404, {"error": "not found"})

        def do_POST(self):
            # Reject cross-origin submissions; this server only accepts its own UI.
            expected = f"http://127.0.0.1:{self.server.server_port}"
            if self.headers.get("Origin") not in (None, expected):
                self.send(403, {"error": "invalid origin"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length < 100000:
                    raise ValueError("invalid request length")
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload, dict):
                    raise ValueError("request must be an object")
                if self.path == "/api/submit":
                    if payload.get("review_hash") != build_review()["review_hash"]:
                        raise ValueError("检验页面已过期")
                    self.send(200, evaluate_human(payload))
                elif self.path == "/api/decision":
                    if type(payload.get("approved")) is not bool:
                        raise ValueError("invalid decision")
                    self.send(200, accept(payload["approved"]))
                else:
                    self.send(404, {"error": "not found"})
            except (ValueError, KeyError, FileNotFoundError) as exc:
                self.send(400, {"error": str(exc)})

    build_review()
    print(f"REVIEW http://127.0.0.1:{port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8776)
    serve(parser.parse_args().port)
