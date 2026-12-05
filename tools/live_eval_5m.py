"""Score one live checkpoint on fixed prompts and record what it actually says.

The project rule is measure-before-claiming, so a new checkpoint gets a report
rather than a paragraph of adjectives. This script:

1. runs the fixed prompt set from :mod:`boxz.eval.fixed_eval` through the real
   chat engine (tools on **and** off, because the template router changes the
   answer on coding questions),
2. writes every reply verbatim, and
3. prints the mechanical scores.

    python tools/live_eval_5m.py --checkpoint checkpoints/live-sft5m/best \
        --out reports/live_5m.json

Nothing here is tuned per checkpoint: the prompts and the graders come from
``fixed_eval``, which predates this run.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from boxz.config import GenerationConfig                     # noqa: E402
from boxz.eval.fixed_eval import PROMPTS, score_one           # noqa: E402
from boxz.chat.engine import ChatEngine                       # noqa: E402
from boxz.training.checkpoint import load_checkpoint          # noqa: E402


def run(checkpoint: str, model_only: bool) -> dict:
    ck = load_checkpoint(checkpoint)
    engine = ChatEngine(ck.model, ck.tokenizer, model_only=model_only)
    rows = []
    t0 = time.time()
    for spec in PROMPTS:
        engine.conversation.reset()
        r = engine.reply(spec.prompt, GenerationConfig(
            max_new_tokens=spec.max_new_tokens, temperature=0.5, top_k=20, top_p=0.95))
        score = score_one(r.text, spec, r.finish_reason)
        rows.append({
            "id": spec.id, "kind": spec.kind, "prompt": spec.prompt,
            "reply": r.text, "tokens_generated": r.tokens_generated,
            "finish_reason": r.finish_reason,
            "seconds": round(r.seconds, 3),
            "tokens_per_second": round(r.tokens_generated / max(r.seconds, 1e-9), 1),
            "score": score,
        })
    seconds = time.time() - t0
    n = max(1, len(rows))
    return {
        "checkpoint": checkpoint,
        "parameters": ck.model.num_parameters(),
        "model_only": model_only,
        "max_new_tokens": 80,
        "seconds": round(seconds, 2),
        "prompts": len(rows),
        "requirement_met_rate": round(
            sum(1 for r in rows if r["score"].get("requirement_met")) / n, 4),
        "stopped_rate": round(
            sum(1 for r in rows if r["score"].get("stopped")) / n, 4),
        "contaminated_rate": round(
            sum(1 for r in rows if r["score"].get("contaminated")) / n, 4),
        "mean_tokens_per_second": round(
            sum(r["tokens_per_second"] for r in rows) / n, 1),
        "results": rows,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--checkpoint", required=True)
    ap.add_argument("--out", default="reports/live_5m.json")
    args = ap.parse_args()

    report = {
        "with_tools": run(args.checkpoint, model_only=False),
        "weights_only": run(args.checkpoint, model_only=True),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    for mode, r in report.items():
        print(f"{mode:12s} requirement_met {r['requirement_met_rate']:.1%}  "
              f"stopped {r['stopped_rate']:.1%}  "
              f"contaminated {r['contaminated_rate']:.1%}  "
              f"{r['mean_tokens_per_second']:.0f} tok/s")
    print(f"-> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
