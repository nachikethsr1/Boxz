"""Measure what the neural proposer actually produces.

This is the evaluation the D1 decision needs, and it is deliberately *not* a
pass/fail test: an untrained model failing cannot make CI red, and a passing
unit test cannot make a model competent.  It reports counts.

Two suites:

``format``   14 requests spanning the taxonomy.  Measures syntax only: does the
             model emit something the compact parser can read at all?
``semantic`` the same requests, scored against the deterministic plan for
             skill recall/precision, so "it parses" is never confused with
             "it planned".

Usage::

    PYTHONPATH=. python3 tools/eval_proposer.py \
        --checkpoint checkpoints/boxz-30m-step400 --out reports/proposer_eval.json

Exit code is 0 whenever the evaluation *ran*; the numbers are the result.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time
from typing import Any, Dict, List

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from boxz.plan import DecisionEngine                      # noqa: E402
from boxz.plan.blueprint import from_compact              # noqa: E402
from boxz.plan.proposer import NeuralProposer             # noqa: E402
from boxz.skills import SkillRegistry                      # noqa: E402

#: Requests chosen to cover every decision branch, not just the easy ones.
SUITE: List[str] = [
    "Make a blue box move using arrow keys.",
    "Make a platformer with jumping, red enemies, three hearts, and a queen "
    "at the end.",
    "Make a snake game that wraps around the edges.",
    "Make a game inspired by Celeste",
    "Make something using 3D WebGL with a boss",
    "Make a touch game for mobile",
    "Make a candy coloured platformer",
    "Make a shooter with enemies and health",
    "Make an endless runner",
    "Make a collect-the-coins game with a score",
    "Add gravity and jumping to my existing player.",
    "Change the controls from WASD to arrow keys.",
    "Make the game look more polished.",
    "What is a CSS grid?",
]


def _skill_f1(predicted: List[str], reference: List[str]) -> Dict[str, float]:
    """Set overlap between the model's plan and the deterministic plan."""
    pred, ref = set(predicted), set(reference)
    if not pred and not ref:
        return {"precision": 1.0, "recall": 1.0, "f1": 1.0}
    tp = len(pred & ref)
    precision = tp / len(pred) if pred else 0.0
    recall = tp / len(ref) if ref else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    return {"precision": round(precision, 3), "recall": round(recall, 3),
            "f1": round(f1, 3)}


#: Errors that mean the *grammar* let something through.  These are decoder
#: bugs and must be zero.
SYNTAX_MARKERS = ("unknown skill", "must be one of", "listed twice",
                  "must be a non-empty", "JSON", "not a json", "task must be")


def _is_syntax_error(error: str) -> bool:
    low = error.lower()
    return any(m.lower() in low for m in SYNTAX_MARKERS)


def _failure_mode(text: str, error: str, parsed_ok: bool) -> str:
    """Classify *why* a proposal failed.  The taxonomy is the deliverable.

    These labels come from inspecting real output, not from imagination; see
    reports/proposer_eval.md for the samples behind them.
    """
    if not text.strip():
        return "empty_output"
    if parsed_ok:
        return "ok"
    low = text.lower()
    if not any(sym in text for sym in ("=", ":", "\n")):
        return "no_structure: free prose, no key=value or key:value at all"
    if "|" in text and text.count("|") > 20:
        return "degenerate_repetition: collapses to a repeated delimiter"
    if low.count("\n") and len(set(text.split())) <= 3:
        return "degenerate_repetition: a handful of tokens repeated"
    if "task=" not in text and "skills=" not in text:
        return "wrong_format: emitted markdown/code instead of the plan grammar"
    if "skills=" in text and not any(ch.isalpha() for ch in text.split("skills=", 1)[1][:20]):
        return "empty_skill_list"
    return f"parse_error: {error.split(':', 1)[-1].strip()[:120]}"


