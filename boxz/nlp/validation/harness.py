"""Scoring harness for the held-out validation set.

Every metric reports `numerator / denominator`, never only a percentage. A
percentage with a denominator of 4 is noise, and hiding that is how a small
suite ends up quoted as an accuracy.

Leakage is made visible rather than promised: the harness refuses to score an
example listed in ``DEVELOPMENT_EXPOSED``, and reports how many examples in the
scored set are marked ``exposed``. If an example was used to fix a defect it is
excluded from the score and counted separately, so "we fixed it and it passes"
never inflates the number.
"""
from __future__ import annotations

import re
import statistics
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .heldout import DEVELOPMENT_EXPOSED, HELD_OUT, HeldOutCase

__all__ = ["Result", "score", "measure_latency", "format_report"]


@dataclass
class Result:
    case: HeldOutCase
    status: str = ""
    task: str = ""
    corrected: str = ""
    concepts: List[str] = field(default_factory=list)
    negated: List[str] = field(default_factory=list)
    entities: List[str] = field(default_factory=list)
    preserved: List[str] = field(default_factory=list)
    relations: List[Tuple[str, str, str]] = field(default_factory=list)
    relationships: List[str] = field(default_factory=list)
    counts: Dict[str, int] = field(default_factory=dict)
    question: str = ""
    ambiguity_types: List[str] = field(default_factory=list)
    corrections: List[Tuple[str, str]] = field(default_factory=list)
    trace: List[str] = field(default_factory=list)
    error: str = ""
    seconds: float = 0.0
    #: Per-dimension outcome, filled by the scorer.
    checks: Dict[str, bool] = field(default_factory=dict)


def _run_one(engine, case: HeldOutCase) -> Result:
    result = Result(case=case)
    started = time.perf_counter()
    try:
        u = engine.understand(case.text, context=case.context or None)
    except Exception as exc:                       # pragma: no cover - defensive
        result.error = f"{type(exc).__name__}: {exc}"
        result.seconds = time.perf_counter() - started
        return result
    result.seconds = time.perf_counter() - started
    result.status = u.status
    result.task = u.task
    result.corrected = u.corrected_text
    result.concepts = list(u.implied_skills)
    result.negated = list(u.negated_requirements)
    result.entities = [e.name for e in u.entities]
    result.preserved = list(u.preserved_terms)
    result.relations = [(a.subject, a.action, a.target) for a in u.actions]
    result.relationships = [a.relationship for a in u.actions]
    # The schema field is ``counts``.  Reading a private ``_counts`` that never
    # existed scored every quantity 0/12 even after the engine reported them.
    result.counts = dict(u.counts or {})
    result.question = (u.clarification.question if u.clarification else "")
    result.ambiguity_types = [a.type for a in u.ambiguities]
    result.corrections = [(c.original, c.corrected)
                          for c in u.corrections if c.applied]
    result.trace = list(u.trace)
    return result


# --------------------------------------------------------------------- checks
def _has_word(text: str, word: str) -> bool:
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(word.lower())}"
                          rf"(?![a-z0-9])", (text or "").lower()))


def _check_status(result: Result) -> bool:
    return result.status == result.case.expect_status


def _check_task(result: Result) -> Optional[bool]:
    if not result.case.expect_task:
        return None
    return result.task == result.case.expect_task


def _check_concepts(result: Result) -> Optional[bool]:
    if not result.case.expect_concepts:
        return None
    implied = " ".join(result.concepts).lower()
    return all(c.lower() in implied for c in result.case.expect_concepts)


def _check_negation(result: Result) -> Optional[bool]:
    if not result.case.expect_negated:
        return None
    got = {n.lower() for n in result.negated}
    return all(n.lower() in got for n in result.case.expect_negated)


def _check_preserved(result: Result) -> Optional[bool]:
    if not result.case.expect_preserved:
        return None
    kept = {p.lower() for p in result.preserved} | {e.lower()
                                                   for e in result.entities}
    in_text = {w.lower() for w in re.findall(r"[A-Za-z0-9_]+", result.corrected)}
    return all(p.lower() in kept or p.lower() in in_text
               for p in result.case.expect_preserved)


def _check_corrections(result: Result) -> Optional[bool]:
    if not result.case.expect_corrected_contains and \
            not result.case.expect_corrected_excludes:
        return None
    ok = True
    for want in result.case.expect_corrected_contains:
        if not _has_word(result.corrected, want):
            ok = False
    for bad in result.case.expect_corrected_excludes:
        if _has_word(result.corrected, bad):
            ok = False
    return ok


def _check_relations(result: Result) -> Optional[bool]:
    if not result.case.expect_relations:
        return None
    for want in result.case.expect_relations:
        matched = False
        for got in result.relations:
            if all(w == "" or (g or "").lower() == w.lower()
                   for w, g in zip(want, got)):
                matched = True
                break
        if not matched:
            return False
    return True


