"""Evaluation for the Language Understanding Engine.

The brief names two metrics as critical and both are about *not* guessing:

*Intent Preservation Rate*   How often the engine's reading matches the user's
actual intent.  A fluent rewrite that changes what was asked for is a failure.

*Unjustified Guess Rate*     How often the engine confidently proceeds despite
an ambiguity that should have triggered a question.  This is the failure the
brief treats as critical, and it is measured separately so it cannot be averaged
away by good scores elsewhere.

The examples are hand-written.  They are not generated from the engine's own
rules, because a suite derived from the implementation would only ever confirm
the implementation.  Each one states what the correct *behaviour* is, not just
what output to expect, so a change in wording does not break the measurement.

The suite is deliberately small and adversarial rather than large and easy: every
example here either contains a spelling error, a grammar error, a negation, an
ambiguity, or a user-defined name that must survive.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Callable, Dict, List, Optional, Sequence

__all__ = ["Case", "CASES", "evaluate", "report"]


@dataclass
class Case:
    """One evaluation example.

    Attributes describe the *expected behaviour*, and every expectation is
    checked independently so a failure names the dimension that broke.
    """

    text: str
    category: str
    #: "ready" / "needs_clarification" / "invalid"
    expect_status: str = "ready"
    #: Substrings the corrected text must contain (case-insensitive).
    expect_corrections: Sequence[str] = ()
    #: Substrings the corrected text must NOT contain -- the correctness half
    #: of a spelling test.
    forbid: Sequence[str] = ()
    #: Concepts the reading must imply.
    expect_concepts: Sequence[str] = ()
    #: Requirements that must appear negated.
    expect_negated: Sequence[str] = ()
    #: Entities that must survive verbatim (user names).
    expect_preserved: Sequence[str] = ()
    #: For a relation: (subject, action, target, relationship).
    expect_relation: Optional[Sequence[str]] = None
    #: Words the clarification question must mention.
    expect_question: Sequence[str] = ()
    #: Extra context for the request (conversation/project state).
    context: Dict = field(default_factory=dict)
    #: Free-text note for the report.
    note: str = ""


#: The evaluation set.  Hand-written, in the order the brief lists the
#: categories, so a reader can check coverage against the requirements.
CASES: List[Case] = [
    # ---- spelling -------------------------------------------------------
    Case("Make a platfomer.", "spelling",
         expect_corrections=["platformer"], forbid=["platfomer"],
         note="one dropped vowel, common typo"),
    Case("make a game with enemys", "spelling",
         expect_corrections=["enemies"], forbid=["enemys"],
         note="misspelled plural must become the plural, not the singular"),
    Case("make a game with coines", "spelling",
         expect_corrections=["coins"], forbid=["coines"],
         note="substituted vowel in a short word"),
    Case("make player jum", "spelling",
         expect_corrections=["jump"], forbid=["jum"],
         note="truncated verb; must not become 'hud' or 'gem'"),
    Case("make a game with a qween", "spelling",
         expect_corrections=["queen"], forbid=["qween"],
         note="qween -> queen, not tween"),
    Case("make a game with a quenn", "spelling",
         expect_corrections=["queen"], forbid=["quenn"],
         note="transposed letters"),
    # ---- poor grammar ---------------------------------------------------
    Case("player jump over enemy", "grammar",
         expect_relation=["player", "jump", "enemy", "jump_over"],
         note="missing third-person -s and article"),
    Case("make player can jump", "grammar",
         expect_concepts=["jump"], note="double modal, should still read as jump"),
    Case("enemy no attack player", "grammar",
         expect_negated=["enemies"], note="negation without a verb form"),
    Case("coins collect by player", "grammar",
         expect_relation=["player", "collect", "collectible", ""],
         note="passive; the actor is the player, not the coins"),
    # ---- ambiguity: the brief's central case ----------------------------
    Case("Make a game with quenn and qween.", "ambiguous_entity",
         expect_status="needs_clarification",
         expect_question=["quenn", "qween"],
         note="two spellings of one word may be two characters"),
    Case("Add a character named Qween and another named Queen.",
         "ambiguous_entity_named",
         expect_status="needs_clarification",
         note="two names one edit apart; must not be merged silently"),
    # ---- negation -------------------------------------------------------
    Case("Don't add enemies.", "negation", expect_negated=["enemies"],
         note="negated build verb; enemies must be forbidden, not created"),
    Case("Player cannot jump.", "negation", expect_negated=["jump"],
         note="modal negation scoped to the ability, not the player"),
    Case("Enemy should not attack.", "negation", expect_negated=["enemies"],
         note="negated action with the enemy still present"),
    Case("Make a platformer with no enemies", "negation",
         expect_negated=["enemies"], expect_concepts=["platformer"],
         note="a constraint on a build, not a contradiction with it"),
    Case("Make a runner without coins", "negation",
         expect_negated=["collectibles"],
         note="'without X' negates the feature, not the build"),
    # ---- contradictions -------------------------------------------------
    Case("Add enemies but don't add enemies.", "contradiction",
         expect_status="needs_clarification",
         note="the same thing asserted and denied in one sentence"),
    Case("Make a game with no enemies, but add three enemies.",
         "contradiction", expect_status="needs_clarification",
         expect_question=["enem"],
         note="two clauses that cannot both be satisfied"),
    # ---- clear requests that must NOT stop ------------------------------
    Case("Make a platformer with jumping and coins.", "clear_control",
         expect_concepts=["platformer", "jump", "collectibles"],
         note="control: a plain request must not trigger a question"),
    Case("make a snake game", "clear_control",
         expect_concepts=["snake"],
         note="control: the shortest realistic request must not ask"),
    Case("Make a shooter where you dodge bullets", "clear_control",
         expect_concepts=["shooter"],
         note="control: two relations, one clear reading"),
    # ---- over-correction control ---------------------------------------
    Case("Make it soooo cool", "informal",
         expect_status="needs_clarification",
         forbid=["so cool"],
         note="'soooo' is emphasis, not a typo; and 'make it X' without a "
              "project has nothing to act on"),
    # ---- word order that does not determine roles -----------------------
    Case("player enemy jump", "word_order",
         expect_status="needs_clarification",
         note="two nouns before one verb: who jumps?"),
    # ---- technical vocabulary ------------------------------------------
    Case("Make a platformer using wasd keys", "technical",
         expect_concepts=["platformer", "controls"],
         note="technical vocabulary must be recognised, not 'corrected'"),
    # ---- unknown but recognised terms ----------------------------------
    # A capability gap is a known limitation, not an ambiguity.  The engine must
    # NOT ask (there is nothing the user could clarify), and the planner refuses
    # or ships-with-caveat.  The engine's job here is to report the gap so the
    # response can be honest.
    Case("Make a game with a boss", "capability_gap",
         expect_status="ready",
         expect_concepts=[],
         note="boss has no skill behind it: report the gap, do not ask"),
]


def evaluate(engine, cases: Sequence[Case] = CASES) -> Dict[str, object]:
    """Run every case and score each dimension separately.

    Returns a dict of per-case results plus the aggregate metrics.  Nothing here
    raises: a failing case is data, not an exception.
    """
    rows = []
    for case in cases:
        try:
            result = engine.understand(case.text, context=case.context or None)
        except Exception as exc:                  # pragma: no cover - defensive
            rows.append({"case": case, "error": f"{type(exc).__name__}: {exc}",
                         "ok": False})
            continue

        failures: List[str] = []
        if result.status != case.expect_status:
            failures.append(f"status {result.status!r} != {case.expect_status!r}")

        corrected = result.corrected_text.lower()
        for want in case.expect_corrections:
            if want.lower() not in corrected:
                failures.append(f"correction missing: {want!r}")
        for bad in case.forbid:
            # Word-boundary match, not substring: "jum" is inside "jump", and a
            # substring check reported a correct correction as a failure.  An
            # evaluation that cannot tell "jum" from "jump" is not measuring
            # spelling at all.
            if re.search(rf"(?<![a-z]){re.escape(bad.lower())}(?![a-z])",
                         corrected):
                failures.append(f"forbidden text present: {bad!r}")

        concepts = " ".join(result.implied_skills).lower()
        for want in case.expect_concepts:
            if want.lower() not in concepts:
                failures.append(f"concept missing: {want!r}")

        negated = {n.lower() for n in result.negated_requirements}
        for want in case.expect_negated:
            if want.lower() not in negated:
                failures.append(f"negation missing: {want!r}")

        preserved = {p.lower() for p in result.preserved_terms}
        entities = {e.name.lower() for e in result.entities}
        for want in case.expect_preserved:
            if want.lower() not in preserved | entities:
                failures.append(f"term not preserved: {want!r}")

        if case.expect_relation:
            want = [w.lower() for w in case.expect_relation]
            matched = any(
                [a.subject.lower(), a.action.lower(), a.target.lower(),
                 a.relationship.lower()] == want
                for a in result.actions)
            if not matched:
                got = [[a.subject, a.action, a.target, a.relationship]
                       for a in result.actions]
                failures.append(f"relation missing: want {want}, got {got}")

        if case.expect_question:
            question = (result.clarification.question.lower()
                        if result.clarification else "")
            for want in case.expect_question:
                if want.lower() not in question:
                    failures.append(f"question does not mention {want!r}")

        rows.append({"case": case, "result": result, "ok": not failures,
                     "failures": failures})

    return {"rows": rows, "metrics": _metrics(rows)}


def _metrics(rows: Sequence[Dict]) -> Dict[str, float]:
    def rate(predicate: Callable[[Dict], bool]) -> float:
        if not rows:
            return 0.0
        return round(sum(1 for r in rows if predicate(r)) / len(rows), 3)

    passed = rate(lambda r: r.get("ok", False))
    by_category: Dict[str, List[bool]] = {}
    for row in rows:
        by_category.setdefault(row["case"].category, []).append(
            row.get("ok", False))

    # The two critical metrics, computed from behaviour rather than from a
    # self-report.
    should_ask = [r for r in rows
                  if r["case"].expect_status == "needs_clarification"]
    asked = [r for r in should_ask
             if r.get("result") and r["result"].status == "needs_clarification"]
    unjustified = [r for r in rows
                   if r["case"].expect_status == "ready"
                   and r.get("result")
                   and r["result"].status == "needs_clarification"]
    clean = [r for r in rows if r["case"].expect_status == "ready"]

    # Intent preservation: the corrected text must not contain a forbidden
    # substitution and must contain every required correction.
    intent_ok = [r for r in rows if r.get("ok")]

    return {
        "cases": len(rows),
        "pass_rate": passed,
        "clarification_recall": (round(len(asked) / len(should_ask), 3)
                                 if should_ask else 1.0),
        "unnecessary_clarification_rate": (round(len(unjustified) / len(clean), 3)
                                           if clean else 0.0),
        "unjustified_guess_rate": (round(
            sum(1 for r in should_ask
                if r.get("result") and r["result"].status == "ready")
            / len(should_ask), 3) if should_ask else 0.0),
        "intent_preservation_rate": round(len(intent_ok) / len(rows), 3)
        if rows else 0.0,
        "by_category": {k: round(sum(v) / len(v), 3)
                        for k, v in sorted(by_category.items())},
    }


def report(result: Dict[str, object], show_failures: bool = True) -> str:
    """A compact human-readable summary."""
    metrics = result["metrics"]                     # type: ignore[index]
    lines = [f"cases: {metrics['cases']}  pass: {metrics['pass_rate']:.1%}",
             f"unjustified guess rate: {metrics['unjustified_guess_rate']:.1%}"
             f"  (critical)",
             f"clarification recall: {metrics['clarification_recall']:.1%}",
             f"unnecessary clarification: "
             f"{metrics['unnecessary_clarification_rate']:.1%}",
             "by category:"]
    for name, value in metrics["by_category"].items():   # type: ignore[index]
        lines.append(f"  {name:<24} {value:.0%}")
    if show_failures:
        for row in result["rows"]:                   # type: ignore[index]
            if not row.get("ok"):
                lines.append(f"FAIL [{row['case'].category}] {row['case'].text!r}")
                for failure in row.get("failures", [row.get("error", "")]):
                    lines.append(f"     {failure}")
    return "\n".join(lines)
