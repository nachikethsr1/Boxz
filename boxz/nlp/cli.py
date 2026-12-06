"""Command-line report for the Language Understanding Engine.

    PYTHONPATH=. python3 -m boxz.nlp.cli --eval
    PYTHONPATH=. python3 -m boxz.nlp.cli --show "make platfomer were player jum over enemys"
    PYTHONPATH=. python3 -m boxz.nlp.cli --eval --json reports/lue_eval.json

The ``--show`` output is the developer view: corrections, candidates, entities,
relations, negation, confidence components, ambiguity reasons.  The user-facing
text never contains any of it -- that is ``StructuredUnderstanding.summary()``
and the pipeline's acknowledgement.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Optional, Sequence

from .engine import LanguageUnderstandingEngine
from .eval import CASES, evaluate, report
from .lexicon import Vocabulary
from .schema import StructuredUnderstanding

__all__ = ["main", "describe"]


def describe(understanding: StructuredUnderstanding) -> str:
    """A developer-readable dump of one result."""
    lines = [
        f"status        : {understanding.status}",
        f"raw           : {understanding.raw_input!r}",
        f"normalized    : {understanding.normalized_text!r}",
        f"corrected     : {understanding.corrected_text!r}",
        f"intent        : {understanding.intent} (task={understanding.task})",
    ]
    if understanding.corrections:
        lines.append("corrections   :")
        for c in understanding.corrections:
            mark = "applied" if c.applied else "kept   "
            lines.append(f"  {mark} {c.original!r} -> {c.corrected!r} "
                         f"({c.confidence:.2f}) {c.reason}")
    if understanding.entities:
        lines.append("entities      : " + ", ".join(
            f"{e.name}({e.type})" for e in understanding.entities))
    if understanding.actions:
        lines.append("relations     :")
        for a in understanding.actions:
            negated = " NOT" if a.negated else ""
            lines.append(f"  {a.subject or '?'} --{a.action}--> "
                         f"{a.target or '?'} "
                         f"[{a.relationship or 'none'}]{negated}")
    if understanding.implied_skills:
        lines.append("implies       : " + ", ".join(understanding.implied_skills))
    if understanding.negated_requirements:
        lines.append("forbidden     : " + ", ".join(
            understanding.negated_requirements))
    if understanding.preserved_terms:
        lines.append("preserved     : " + ", ".join(understanding.preserved_terms))
    if understanding.context_refs:
        lines.append("context       : " + json.dumps(understanding.context_refs))
    confidence = understanding.confidence.to_dict()
    lines.append("confidence    : " + " ".join(
        f"{k}={confidence[k]}" for k in
        ("spelling", "entity", "action", "relationship", "intent", "context",
         "overall")))
    if understanding.ambiguities:
        lines.append("ambiguities   :")
        for a in understanding.ambiguities:
            lines.append(f"  [{a.severity}] {a.type}: {a.reason}")
            for option in a.possible_interpretations:
                lines.append(f"      - {option}")
    if understanding.clarification:
        lines.append("question      : " + understanding.clarification.question)
    if understanding.warnings:
        lines.append("warnings      : " + "; ".join(understanding.warnings))
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m boxz.nlp.cli")
    parser.add_argument("--eval", action="store_true",
                        help="run the evaluation suite and print metrics")
    parser.add_argument("--show", metavar="TEXT",
                        help="explain one request")
    parser.add_argument("--json", metavar="PATH",
                        help="write the evaluation result as JSON")
    parser.add_argument("--no-corpus", action="store_true",
                        help="build the vocabulary without the corpus (offline)")
    args = parser.parse_args(argv)

    started = time.monotonic()
    registry = None
    try:
        from ..skills import SkillRegistry
        registry = SkillRegistry.from_directory(Path("data/skills"))
    except Exception:
        registry = None

    engine = LanguageUnderstandingEngine(
        registry, vocabulary=Vocabulary(registry=registry,
                                        load_corpus=not args.no_corpus))
    load_seconds = round(time.monotonic() - started, 3)

    if args.show:
        result = engine.understand(args.show)
        print(describe(result))
        print(f"\nuser-facing   : {result.summary()}")
        print(f"load          : {load_seconds}s  "
              f"vocabulary={len(engine.vocab)} words")
        return 0

    if args.eval:
        result = evaluate(engine)
        print(report(result))
        print(f"\nvocabulary    : {len(engine.vocab)} words "
              f"({load_seconds}s to load)")
        if args.json:
            path = Path(args.json)
            path.parent.mkdir(parents=True, exist_ok=True)
            serialisable = {
                "metrics": result["metrics"],
                "cases": [
                    {"text": row["case"].text,
                     "category": row["case"].category,
                     "ok": row.get("ok", False),
                     "failures": row.get("failures", []),
                     "status": (row["result"].status
                                if row.get("result") else "error"),
                     "corrected": (row["result"].corrected_text
                                   if row.get("result") else ""),
                     }
                    for row in result["rows"]],
                "vocabulary": len(engine.vocab),
                "load_seconds": load_seconds,
            }
            path.write_text(json.dumps(serialisable, indent=2) + "\n")
            print(f"wrote {path}")
        return 0

    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