def _check_counts(result: Result) -> Optional[bool]:
    if not result.case.expect_counts:
        return None
    return all(result.counts.get(k) == v
               for k, v in result.case.expect_counts.items())


def _check_question(result: Result) -> Optional[bool]:
    if not result.case.expect_question_mentions:
        return None
    question = result.question.lower()
    return all(w.lower() in question
               for w in result.case.expect_question_mentions)


def _check_ambiguity_type(result: Result) -> Optional[bool]:
    if not result.case.expect_ambiguity_type:
        return None
    return result.case.expect_ambiguity_type in result.ambiguity_types


#: dimension -> checker. Order is the order they appear in the report.
CHECKS: Dict[str, Callable[[Result], Optional[bool]]] = {
    "status": _check_status,
    "task": _check_task,
    "concepts": _check_concepts,
    "negation": _check_negation,
    "preserved": _check_preserved,
    "corrections": _check_corrections,
    "relations": _check_relations,
    "counts": _check_counts,
    "question": _check_question,
    "ambiguity_type": _check_ambiguity_type,
}


def score(engine, cases: Sequence[HeldOutCase] = HELD_OUT
          ) -> Tuple[List[Result], Dict[str, Tuple[int, int]]]:
    """Run every case and return per-case results plus (numerator, denominator)."""
    results: List[Result] = []
    exposed_text = {t.strip().lower() for t in DEVELOPMENT_EXPOSED}
    for case in cases:
        if case.text.strip().lower() in exposed_text:
            # A development probe must never appear in a held-out score.
            continue
        result = _run_one(engine, case)
        for name, checker in CHECKS.items():
            try:
                outcome = checker(result)
            except Exception:
                outcome = False
            if outcome is not None:
                result.checks[name] = outcome
        results.append(result)

    tallies: Dict[str, Tuple[int, int]] = {}
    for name in CHECKS:
        applicable = [r for r in results if name in r.checks]
        passed = [r for r in applicable if r.checks[name]]
        tallies[name] = (len(passed), len(applicable))
    return results, tallies


def measure_latency(engine, cases: Sequence[HeldOutCase] = HELD_OUT,
                    repeats: int = 3) -> Dict[str, float]:
    """Measure the production request path, cold and warm.

    Cold start includes vocabulary construction, which a long-running process
    pays once. Warm latency is what a user waits for on the second request
    onwards -- and is the number that matters in production.
    """
    from ..engine import LanguageUnderstandingEngine
    from ..lexicon import Vocabulary

    registry = getattr(engine, "registry", None)
    started = time.perf_counter()
    cold_engine = LanguageUnderstandingEngine(
        registry, vocabulary=Vocabulary(registry=registry))
    cold = time.perf_counter() - started

    samples: List[float] = []
    cold_engine.understand("warm up")
    for _ in range(repeats):
        for case in cases:
            t0 = time.perf_counter()
            cold_engine.understand(case.text, context=case.context or None)
            samples.append(time.perf_counter() - t0)
    samples.sort()
    return {
        "cold_start_ms": round(cold * 1000, 2),
        "n": len(samples),
        "mean_ms": round(statistics.mean(samples) * 1000, 3),
        "median_ms": round(statistics.median(samples) * 1000, 3),
        "p95_ms": round(samples[int(len(samples) * 0.95)] * 1000, 3),
        "max_ms": round(samples[-1] * 1000, 3),
    }


def format_report(results: Sequence[Result],
                  tallies: Dict[str, Tuple[int, int]],
                  latency: Optional[Dict[str, float]] = None,
                  show_failures: int = 0) -> str:
    lines: List[str] = []
    lines.append(f"held-out cases scored: {len(results)}")
    exposed = sum(1 for r in results if r.case.exposed)
    lines.append(f"marked exposed (used to fix a defect): {exposed}")
    lines.append("")
    lines.append("DIMENSION                  NUM/DEN     RATE")
    for name, (num, den) in tallies.items():
        rate = f"{num / den:.1%}" if den else "n/a"
        lines.append(f"  {name:24} {num:4}/{den:<4}  {rate}")

    if latency:
        lines.append("")
        lines.append("LATENCY (production path)")
        for key, value in latency.items():
            lines.append(f"  {key:16} {value}")

    if show_failures:
        failed = [r for r in results if not all(r.checks.values())]
        lines.append("")
        lines.append(f"FAILURES (showing {min(show_failures, len(failed))}"
                     f" of {len(failed)})")
        for result in failed[:show_failures]:
            broke = [k for k, v in result.checks.items() if not v]
            lines.append(f"  [{result.case.category}] {result.case.text!r}")
            lines.append(f"      expected: {result.case.expected_meaning}")
            lines.append(f"      failed  : {broke}")
            if result.error:
                lines.append(f"      error   : {result.error}")
    return "\n".join(lines)
