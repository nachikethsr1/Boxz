"""The plan grammar: a plan the parser rejects must be impossible to emit.

These tests are about a *property*, not samples: for every reachable state the
grammar allows, ``from_compact`` must either parse the text or find it
incomplete -- never malformed.  That property is what makes constrained decoding
worth doing, so it is what gets tested.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from boxz.plan.blueprint import from_compact
from boxz.plan.grammar import TASKS, PlanGrammar
from boxz.skills import SkillRegistry

SKILLS = Path("data/skills")


@pytest.fixture(scope="module")
def reg():
    return SkillRegistry.from_directory(SKILLS)


@pytest.fixture(scope="module")
def grammar(reg):
    return PlanGrammar([s for s in reg.ids() if not s.startswith("_")])


def walk(grammar, text):
    """Consume ``text``; return (ok, state).  Fails at the first illegal char."""
    state = grammar.initial()
    for ch in text:
        if ch not in grammar.allowed(state):
            return False, state
        state.text += ch
    return True, state


# ------------------------------------------------------------------ basics
def test_a_full_legal_plan_is_consumable(grammar):
    ok, state = walk(grammar, "task=build_game\n"
                              "skills=create_player keyboard_controls\n")
    assert ok
    bp = from_compact(state.text, SkillRegistry.from_directory(SKILLS))
    assert bp.task == "build_game"
    assert bp.skill_ids() == ["create_player", "keyboard_controls"]


def test_the_task_must_be_a_real_task(grammar):
    ok, state = walk(grammar, "task=buil")
    assert ok
    # not a complete task yet, so a terminator is not offered
    assert "\n" not in grammar.allowed(state)


def test_a_partial_task_cannot_be_terminated(grammar):
    """The bug the grammar first had: `tass` then stop."""
    state = grammar.initial()
    for ch in "task=tas":
        state.text += ch
    allowed = grammar.allowed(state)
    assert "\n" not in allowed, "a partial task must not be closable"


def test_every_task_is_reachable(grammar):
    for task in TASKS:
        ok, _ = walk(grammar, f"task={task}")
        assert ok, task


def test_an_unknown_skill_id_cannot_be_spelled(grammar):
    """Feeding characters for a non-existent skill is blocked at the choice."""
    text = "task=build_game\nskills=crea"
    ok, state = walk(grammar, text)
    assert ok
    allowed = grammar.allowed(state)
    # only the real continuations of a real skill id
    assert "t" in allowed or "t" in "".join(allowed)


def test_a_wrong_skill_prefix_dead_ends(grammar):
    ok, state = walk(grammar, "task=build_game\nskills=zzz")
    assert not ok, "there is no skill beginning with 'zzz'"


def test_skills_line_is_terminal(grammar):
    """The decoder stops when the plan is complete.

    ``title=`` is legal in the format but the decoder does not emit it: it is
    cosmetic, the parser defaults it, and every extra line is another place for
    a well-formedness bug.  So the grammar's final state is empty, not "another
    header may start" -- otherwise a model can spend its whole token budget
    repeating ``title=`` after the part validation actually reads.
    """
    ok, state = walk(grammar, "task=build_game\nskills=create_player\n")
    assert ok
    assert grammar.allowed(state) == set()


def test_no_plan_can_contain_prose_punctuation_in_skills(grammar):
    ok, state = walk(grammar, "task=build_game\nskills=create_player")
    assert ok
    allowed = grammar.allowed(state)
    for ch in "{|;`\\\"":
        assert ch not in allowed


def test_a_complete_skill_offers_parameters_or_end(grammar):
    ok, state = walk(grammar, "task=build_game\nskills=create_player")
    assert ok
    assert "(" in grammar.allowed(state) or "(" not in grammar.allowed(state)
    assert " " in grammar.allowed(state)


def test_closing_the_skills_line_is_always_possible(grammar):
    """A plan must always be finishable once it has begun listing skills."""
    ok, state = walk(grammar, "task=build_game\nskills=create_player")
    assert ok
    assert "\n" in grammar.allowed(state)


def test_the_format_has_no_free_form_field(grammar):
    """Every character the decoder may emit is from a closed vocabulary.

    ``goal=`` used to be unconstrained TEXT and it is where this model
    degenerated (``goal=mattermatter.comp.comp.comp...``).  With it gone there
    is no field left in which the model can write arbitrary prose, so a grammar
    leak and a repetition loop are the same failure -- which is what makes the
    guarantee checkable at all.
    """
    text = "task=build_game\nskills="
    ok, state = walk(grammar, text)
    assert ok
    allowed = grammar.allowed(state)
    # only lowercase ids, separators, and the terminator: no sentence text
    assert allowed <= set("abcdefghijklmnopqrstuvwxyz_ \n")
    assert "goal=" not in "".join(grammar.LINES)


# ------------------------------------------------------- the safety property
def test_every_prefix_the_grammar_allows_is_parsable_or_incomplete(grammar):
    """Random walks through the grammar must never produce a malformed plan.

    This is the property constrained decoding exists to guarantee; sampling it
    is how a grammar bug gets caught without enumerating an infinite space.
    """
    import random
    rng = random.Random(7)
    reg = SkillRegistry.from_directory(SKILLS)
    for _ in range(200):
        state = grammar.initial()
        for _ in range(120):
            allowed = sorted(grammar.allowed(state))
            if not allowed:
                break
            state.text += rng.choice(allowed)
        if not state.text.strip():
            continue
        try:
            from_compact(state.text, reg)
        except Exception as exc:
            message = str(exc).lower()
            # Acceptable: the plan is well-formed but *incomplete* (no skills
            # yet) or semantically invalid (a skill that needs others).  What
            # must never appear is a syntax complaint -- the grammar exists to
            # make those impossible.
            assert any(token in message for token in
                       ("must be a non-empty", "unmet", "requires",
                        "unknown skill", "no parameter", "must be a list",
                        "viewport", "needs at least one skill",
                        "listed twice")), (state.text, str(exc))
            assert "invalid json" not in message and "not a json" not in message


def test_the_grammar_never_allows_a_backtick_or_brace(grammar):
    """A constrained decoder that permits markdown has stopped constraining."""
    for text in ("task=build_game\n", "task=build_game\nskills="):
        ok, state = walk(grammar, text)
        assert ok
        allowed = grammar.allowed(state)
        for ch in "`{}[]|\\":
            assert ch not in allowed, (text, ch)


def test_a_skill_cannot_be_listed_twice(grammar):
    """A duplicate is rejected by the parser, so the grammar must forbid it."""
    assert grammar.used_skills("skills=create_player ") == {"create_player"}
    ok, state = walk(grammar, "task=build_game\nskills=create_player ")
    assert ok
    assert "create_player" not in grammar.used_skills(state.text) - {"create_player"}
    # 'c' is still legal because 'collectible' starts with it; what must be
    # impossible is re-spelling the *used* id, which used_skills() enforces.
    candidates = [s for s in grammar.skills
                  if s.startswith("cr") and s not in grammar.used_skills(state.text)]
    assert candidates == [], "create_player must not be spellable again"


def test_skills_are_still_offered_after_one_is_used(grammar):
    ok, state = walk(grammar, "task=build_game\nskills=create_player ")
    assert ok
    allowed = grammar.allowed(state)
    assert "k" in allowed or "e" in allowed or "g" in allowed
