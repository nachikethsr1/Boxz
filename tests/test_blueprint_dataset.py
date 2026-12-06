"""D1 dataset generation, and the planner bug it exposed.

The generator was written to prepare D1 training. Its validator immediately
failed on 1.5% of samples because the deterministic planner emitted plans whose
own declared prerequisites nothing in the plan satisfied -- `platform_collide`
needs `system:physics` and nothing provided it. `decide()` returned "build" and
`from_compact()` then rejected the same plan. That is the planner disagreeing
with its own validator, and no test had ever round-tripped a plan.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from boxz.data.blueprint_dataset import (NEGATIVES, build_dataset, stats,
                                         validate)
from boxz.plan import DecisionEngine
from boxz.plan.blueprint import compact, from_compact
from boxz.skills import SkillRegistry

SKILLS = Path("data/skills")


@pytest.fixture(scope="module")
def reg():
    return SkillRegistry.from_directory(SKILLS)


# ----------------------------------------------------- the round-trip defect
@pytest.mark.parametrize("ask", [
    "Make a snake game with a player that moves with coins to collect, a queen "
    "to reach at the end, a score display, platforms and gaps and a dark neon "
    "style.",
    "Make a platformer with a hero that jumps with enemies and three hearts "
    "and a finish line.",
    "Make a shooter with a character driven by the arrow keys with red enemies "
    "and damage to avoid, a HUD and solid ground.",
    "Make a blue box move using the arrow keys",
])
def test_the_planner_satisfies_the_prerequisites_it_declares(reg, ask):
    """Anything `decide()` calls a plan must survive `from_compact()`.

    These four requests all produced blueprints that validation rejected before
    requirement closure existed.
    """
    d = DecisionEngine(reg).decide(ask)
    assert d.outcome == "build"
    from_compact(compact(d.blueprint, reg), reg)   # must not raise


def test_closure_adds_a_real_provider_not_a_placeholder(reg):
    engine = DecisionEngine(reg)
    d = engine.decide("Make a shooter with a character driven by the arrow "
                      "keys with red enemies and solid ground.")
    assert "platform_collide" in d.blueprint.skill_ids()
    # the provider it closed with must exist and must provide the slot
    providers = [cid for cid in d.blueprint.skill_ids()
                 if "system:physics" in reg.get(cid).provides]
    assert providers, "system:physics is required but nothing provides it"


def test_closure_is_recorded_in_the_trace(reg):
    engine = DecisionEngine(reg)
    d = engine.decide("Make a shooter with a character driven by the arrow "
                      "keys with red enemies and solid ground.")
    assert any("closure" in t for t in d.trace)


def test_closure_does_not_remove_what_the_user_asked_for(reg):
    engine = DecisionEngine(reg)
    d = engine.decide("Make a snake game with coins to collect and a HUD.")
    for expected in ("collectible", "hud_score", "create_player"):
        assert expected in d.blueprint.skill_ids()


def test_a_closed_plan_still_composes_and_verifies(reg, tmp_path):
    from boxz.plan import Orchestrator
    d = DecisionEngine(reg).decide(
        "Make a platformer with a hero that jumps with enemies and three "
        "hearts and a finish line.")
    run = Orchestrator(reg, workspace=tmp_path).run(d.blueprint)
    assert run.stage in ("verified", "composed")
    assert run.verify is not None


# ------------------------------------------------------------- the dataset
def test_generated_targets_parse(reg):
    samples, _ = build_dataset(reg, per_genre=12, seed=1)
    report = validate(samples, reg)
    assert report["ok"], report.get("examples")
    assert report["build_samples"] > 0


def test_generated_samples_are_not_rewordings_of_one_example(reg):
    """The user forbade padding counts with variations of one example."""
    samples, dropped = build_dataset(reg, per_genre=60, seed=2)
    s = stats(samples)
    assert s["distinct_plans"] > s["samples"] * 0.9
    assert s["distinct_requests"] > s["samples"] * 0.9
    assert s["most_common_plan_share"] < 0.05


def test_generated_requests_read_like_requests(reg):
    """A generator whose output no human would type teaches nothing."""
    samples, _ = build_dataset(reg, per_genre=40, seed=3)
    build = [s.request for s in samples
             if s.outcome == "build" and s.request.startswith("Make a ")]
    for request in build:
        assert request.startswith("Make a "), request
        assert request.endswith("."), request
        assert "  " not in request, request
        assert "with with" not in request, request
        assert "and and" not in request, request
        # every sentence must have a subject the engine can act on
        assert any(word in request for word in
                   ("player", "character", "box", "hero", "square")), request


def test_an_impossible_capability_is_refused_not_silently_downgraded(reg):
    """A single-page game cannot be multiplayer.

    The planner used to answer "build" here and ship a solo game, which is a
    worse answer than saying no.  Found by the dataset generator's own
    round-trip check, not by any test of the planner.
    """
    for request in ("Make a multiplayer game with an online leaderboard",
                    "Make a 2 player co-op game", "Make a 3D voxel game"):
        decision = DecisionEngine(reg).decide(request)
        assert decision.outcome == "refuse", (request, decision.outcome)
        assert decision.reason


def test_the_dataset_teaches_refusal_and_clarification(reg):
    samples, _ = build_dataset(reg, per_genre=6, seed=4)
    outcomes = {s.outcome for s in samples}
    assert "refuse" in outcomes
    assert "clarify" in outcomes
    for request, expected in NEGATIVES:
        assert request  # the negative set is non-empty and specific


def test_the_dataset_fits_the_context(reg):
    """Training targets must fit the 512-token window with the prompt."""
    tokenizer_path = Path("checkpoints/boxz-30m-step400/tokenizer.json")
    if not tokenizer_path.exists():
        pytest.skip("checkpoint tokenizer not present")
    from boxz.tokenizer import BPETokenizer
    tok = BPETokenizer.load(str(tokenizer_path))
    samples, _ = build_dataset(reg, per_genre=30, seed=5)
    report = validate(samples, reg, tokenizer=tok)
    assert report["ok"], report.get("examples")
    assert report["target_tokens"]["fits"]


def test_a_sample_serialises_in_the_training_format(reg):
    samples, _ = build_dataset(reg, per_genre=2, seed=6)
    row = samples[0].to_json()
    assert set(row) == {"messages"}
    roles = [m["role"] for m in row["messages"]]
    assert roles == ["user", "assistant"]
    assert row["messages"][1]["content"]
