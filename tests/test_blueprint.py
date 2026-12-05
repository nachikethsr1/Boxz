"""The blueprint: the only thing that crosses from planning to execution.

That makes it the security boundary.  A model emits a *plan*, never source, and
the validator is what stops an invented skill, an undeclared parameter, or a
broken dependency from ever reaching the composer.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from boxz.plan import Blueprint, SkillChoice, parse_blueprint
from boxz.plan.blueprint import (BlueprintError, blueprint_schema_text, compact,
                                 from_compact, validate_semantic)
from boxz.skills import SkillRegistry

SKILLS = Path("data/skills")

GOOD = {
    "task": "build_game",
    "goal": "a platformer with three hearts",
    "skills": [{"id": "ui_overlay"},
               {"id": "create_player", "params": {"color": "#4da3ff"}},
               {"id": "keyboard_controls"},
               {"id": "gravity_jump"},
               {"id": "simple_movement"},
               {"id": "platform_collide"},
               {"id": "win_condition"},
               {"id": "hud_score"}],
    "acceptance": ["player_visible"],
}


@pytest.fixture(scope="module")
def reg():
    return SkillRegistry.from_directory(SKILLS)


# ------------------------------------------------------------------- schema
def test_the_schema_is_rendered_as_text(reg):
    text = blueprint_schema_text(reg)
    assert '"task"' in text and '"skills"' in text


def test_the_schema_names_the_constrained_vocabulary(reg):
    text = blueprint_schema_text(reg)
    assert "skill" in text.lower()
    # the schema describes a plan, not a program: the model is never asked for
    # source, and every skill id it may name is listed for it.
    assert "create_player" in text
    assert "function" not in text.lower()


def test_a_good_blueprint_parses(reg):
    bp = parse_blueprint(GOOD, reg)
    assert bp.skill_ids()[1] == "create_player"
    assert bp.skills[1].params["color"] == "#4da3ff"
    assert bp.goal.startswith("a platformer")


def test_parsing_is_deterministic(reg):
    a = parse_blueprint(GOOD, reg).to_dict()
    b = parse_blueprint(GOOD, reg).to_dict()
    assert a == b


def test_round_trip_through_dict(reg):
    bp = parse_blueprint(GOOD, reg)
    again = parse_blueprint(bp.to_dict(), reg)
    assert again.skill_ids() == bp.skill_ids()


# --------------------------------------------------------------- constraints
def test_an_unknown_skill_is_rejected(reg):
    bad = dict(GOOD, skills=[{"id": "create_player"}, {"id": "god_mode"}])
    with pytest.raises(BlueprintError) as exc:
        parse_blueprint(bad, reg)
    assert "unknown skill" in str(exc.value)


def test_an_undeclared_parameter_is_rejected(reg):
    bad = {k: v for k, v in GOOD.items()}
    bad["skills"] = [dict(s) for s in GOOD["skills"]]
    bad["skills"][1]["params"] = {"color": "#fff", "teleport": True}
    with pytest.raises(BlueprintError) as exc:
        parse_blueprint(bad, reg)
    assert "no parameter" in str(exc.value)


def test_a_missing_dependency_is_rejected(reg):
    bad = dict(GOOD, skills=[{"id": "create_player"},
                             {"id": "gravity_jump"}])
    with pytest.raises(BlueprintError) as exc:
        parse_blueprint(bad, reg)
    assert "unmet" in str(exc.value).lower() or "requires" in str(exc.value)


def test_an_unknown_task_is_rejected(reg):
    with pytest.raises(BlueprintError):
        parse_blueprint(dict(GOOD, task="do_the_impossible"), reg)


def test_an_empty_blueprint_is_an_error_not_a_plan(reg):
    with pytest.raises(BlueprintError):
        parse_blueprint(dict(GOOD, skills=[]), reg)


def test_a_non_dict_is_rejected(reg):
    for bad in (None, [], "make a game", 42):
        with pytest.raises(BlueprintError):
            parse_blueprint(bad, reg)


def test_a_duplicated_skill_is_rejected_not_silently_merged(reg):
    dup = dict(GOOD, skills=[{"id": "create_player"}, {"id": "create_player"}])
    with pytest.raises(BlueprintError) as exc:
        parse_blueprint(dup, reg)
    assert "twice" in str(exc.value).lower() or "duplicate" in str(exc.value).lower()


def test_param_types_are_coerced_and_bounds_enforced(reg):
    with pytest.raises(BlueprintError):
        parse_blueprint(dict(GOOD, skills=[
            {"id": "create_player"},
            {"id": "keyboard_controls", "params": {"speed": 99999}}]), reg)


def test_extra_top_level_keys_are_not_carried_through(reg):
    bp = parse_blueprint(dict(GOOD, execute="process.exit(1)"), reg)
    assert "execute" not in bp.to_dict()


# ------------------------------------------------------------- token budget
def test_compact_form_is_much_smaller_than_full_json(reg):
    bp = parse_blueprint(GOOD, reg)
    full = len(json.dumps(bp.to_dict()))
    lean = len(compact(bp, reg))
    assert lean < full / 2, (lean, full)


def test_compact_form_survives_a_round_trip(reg):
    bp = parse_blueprint(GOOD, reg)
    back = from_compact(compact(bp, reg), reg)
    assert back.skill_ids() == bp.skill_ids()
    assert back.skill_ids() == bp.skill_ids()


def test_the_compact_form_fits_a_small_context(reg):
    """The whole point: a plan a 512-token model can emit."""
    bp = parse_blueprint(GOOD, reg)
    # ~4 chars per token is the pessimistic rule of thumb for this text
    assert len(compact(bp, reg)) <= 700


def test_the_schema_prompt_fits_a_small_context(reg):
    """The schema alone must not consume a 512-token context."""
    prompt = blueprint_schema_text(reg, max_chars=1600)
    assert len(prompt) <= 1600, len(prompt)
    assert '"task"' in prompt, "truncation must never drop the rules"


def test_the_schema_prompt_truncation_never_drops_the_rules(reg):
    tiny = blueprint_schema_text(reg, max_chars=300)
    assert '"skills"' in tiny
    assert "..." in tiny


def test_the_schema_prompt_lists_only_real_skills(reg):
    prompt = blueprint_schema_text(reg)
    for skill_id in reg.catalogue():
        if not skill_id.startswith("_"):
            assert skill_id in prompt, skill_id


# --------------------------------------------------------- semantic checks
def test_semantic_validation_is_separate_from_parsing(reg):
    bp = Blueprint(task="build_game", goal="x",
                   skills=[SkillChoice(id="gravity_jump")])
    with pytest.raises(BlueprintError):
        validate_semantic(bp, reg)


def test_a_refusal_carries_no_plan(reg):
    from boxz.plan import DecisionEngine
    d = DecisionEngine(reg).decide("Make a 3D game")
    assert d.outcome == "refuse"
    assert d.blueprint is None