def evaluate(checkpoint: str, limit: int | None = None,
             registry_root: str = "data/skills",
             constrained: bool = True) -> Dict[str, Any]:
    registry = SkillRegistry.from_directory(registry_root)
    engine = DecisionEngine(registry)             # deterministic reference
    proposer = NeuralProposer(checkpoint, constrained=constrained).bind(registry)

    rows: List[Dict[str, Any]] = []
    started = time.time()
    for i, request in enumerate(SUITE if limit is None else SUITE[:limit], 1):
        decision = engine.decide(request)
        reference = decision.blueprint.skill_ids() if decision.blueprint else []

        row: Dict[str, Any] = {
            "request": request,
            "reference_outcome": decision.outcome,
            "reference_skills": reference,
        }
        try:
            result = proposer.propose(request, registry)
        except Exception as exc:                      # budget violation etc.
            row.update({"parsed": False, "error": f"{type(exc).__name__}: {exc}",
                        "failure_mode": _failure_mode("", str(exc), False)})
            rows.append(row)
            print(f"[{i}/{len(SUITE)}] {request[:40]!r}: {row['failure_mode']}")
            continue

        gen = getattr(proposer, "last_generation", None)
        if gen is not None:
            row["entropy"] = round(getattr(gen, "mean_entropy", 0.0), 3)
            row["decoder_stopped"] = getattr(gen, "stopped", "")
        row.update({
            "prompt_tokens": result.prompt_tokens,
            "generated_tokens": result.generated_tokens,
            "seconds": round(result.seconds, 2),
            "text": result.text[:600],
        })
        parsed_ok, error, predicted = False, "", []
        try:
            bp = from_compact(result.text, registry)
            predicted = bp.skill_ids()
            parsed_ok = True
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"

        row.update({"parsed": parsed_ok, "error": error,
                    "syntax_error": (not parsed_ok) and _is_syntax_error(error),
                    "predicted_skills": predicted,
                    "failure_mode": _failure_mode(result.text, error, parsed_ok)})
        if parsed_ok:
            row["skill_scores"] = _skill_f1(predicted, reference)
            row["task_correct"] = (bp.task == decision.blueprint.task
                                   if decision.blueprint else None)
        else:
            row["skill_scores"] = {"precision": 0.0, "recall": 0.0, "f1": 0.0}
            row["task_correct"] = False
        rows.append(row)
        print(f"[{i}/{len(SUITE)}] {request[:40]!r}: "
              f"parsed={parsed_ok} f1={row['skill_scores']['f1']} "
              f"mode={row['failure_mode'][:40]}")

    modes: Dict[str, int] = {}
    for row in rows:
        key = row["failure_mode"].split(":", 1)[0]
        modes[key] = modes.get(key, 0) + 1

    parsed = sum(1 for r in rows if r.get("parsed"))
    syntax = sum(1 for r in rows if r.get("syntax_error"))
    f1s = [r["skill_scores"]["f1"] for r in rows if r.get("skill_scores")]
    return {
        #: The decoder's guarantee: this must be 0 for constrained decoding.
        "syntax_error_count": syntax,
        "syntactically_valid_rate": round(1 - syntax / len(rows), 3),
        #: Whether the plan was *executable*, which needs the model to be good.
        "executable_rate": round(parsed / len(rows), 3),
        "checkpoint": checkpoint,
        "constrained": constrained,
        "requests": len(rows),
        "elapsed_seconds": round(time.time() - started, 1),
        "format_validity_rate": round(parsed / len(rows), 3),
        "mean_skill_f1": round(sum(f1s) / len(f1s), 3) if f1s else 0.0,
        "exact_skill_match_rate": round(
            sum(1 for r in rows if r.get("skill_scores", {}).get("f1") == 1.0)
            / len(rows), 3),
        "failure_modes": modes,
        "rows": rows,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--checkpoint", required=True)
    ap.add_argument("--out", default="reports/proposer_eval.json")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--unconstrained", action="store_true",
                    help="measure raw model output instead of grammar-constrained")
    args = ap.parse_args()

    report = evaluate(args.checkpoint, args.limit,
                      constrained=not args.unconstrained)
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")

    print()
    print(f"syntactically valid: {report['syntactically_valid_rate']:.1%} "
          f"({report['syntax_error_count']} grammar leaks)")
    print(f"executable plans  : {report['executable_rate']:.1%} "
          f"(needs a trained model)")
    print(f"mean skill F1   : {report['mean_skill_f1']:.3f}")
    print(f"exact plan match: {report['exact_skill_match_rate']:.1%}")
    print("failure modes:")
    for mode, count in sorted(report["failure_modes"].items(), key=lambda kv: -kv[1]):
        print(f"  {count:3d}  {mode}")
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
