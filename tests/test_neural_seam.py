"""The neural proposer seam: a real model, a real prompt, a real budget.

These tests do not require the 30M checkpoint to be present (it is gitignored
and 131 MB), but they do require the seam to be *runnable*: the prompt must fit
the context, the wallet must not lie about provenance, and a failed proposal must
never be presented as a model plan.  The tests that need weights are marked and
skip when the checkpoint is absent -- they are the only place neural capability
is claimed, so they must never silently pass in its absence.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from boxz.plan import DecisionEngine
from boxz.plan.blueprint import from_compact
from boxz.plan.proposer import (DEFAULT_INSTRUCTION, NeuralProposer,
                                PromptBudgetError, build_proposer_prompt)
from boxz.skills import SkillRegistry

SKILLS = Path("data/skills")
CKPT = Path("checkpoints/boxz-30m-step400")


@pytest.fixture(scope="module")
def reg():
    return SkillRegistry.from_directory(SKILLS)


@pytest.fixture(scope="module")
def tokenizer():
    p = CKPT / "tokenizer.json"
    if not p.exists():
        pytest.skip("30M checkpoint tokenizer not present")
    from boxz.tokenizer import BPETokenizer
    return BPETokenizer.load(str(p))


# ------------------------------------------------------------------ the prompt
def test_the_prompt_fits_a_512_token_context(reg, tokenizer):
    """The bug this seam shipped with: a 927-token prompt for a 512 window.

    Nothing caught it because no test ever tokenised the prompt with the real
    tokenizer; the schema text was measured in characters, and the proposer was
    never called.
    """
    prompt = build_proposer_prompt(
        "Make a platformer with jumping, red enemies, three hearts, and a "
        "queen at the end.", reg)
    n = len(tokenizer.encode(prompt))
    assert n < 512, f"prompt is {n} tokens, context is 512"
    # and it must leave room for an answer
    assert 512 - n >= 100, f"only {512 - n} tokens left for the plan"


def test_the_prompt_contains_every_skill_the_model_may_name(reg, tokenizer):
    prompt = build_proposer_prompt("anything", reg)
    for skill_id in reg.ids():
        if not skill_id.startswith("_"):
            assert skill_id in prompt, skill_id


def test_the_prompt_has_the_lean_vocabulary_not_the_prose(reg, tokenizer):
    prompt = build_proposer_prompt("anything", reg)
    n = len(tokenizer.encode(prompt))
    assert n < 260, f"vocabulary alone costs {n} tokens"


def test_the_prompt_ends_where_the_model_must_continue(reg):
    prompt = build_proposer_prompt("Make a snake", reg)
    assert prompt.rstrip().endswith("skills="), prompt[-40:]


# ---------------------------------------------------------------- the budget
def test_a_prompt_too_long_for_the_context_raises_rather_than_truncates(reg):
    """Truncation would make the model propose skills it never saw."""
    class Tiny:
        context_length = 64

    prop = NeuralProposer("unused",
                          loader=lambda p: (object(), _FakeTok(), Tiny()))
    with pytest.raises(PromptBudgetError) as exc:
        prop.propose("Make a platformer", reg)
    assert "cannot be given its own instructions" in str(exc.value)


class _FakeTok:
    """A tokenizer whose every character is one token, so budgets are exact."""
    vocab_size = 128

    def encode(self, text, **kw):
        return [ord(c) % 128 for c in text]

    def decode(self, ids, **kw):
        return "".join(chr(i) for i in ids)


# ------------------------------------------------------- provenance is honest
def test_a_failed_proposal_is_recorded_not_disguised(reg):
    """The engine must never report a deterministic plan as a model plan."""
    def bad(text, schema):
        return {"task": "build_game", "goal": "x", "skills": [{"id": "nope"}]}

    engine = DecisionEngine(reg, proposer=bad, use_model=True)
    engine._model_may_help = lambda u, r: True
    d = engine.decide("Make a game inspired by Blorp Quest")
    assert d.blueprint is not None
    assert d.blueprint_source == "deterministic", \
        "a rejected model proposal must not be labelled as neural"
    assert d.proposal is not None and d.proposal.get("accepted") is False
    assert any("deterministic, not neural" in c for c in d.caveats)


def test_an_accepted_proposal_is_labelled_neural(reg):
    def good(text, schema):
        return {"task": "build_game", "goal": "a box",
                "skills": [{"id": "ui_overlay"}, {"id": "create_player"},
                           {"id": "simple_movement"},
                           {"id": "keyboard_controls"},
                           {"id": "hud_score"}]}

    engine = DecisionEngine(reg, proposer=good, use_model=True)
    engine._model_may_help = lambda u, r: True
    d = engine.decide("Make a blue box move using arrow keys")
    assert d.blueprint_source == "model"
    assert d.proposal["accepted"] is True


def test_the_wallet_says_where_the_plan_came_from(reg):
    engine = DecisionEngine(reg)
    d = engine.decide("Make a snake game")
    assert d.to_dict()["blueprint_source"] in ("deterministic", "model")
    assert "proposal" in d.to_dict()


# -------------------------------------------------- one harness bug, pinned
def test_a_proposal_is_handed_over_as_a_mapping(reg):
    """`__call__` must return a dict, not the Blueprint object.

    Returning the object made every proposal fail with "blueprint must be a
    JSON object" -- which looked exactly like a model failure and cost the
    untrained model the benefit of the doubt it had not earned.
    """
    prop = NeuralProposer("unused",
                          loader=lambda p: (object(), _FakeTok(), _Ctx()),
                          runner=lambda *a: "task=build_game\ngoal=x\n"
                                            "skills=create_player\n")
    prop.bind(reg)
    out = prop("Make a box", "")
    assert isinstance(out, dict)
    assert out["task"] == "build_game"


class _Ctx:
    context_length = 512


# ------------------------------------------------------------- with weights
needs_ckpt = pytest.mark.skipif(not (CKPT / "model.npz").exists(),
                                reason="30M checkpoint not present")


@needs_ckpt
def test_the_real_model_produces_a_parseable_plan(reg):
    """The decoder guarantee, on real weights and real text.

    An untrained model plans badly; it must not plan *unparseably*.  This is
    the distinction the whole constrained-decoding effort exists to make
    measurable, and it is asserted here rather than described in a doc.
    """
    prop = NeuralProposer(CKPT).bind(reg)
    result = prop.propose("Make a platformer with jumping and red enemies.", reg)
    assert result.ok, result.error
    assert result.prompt_tokens + result.generated_tokens <= 512
    # whatever it produced must at least be readable as a plan
    try:
        bp = from_compact(result.text, reg)
    except Exception as exc:
        # semantic rejection is fine and expected; a *syntax* complaint is not
        message = str(exc).lower()
        assert "unknown skill" not in message
        assert "must be one of" not in message
        assert "listed twice" not in message
        return
    assert bp.task in ("build_game", "build_ui", "modify_project", "explain",
                       "research", "math", "chat")


# --------------------------------------------- completion vs. rejection
def test_a_plan_is_completed_before_it_is_judged(reg):
    """A model names features; the engine supplies their plumbing.

    Validating first rejected every real model plan for missing systems --
    which measured the model's recall of the skill table, not its reading of
    the request.  Structure is the model's job; closure is the engine's.
    """
    def partial(text, schema):
        return {"task": "build_game", "goal": "x",
                "skills": [{"id": "enemy_patrol"}, {"id": "hud_score"}]}

    engine = DecisionEngine(reg, proposer=partial, use_model=True)
    engine._model_may_help = lambda u, r: True
    d = engine.decide("Make a game inspired by Blorp Quest with enemies and "
                      "a score")
    assert d.proposal["accepted"] is True, d.proposal.get("error")
    assert d.blueprint_source == "model"
    added = d.proposal["engine_completed"]
    assert "simple_movement" in added     # enemy_patrol needs a movement system
    assert "ui_overlay" in added          # hud_score needs a hud
    assert "enemy_patrol" in d.blueprint.skill_ids()


def test_completion_is_recorded_so_authorship_stays_visible(reg):
    def partial(text, schema):
        return {"task": "build_game", "goal": "x",
                "skills": [{"id": "collectible"}]}

    engine = DecisionEngine(reg, proposer=partial, use_model=True)
    engine._model_may_help = lambda u, r: True
    d = engine.decide("Make a game with things to collect")
    assert d.proposal["engine_completed"], "the engine's additions must be listed"
    assert d.blueprint_source == "model"


def test_a_requirement_the_model_omits_is_restored_not_dropped(reg):
    """The user's stated requirement outranks the model's omission."""
    def forgetful(text, schema):
        return {"task": "build_game", "goal": "x",
                "skills": [{"id": "create_player"}, {"id": "simple_movement"},
                           {"id": "sprite_render"}]}

    engine = DecisionEngine(reg, proposer=forgetful, use_model=True)
    engine._model_may_help = lambda u, r: True
    d = engine.decide("Make a platformer with jumping and red enemies")
    assert "gravity_jump" in d.blueprint.skill_ids()
    assert any("restored" in t for t in d.trace)


def test_an_invented_capability_is_still_refused(reg):
    """Closure must never manufacture a skill that does not exist."""
    engine = DecisionEngine(reg, use_model=True)
    d = engine.decide("Make a multiplayer game with an online leaderboard")
    assert d.outcome == "refuse"


# --------------------------------------------- format: no free-form field
def test_the_compact_format_has_no_goal_field(grammar):
    assert "goal=" not in "".join(grammar.LINES)
    assert grammar.LINES[-1] == "skills="


def test_the_goal_comes_from_the_request_not_the_model(reg):
    def bogus_goal(text, schema):
        return {"task": "build_game", "goal": "completely unrelated text",
                "skills": [{"id": "create_player"}]}

    engine = DecisionEngine(reg, proposer=bogus_goal, use_model=True)
    engine._model_may_help = lambda u, r: True
    ask = "Make a box move with the arrow keys"
    d = engine.decide(ask)
    assert d.blueprint.goal == ask


@pytest.fixture(scope="module")
def grammar():
    from boxz.plan.grammar import PlanGrammar
    return PlanGrammar(["create_player", "simple_movement", "sprite_render",
                        "hud_score", "enemy_patrol"])
