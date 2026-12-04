"""Run a bounded calibration phase, reusing caches and retaining a balance reserve."""
import argparse
import contextlib
from datetime import datetime, timezone
import json
import os
import threading
import urllib.request

from poetry_agent.client import NoRedirect
from experiments.reverse_prompt_engineering.llm import LLM
from . import judge_v3_calibration as calibration


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("human24", "score", "pairwise"))
    parser.add_argument("--not-before", type=datetime.fromisoformat)
    parser.add_argument("--max-new-calls", type=int, default=56)
    parser.add_argument("--max-new-tokens", type=int, default=500000)
    parser.add_argument("--reserve-cny", type=float, default=3)
    args = parser.parse_args()
    if args.max_new_calls < 1 or args.max_new_tokens < 1 or args.reserve_cny < 0:
        parser.error("phase limits must be positive; balance reserve cannot be negative")
    if args.not_before is not None and args.not_before.tzinfo is None:
        parser.error("--not-before must include a timezone")
    now = datetime.now(timezone.utc)
    cfg = calibration.load_config(calibration.CONFIG)
    if cfg["evaluation"].get("judge_backend") != "deepseek":
        parser.error("balance guard requires the configured DeepSeek backend")
    state = dict(action=args.action, training_started=False, judge_accepted=False,
                 rubric_hash=calibration.rubric_hash(), judge_signature=calibration.judge_signature(cfg),
                 reserve_cny=args.reserve_cny, max_new_calls=args.max_new_calls,
                 max_new_tokens=args.max_new_tokens, started_at=now.isoformat(), pid=os.getpid())
    if args.not_before is not None and now < args.not_before:
        state.update(stage="waiting_for_lower_price_window", not_before=args.not_before.isoformat())
        calibration.write(calibration.LAB / "workflow_state.json", state)
        print(json.dumps(state, ensure_ascii=False))
        return

    # The budget ledger is cumulative; this additional cap is per phase.
    entries = [json.loads(s) for s in (calibration.LAB / "live/ledger.jsonl").read_text(encoding="utf-8").splitlines() if s]
    initial_tokens = sum(e.get("total_tokens", 0) for e in entries if not e.get("cache_hit"))
    lock = threading.Lock()
    sequences = 0
    original = LLM._complete_live

    def guarded(llm, *positional, **keywords):
        nonlocal sequences
        with lock:
            reserved = getattr(llm.budget, "_inflight_tokens", 0)
            if sequences >= args.max_new_calls or llm.budget.total_tokens + reserved - initial_tokens > args.max_new_tokens:
                raise RuntimeError("Calibration phase limit reached; cached results retained")
            request = urllib.request.Request(llm.client.base + "/user/balance",
                headers={"Authorization": "Bearer " + llm.client.key})
            with urllib.request.build_opener(NoRedirect()).open(request, timeout=15) as response:
                balance = json.load(response)
            cny = sum(float(b["total_balance"]) for b in balance.get("balance_infos", []) if b.get("currency") == "CNY")
            if not balance.get("is_available") or cny < args.reserve_cny:
                raise RuntimeError("Balance reserve reached; no inference request sent")
            sequences += 1
        return original(llm, *positional, **keywords)

    LLM._complete_live = guarded
    state["stage"] = "bounded_" + args.action + "_running"
    calibration.write(calibration.LAB / "workflow_state.json", state)
    try:
        with (calibration.LAB / ("phase_" + args.action + ".log")).open("a", encoding="utf-8") as log, contextlib.redirect_stdout(log):
            if args.action == "pairwise":
                calibration.pairwise(workers=2)
            else:
                calibration.score(workers=2, labelled_only=args.action == "human24")
            report = calibration.report()
        state.update(stage="phase_finished_not_accepted", metrics=report["metrics"],
                     diagnostic_passed=report["diagnostic_passed"])
    except Exception as exc:
        state.update(stage="phase_stopped", error=str(exc)[:500])
        raise
    finally:
        LLM._complete_live = original
        state.update(completed_at=datetime.now(timezone.utc).isoformat(), request_sequences=sequences)
        calibration.write(calibration.LAB / "workflow_state.json", state)
    print(json.dumps(state, ensure_ascii=False))


if __name__ == "__main__":
    main()
