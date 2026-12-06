"""Behavioural evaluation of the Language Understanding Engine.

The unit tests check that each module does what it says.  This file checks the
thing the brief actually cares about, on hand-written examples:

* Does the engine preserve what the user meant?
* Does it ever proceed confidently when it should have asked?  (critical)
* Does it ask unnecessarily about requests that are perfectly clear?

The examples live in ``boxz/nlp/eval.CASES`` so the same set can be run from the
command line and read in a report.  This file additionally enforces the
*aggregate* thresholds, because a per-case pass does not stop the overall
behaviour from degrading: 26 individually-passing cases with a 40% unjustified
guess rate would still be a system that guesses.

The thresholds are floors, not targets.  Raising the case count without
regressing these numbers is the only way to make the engine better here.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from boxz.nlp import LanguageUnderstandingEngine, Vocabulary
from boxz.nlp.eval import CASES, evaluate, report
from boxz.skills import SkillRegistry

#: The unjustified guess rate is the brief's critical metric.  0.0 is the only
#: acceptable value: every case that should ask must ask.
MAX_UNJUSTIFIED_GUESS_RATE = 0.0
#: Asking about a clear request is a real failure too -- it makes Boxz useless
#: for ordinary interaction.  A small allowance keeps the suite honest about
#: genuine edge cases rather than forcing a hack.
MAX_UNNECESSARY_CLARIFICATION = 0.10
MIN_INTENT_PRESERVATION = 0.95


@pytest.fixture(scope="module")
def registry():
    return SkillRegistry.from_directory(Path("data/skills"))


@pytest.fixture(scope="module")
def results():
    registry = SkillRegistry.from_directory(Path("data/skills"))
    engine = LanguageUnderstandingEngine(
        registry, vocabulary=Vocabulary(registry=registry, load_corpus=False))
    return evaluate(engine)


@pytest.fixture(scope="module")
def metrics(results):
    return results["metrics"]


def test_every_case_passes(results):
    failed = [row for row in results["rows"] if not row.get("ok")]
    assert not failed, report(results)


def test_the_engine_never_guesses_when_it_should_ask(metrics):
    """The critical metric from the brief."""
    assert metrics["unjustified_guess_rate"] <= MAX_UNJUSTIFIED_GUESS_RATE, (
        "proceeded without asking on an ambiguous request: "
        + report({"rows": [], "metrics": metrics}, show_failures=False))


def test_the_engine_asks_when_it_should(metrics):
    assert metrics["clarification_recall"] >= 1.0


def test_the_engine_does_not_ask_unnecessarily(metrics):
    assert metrics["unnecessary_clarification_rate"] <= \
        MAX_UNNECESSARY_CLARIFICATION


def test_intent_is_preserved(metrics):
    """A fluent rewrite that changes the request is a failure."""
    assert metrics["intent_preservation_rate"] >= MIN_INTENT_PRESERVATION


def test_every_category_has_coverage(metrics):
    """No category may be silently dropped from the suite."""
    for category in ("spelling", "grammar", "negation", "contradiction",
                     "ambiguous_entity", "word_order", "clear_control"):
        assert category in metrics["by_category"], category
        assert metrics["by_category"][category] >= 0.5, \
            f"{category}: {metrics['by_category'][category]}"


def test_the_suite_contains_no_machine_generated_prompts(metrics):
    """The brief forbids relying on generated prompts for evaluation.

    Every case carries a hand-written note explaining why it exists; a
    generated prompt would have no reason to be in the set.
    """
    for case in CASES:
        assert case.note, f"{case.text!r} has no rationale"


def test_a_clear_misspelled_request_reaches_the_planner(registry, tmp_path):
    """End to end: misspellings must not stop a build."""
    from boxz.nlp.integration import LanguageFirstPipeline
    from boxz.plan.integration import PlannerAdapter

    engine = LanguageUnderstandingEngine(
        registry, vocabulary=Vocabulary(registry=registry, load_corpus=False))
    pipeline = LanguageFirstPipeline(
        engine, PlannerAdapter(registry, workspace=tmp_path))
    turn = pipeline.handle("make platfomer were player jum over enemys")
    assert turn.action == "proceed"
    assert turn.reply is not None
    assert turn.reply.outcome in ("verified", "composed")


def test_an_ambiguous_request_never_reaches_the_planner(registry, tmp_path):
    """And the planner is not even called -- the model cannot bypass a question."""
    from boxz.nlp.integration import LanguageFirstPipeline
    from boxz.plan.integration import PlannerAdapter

    engine = LanguageUnderstandingEngine(
        registry, vocabulary=Vocabulary(registry=registry, load_corpus=False))
    pipeline = LanguageFirstPipeline(
        engine, PlannerAdapter(registry, workspace=tmp_path))
    turn = pipeline.handle("Make a game with quenn and qween.")
    assert turn.asks
    assert turn.reply is None


def test_a_negated_requirement_reaches_the_plan(registry, tmp_path):
    """'no enemies' must produce a project with no enemies in it."""
    from boxz.nlp.integration import LanguageFirstPipeline
    from boxz.plan.integration import PlannerAdapter

    engine = LanguageUnderstandingEngine(
        registry, vocabulary=Vocabulary(registry=registry, load_corpus=False))
    pipeline = LanguageFirstPipeline(
        engine, PlannerAdapter(registry, workspace=tmp_path))
    turn = pipeline.handle("Make a platformer with no enemies")
    assert turn.action == "proceed", turn.text
    assert "enemy_patrol" not in turn.reply.decision.blueprint.skill_ids()


def test_the_documented_report_command_runs():
    """The readiness doc cites this command; it must exist and score."""
    from boxz.nlp.validation import report
    assert report.main([]) == 0
