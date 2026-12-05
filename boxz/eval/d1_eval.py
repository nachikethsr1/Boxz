"""D1 evaluation: measure a planner on the same axes that matter at runtime.

The proposer eval (`tools/eval_proposer.py`) answers "can the model fill in the
grammar".  That is necessary and not sufficient: a plan can be perfectly
parseable and still be wrong, unsafe, or unbuildable.  This harness scores the
end-to-end claim that the product actually makes:

    request -> plan -> validate -> compose -> execute -> behaviour test

and reports each stage separately, because a single aggregate number hides
exactly the failure that matters (a model whose plans compose but never verify).

Metrics
-------
parse_valid      the constrained decoder produced a target the engine can read
outcome_accuracy plan-vs-expected decision class (build / refuse / clarify)
skill_precision  fraction of planned skills the reference plan also chose
skill_recall     fraction of reference skills the plan chose
unmet_slots      plans rejected for prerequisites nothing provides
composed         plans that produced a writable project
verified         plans whose projects passed their behaviour tests
browser_claims   assertions that needed a real browser and so are unverified

The reference plan is the *engine's own* deterministic plan for the request.
That is the correct baseline here: D1's goal is for the model to match the
planner's judgement, not to invent a different one.

Usage::

    PYTHONPATH=. python3 -m boxz.eval.d1_eval --checkpoint checkpoints/boxz-30m-step400 \\
        --dataset data/sources/d1_blueprints.jsonl --limit 40
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import tempfile
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Sequence

__all__ = ["Row", "evaluate", "summarise"]


@dataclass
class Row:
    request: str
    expected_outcome: str
    got_outcome: str = "unrun"
    parsed: bool = False
    planned_skills: List[str] = field(default_factory=list)
    expected_skills: List[str] = field(default_factory=list)
    error: str = ""
    #: Why the plan did not survive: "syntax" means the decoder produced
    #: something the engine cannot read at all (a grammar failure); "semantic"
    #: means it read fine but asked for something impossible.  These are
    #: different failures with different fixes, and averaging them into one
    #: "valid rate" is how a broken grammar hides behind a weak model.
    failure: str = ""
    unmet_slots: List[str] = field(default_factory=list)
    blueprint_source: str = ""
    composed: bool = False
    verified: bool = False
    passed: int = 0
    failed: int = 0
    browser_claims: int = 0
    seconds: float = 0.0

    @property
    def precision(self) -> Optional[float]:
        if not self.planned_skills:
            return None
        good = set(self.planned_skills) & set(self.expected_skills)
        return len(good) / len(self.planned_skills)

    @property
    def recall(self) -> Optional[float]:
        if not self.expected_skills:
            return None
        good = set(self.planned_skills) & set(self.expected_skills)
        return len(good) / len(self.expected_skills)


def _reference(registry, request: str) -> tuple:
    from boxz.plan import DecisionEngine
    d = DecisionEngine(registry).decide(request)
    skills = d.blueprint.skill_ids() if d.blueprint else []
    return d.outcome, skills


def _execute(registry, blueprint, workspace: pathlib.Path) -> tuple:
    from boxz.plan import Orchestrator
    run = Orchestrator(registry, workspace=workspace).run(blueprint)
    tests = run.verify
    return (run.stage,
            getattr(tests, "passed", 0),
            getattr(tests, "failed", 0),
            sum(1 for a in getattr(tests, "assertions", [])
                if a.status == "unverified"))


def evaluate(dataset: Sequence[str], registry, proposer=None,
             limit: Optional[int] = None, execute: bool = True) -> List[Row]:
    """Score each request.  ``proposer`` is any ``(text, schema) -> dict``.

    With ``proposer=None`` the deterministic planner is scored, which measures
    the harness rather than the model -- useful as a control, and the only way
    to tell a model failure from an evaluation failure.
    """
    from boxz.plan.blueprint import Blueprint, from_compact, SkillChoice

    rows: List[Row] = []
    items = dataset[:limit] if limit else dataset
    for request in items:
        started = time.monotonic()
        row = Row(request=request, expected_outcome="?")
        try:
            expected_outcome, expected_skills = _reference(registry, request)
            row.expected_outcome = expected_outcome
            row.expected_skills = expected_skills

            # Score the *product path*, not a private reimplementation of it.
            # Calling the proposer directly measured a pipeline no user ever
            # runs: it skipped completion, provenance and the model gate.
            from boxz.plan import DecisionEngine
            engine = DecisionEngine(registry, proposer=proposer,
                                    use_model=proposer is not None)
            if proposer is not None:
                engine._model_may_help = lambda u, r: True
            d = engine.decide(request)
            row.got_outcome = d.outcome
            row.blueprint_source = d.blueprint_source
            bp = d.blueprint
            row.parsed = bp is not None
            row.planned_skills = bp.skill_ids() if bp else []
            proposal = d.proposal or {}
            if proposal.get("error"):
                row.error = proposal["error"]
                message = str(proposal["error"])
                syntax_markers = ("unknown skill", "listed twice",
                                  "must be one of", "must be a list",
                                  "must be a JSON object")
                row.failure = ("syntax"
                               if any(m in message for m in syntax_markers)
                               else "semantic")

            if not row.parsed and not row.error:
                row.failure = "syntax"

            if bp is not None and execute:
                with tempfile.TemporaryDirectory() as td:
                    stage, passed, failed, browser = _execute(
                        registry, bp, pathlib.Path(td))
                row.composed = stage in ("composed", "verified")
                row.verified = stage == "verified"
                row.passed, row.failed = passed, failed
                row.browser_claims = browser
                if stage == "rejected":
                    row.error = "plan rejected before composition"
        except Exception as exc:
            row.error = f"{type(exc).__name__}: {str(exc)[:200]}"
            message = str(exc)
            syntax_markers = ("unknown skill", "listed twice", "must be one of",
                              "must be a list", "must be a JSON object")
            row.failure = ("syntax" if any(m in message for m in syntax_markers)
                           else "semantic")
            if "unmet requirements" in message:
                row.unmet_slots = [x.strip() for x in
                                   message.split("unmet requirements:")[1]
                                   .split(";")[0].split(",")]
        row.seconds = round(time.monotonic() - started, 2)
        rows.append(row)
    return rows


def summarise(rows: Sequence[Row]) -> Dict[str, Any]:
    def rate(pred) -> float:
        return round(sum(1 for r in rows if pred(r)) / len(rows), 3) if rows else 0.0

    precisions = [r.precision for r in rows if r.precision is not None]
    recalls = [r.recall for r in rows if r.recall is not None]
    return {
        "n": len(rows),
        "parse_valid_rate": rate(lambda r: r.parsed),
        "outcome_accuracy": rate(lambda r: r.got_outcome == r.expected_outcome),
        "composed_rate": rate(lambda r: r.composed),
        "verified_rate": rate(lambda r: r.verified),
        "perfect_plan_rate": rate(
            lambda r: set(r.planned_skills) == set(r.expected_skills)
            and r.planned_skills),
        "mean_skill_precision": round(sum(precisions) / len(precisions), 3)
        if precisions else 0.0,
        "mean_skill_recall": round(sum(recalls) / len(recalls), 3)
        if recalls else 0.0,
        "plans_with_unmet_slots": sum(1 for r in rows if r.unmet_slots),
        "behaviour_assertions_passed": sum(r.passed for r in rows),
        "behaviour_assertions_failed": sum(r.failed for r in rows),
        "browser_claims_unverified": sum(r.browser_claims for r in rows),
        "mean_seconds": round(sum(r.seconds for r in rows) / len(rows), 2)
        if rows else 0.0,
        "errors": sum(1 for r in rows if r.error),
        "syntax_failures": sum(1 for r in rows if r.failure == "syntax"),
        "semantic_failures": sum(1 for r in rows if r.failure == "semantic"),
        "neural_plan_rate": rate(lambda r: r.blueprint_source == "model"),
    }


def load_dataset(path: pathlib.Path, limit: Optional[int] = None) -> List[str]:
    requests = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            row = json.loads(line)
            requests.append(row["messages"][0]["content"])
    return requests[:limit] if limit else requests


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="data/sources/d1_blueprints.jsonl")
    ap.add_argument("--checkpoint", default="")
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--no-execute", action="store_true",
                    help="score planning only, skip composition")
    ap.add_argument("--out", default="reports/d1_eval.json")
    args = ap.parse_args(argv)

    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
    from boxz.skills import SkillRegistry
    registry = SkillRegistry.from_directory("data/skills")
    requests = load_dataset(pathlib.Path(args.dataset), args.limit)

    proposer = None
    if args.checkpoint:
        from boxz.plan.proposer import NeuralProposer
        proposer = NeuralProposer(args.checkpoint).bind(registry)

    rows = evaluate(requests, registry, proposer=proposer,
                    execute=not args.no_execute)
    report = {
        "checkpoint": args.checkpoint or "(deterministic planner)",
        "executed": not args.no_execute,
        "summary": summarise(rows),
        "rows": [asdict(r) for r in rows],
    }
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["summary"], indent=2))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
