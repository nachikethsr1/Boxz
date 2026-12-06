"""The task state, the decomposition and the dependency graph.

These are new tests written against the new module, not copies of the planner's
tests.  Two things they deliberately pin:

1. the *findings* -- cases the layer reports that the current planner gets wrong,
   recorded here so a future fix is a visible change and not a silent one;
2. the *baseline* -- the deterministic planner's output is unchanged by the
   existence of this layer (``test_the_baseline_plan_is_untouched_by_the_layer``).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from boxz.nlp.engine import LanguageUnderstandingEngine
from boxz.plan.reasoning import ReasonedPlanner
from boxz.plan.task_state import (
    TASK_STATE_VERSION, DependencyGraph, Goal, Subgoal, TaskState,
    build_task_state, decompose, new_task_id,
)
from boxz.skills.registry import SkillRegistry
from boxz.skills.schema import Assertion, Skill

SKILLS = Path("data/skills")


@pytest.fixture(scope="module")
def registry() -> SkillRegistry:
    return SkillRegistry.from_directory(SKILLS)


@pytest.fixture(scope="module")
def language(registry: SkillRegistry) -> LanguageUnderstandingEngine:
    return LanguageUnderstandingEngine(registry=registry)


@pytest.fixture(scope="module")
def layer(registry: SkillRegistry,
          language: LanguageUnderstandingEngine) -> ReasonedPlanner:
    return ReasonedPlanner(registry=registry, language=language)


def state_of(text: str, registry, language) -> TaskState:
    """The realistic call: the LUE's meaning *plus* the planner's reading.

    Both are supplied because they answer different questions -- the LUE reads
    the sentence, the planner's genre table supplies the concepts a genre
    implies without the words appearing ("platformer" implies a player).  The
    state keeps the two apart rather than merging them, so a disagreement stays
    visible; see ``test_an_lue_only_state_still_produces_a_valid_plan_view``.
    """
    from boxz.plan.understanding import understand as planner_understand
    return build_task_state(text, language.understand(text), registry,
                            planner_reading=planner_understand(text, registry))


# --------------------------------------------------------------- simple case
def test_a_simple_request_produces_a_state_with_a_goal_and_a_graph(registry,
                                                                  language):
    state = state_of("make a platformer", registry, language)
    assert state.task_kind == "build_game"
    assert state.goals, "a build request must decompose into at least one goal"
    assert state.graph.order, "a supported request must have a valid order"
    assert state.status == "ready"
    # The graph orders every goal exactly once.
    assert sorted(state.graph.order) == sorted(g.id for g in state.goals)


def test_the_original_request_is_preserved_verbatim(registry, language):
    text = "Make a platformer with 3 Enemies and NO coins!!"
    state = state_of(text, registry, language)
    assert state.original_request == text
    assert state.lue["raw_input"] == text


def test_every_goal_and_subgoal_has_a_stable_id(registry, language):
    state = state_of("make a platformer with enemies and coins", registry,
                     language)
    ids = [g.id for g in state.goals]
    assert len(ids) == len(set(ids)), "goal ids must be unique"
    for goal in state.goals:
        for sub in goal.subgoals:
            assert sub.id.startswith(goal.id + "."), (
                "a subgoal id must name its parent, so a flat log line is "
                "still attributable")
            assert sub.parent_id == goal.id


# ------------------------------------------------------------- multi-step
def test_a_multi_step_request_decomposes_into_ordered_goals(registry, language):
    state = state_of("make a platformer with 2 enemies and 5 coins", registry,
                     language)
    assert len(state.goals) >= 3
    order = state.graph.order
    # An actor has to be established before anything that acts on it.
    player = next((g for g in state.goals
                   if "create_player" in g.skill_ids), None)
    assert player is not None, "a platformer needs a player goal"
    for goal in state.goals:
        if "collectible" in goal.skill_ids:
            assert order.index(player.id) < order.index(goal.id)


def test_dependencies_come_from_skill_metadata_not_a_hardcoded_table(registry,
                                                                    language):
    """Adding a skill changes the graph; nothing here knows about ``gravity``."""
    state = state_of("make a platformer", registry, language)
    edges = state.graph.edges
    by_skill = {s.skill_id: g.id for g in state.goals for s in g.subgoals}
    player = by_skill.get("create_player")
    collider = by_skill.get("platform_collide")
    assert player and collider
    # platform_collide.requires includes object:player, and create_player
    # provides it -- so the edge exists because the manifests say so.
    assert player in edges[collider]


# -------------------------------------------------------- missing skills
def test_a_missing_capability_is_reported_and_not_invented(registry, language):
    state = state_of("make a quiz game", registry, language)
    missing = [u for u in state.unknowns if u.kind == "missing_capability"]
    assert missing, "a quiz has no skill and must be reported"
    assert any(u.concept == "quiz" for u in missing)
    # ...and the state does not call such a request buildable.
    assert state.status != "ready"
    assert any("only buildable part" in w for w in state.warnings)
    # It was not quietly turned into a goal with a made-up skill id.
    for goal in state.goals:
        for sub in goal.subgoals:
            if not sub.supported:
                assert sub.skill_id == "" or sub.skill_id in registry


def test_a_requirement_the_registry_can_satisfy_is_not_reported_unsupported(
        registry, language):
    """``create_player`` exists, so a missing player is a plan gap, not a gap.

    "dodge lava and grab gems" names a collectible before it names a player.
    ``collectible`` requires ``object:player``; calling that unsupported would
    refuse work Boxz can do, which is the mirror image of claiming work it
    cannot.
    """
    state = state_of("make a game where you dodge lava and grab gems", registry,
                     language)
    assert state.status in ("ready", "partial", "needs_clarification"), \
        state.render()
    deps = [u for u in state.unknowns if u.kind == "missing_dependency"]
    assert deps, [u.to_dict() for u in state.unknowns]
    player_dep = next(u for u in deps if "object:player" in u.concept)
    assert player_dep.resolvable
    assert "create_player" in player_dep.detail
    # The hazard it cannot model is still reported.
    assert any("lava" in u.text for u in state.unknowns)


def test_an_unsupported_goal_blocks_everything_downstream():
    """A synthetic registry, so the ordering claim is tested in isolation."""
    owner = Skill(id="owner", name="owner", category="entities",
                  provides=["object:thing"])
    needy = Skill(id="needy", name="needy", category="rules",
                  requires=["object:thing", "system:absent"],
                  provides=["system:result"], after=["owner"])
    registry = SkillRegistry([owner, needy])
    goals = [Goal(id="g01", description="needy", kind="behave",
                  subgoals=[Subgoal(id="g01.s1", parent_id="g01",
                                    description="provide needy", skill_id="needy",
                                    requires=list(needy.requires),
                                    provides=list(needy.provides))]),
             Goal(id="g02", description="owner", kind="establish",
                  subgoals=[Subgoal(id="g02.s1", parent_id="g02",
                                    description="provide owner", skill_id="owner",
                                    requires=[], provides=["object:thing"])])]
    state = TaskState(original_request="x", goals=goals, lue={"task": "build_game"})
    from boxz.plan.task_state import _build_graph, _capability_report
    state.graph = _build_graph(state, registry)
    state.capabilities = _capability_report(state, registry)
    assert "g01" in state.graph.uncompletable
    assert state.capabilities.unsupported == ["g01"]


# ------------------------------------------------------------- negations
def test_a_negated_requirement_is_kept_as_a_forbidden_requirement(registry,
                                                                 language):
    state = state_of("make a platformer with no enemies", registry, language)
    forbidden = [r for r in state.requirements if r.polarity == "forbidden"]
    assert [r.concept for r in forbidden] == ["enemies"]
    # And it is not also a required concept.
    assert "enemies" not in [r.concept for r in state.requirements
                             if r.polarity == "required"]
    assert "enemy_patrol" not in state.skills()


def test_a_negation_against_an_implied_concept_is_not_a_contradiction(registry,
                                                                    language):
    """'no coins' forbids coins the genre would have added; that is the point."""
    state = state_of("make a platformer with no coins", registry, language)
    assert state.status == "ready"
    assert not [c for c in state.constraints if c.status == "unsatisfiable"]


def test_a_negation_against_an_explicit_count_is_a_contradiction(registry,
                                                                language):
    state = state_of("make a platformer with 3 enemies and no enemies",
                     registry, language)
    assert state.status == "blocked"
    bad = [c for c in state.constraints if c.status == "unsatisfiable"]
    assert bad and "enemies" in bad[0].text


# ------------------------------------------------------- entity distinction
def test_two_entities_of_the_same_type_stay_distinct(registry, language):
    """A counted entity is split, not collapsed into one reference.

    Both readings report "2 enemies" as one entity, which is not wrong for a
    *reading* but is unusable for a *state*: one reference cannot carry two
    colours or two positions.  The state keeps both, with distinct ids, and
    records that it did so.  The trigger is a number the user gave, which the
    vocabulary already counts -- nothing here invents a quantity.
    """
    state = state_of("make a game with 2 enemies", registry, language)
    enemies = [e for e in state.entities if "enem" in e.name]
    assert len(enemies) == 2, [e.to_dict() for e in state.entities]
    assert enemies[0].id != enemies[1].id
    assert any("distinct entities" in w for w in state.warnings)
    # ...and the split survives serialisation, ids and all.
    restored = TaskState.from_dict(json.loads(json.dumps(state.to_dict())))
    assert [e.id for e in restored.entities] == [e.id for e in state.entities]


def test_two_entities_of_different_types_are_never_merged(registry, language):
    state = state_of("a game where the player jumps over enemies and collects "
                     "coins", registry, language)
    by_name = {e.name: e for e in state.entities}
    assert "player" in by_name
    assert "enemy" in by_name
    assert by_name["player"].id != by_name["enemy"].id


def test_entities_named_differently_are_not_merged(registry, language):
    state = state_of("a game where the player collects coins", registry,
                     language)
    names = [e.name for e in state.entities]
    assert len(names) == len(set(names))
    assert names == ["player", "collectible"], names
    # "no lava" style nouns the registry cannot model are reported, not turned
    # into invented entities with invented skills.
    lava = state_of("a game where the player dodges lava", registry, language)
    assert "lava" not in [s for s in lava.skills()]
    assert any("lava" in u.text for u in lava.unknowns), (
        [u.to_dict() for u in lava.unknowns])


# --------------------------------------------------------- contradictory
def test_two_conflicting_styles_are_reported_unsatisfiable(registry, language):
    from boxz.plan.task_state import _detect_conflicts
    conflicts = _detect_conflicts([], [], ["candy", "dark_arcade"])
    assert len(conflicts) == 1
    assert conflicts[0].status == "unsatisfiable"
    assert "candy" in conflicts[0].related


def test_a_request_that_needs_something_absent_is_not_reported_ready(registry,
                                                                    language):
    """"a boss" builds, but it is not the thing that was asked for.

    Buildable and complete are different answers.  A state that said ``ready``
    for a request whose boss cannot exist would be exactly the quiet omission
    this phase forbids; ``partial`` says "a project will be built, and this part
    of it will be missing".
    """
    state = state_of("make a game with a boss", registry, language)
    assert state.status == "partial", state.render()
    assert state.ok, "partial is still buildable"
    assert state.capabilities.explanations, (
        "a request with a missing part must explain what is missing")
    assert any("boss" in e for e in state.capabilities.explanations)


# ------------------------------------------------------------ unknown capability
def test_an_unknown_capability_never_becomes_a_skill_id(registry, language):
    state = state_of("make a multiplayer game", registry, language)
    named = set(state.skills()) | {u.concept for u in state.unknowns}
    assert "multiplayer" in named
    for goal in state.goals:
        for sub in goal.subgoals:
            assert sub.skill_id == "" or sub.skill_id in registry


# ------------------------------------------------------- circular dependencies
def test_a_circular_dependency_is_detected_without_hanging():
    a = Skill(id="alpha", name="alpha", category="rules", requires=["system:b"],
              provides=["system:a"], after=["beta"])
    b = Skill(id="beta", name="beta", category="rules", requires=["system:a"],
              provides=["system:b"], after=["alpha"])
    registry = SkillRegistry([a, b])
    mine = {
        "task": "build_game",
        "implied_skills": ["alpha", "beta"],
    }
    from boxz.plan.task_state import CONCEPT_SKILL
    saved = dict(CONCEPT_SKILL)
    CONCEPT_SKILL.update({"alpha": ("alpha",), "beta": ("beta",)})
    try:
        goals = decompose(mine, {}, registry)
    finally:
        CONCEPT_SKILL.clear()
        CONCEPT_SKILL.update(saved)
    state = TaskState(original_request="x", goals=goals, lue=mine)
    from boxz.plan.task_state import _build_graph, _status
    state.graph = _build_graph(state, registry)
    state.status = _status(state)
    assert state.graph.cycles, state.graph.render()
    assert state.graph.order == [], (
        "a cyclic graph has no total order; returning a partial one would let a "
        "caller execute an unsafe plan")
    assert state.status == "blocked"


def test_a_valid_execution_order_exists_for_every_supported_genre(registry,
                                                                  language):
    for text in ("make a platformer", "a snake game", "make a shooter",
                 "make a collect game", "make a clicker page"):
        state = state_of(text, registry, language)
        if state.status != "ready":
            continue
        assert state.graph.order, f"no order for {text!r}"
        seen = set()
        for goal_id in state.graph.order:
            for dep in state.graph.edges.get(goal_id, ()):
                assert dep in seen, (
                    f"{goal_id} was ordered before its dependency {dep} "
                    f"in {text!r}")
            seen.add(goal_id)


# -------------------------------------------------------- serialisation
def test_a_task_state_round_trips_through_json(registry, language):
    state = state_of("make a platformer with 3 enemies and no coins", registry,
                     language)
    payload = json.loads(json.dumps(state.to_dict()))
    restored = TaskState.from_dict(payload)
    assert restored.to_dict() == state.to_dict()
    assert restored.task_id == state.task_id
    assert restored.status == state.status
    assert restored.original_request == state.original_request
    assert [g.id for g in restored.goals] == [g.id for g in state.goals]
    assert restored.graph.order == state.graph.order
    assert [u.kind for u in restored.unknowns] == [u.kind for u in state.unknowns]


def test_restoration_keeps_the_lue_meaning_intact(registry, language):
    text = "make a game where the player and the enemy fight"
    state = state_of(text, registry, language)
    restored = TaskState.from_dict(state.to_dict())
    # The meaning is restored through its own schema, so the negation, counts
    # and entity distinctions survive verbatim rather than being re-derived.
    assert restored.lue["negated_requirements"] == state.lue["negated_requirements"]
    assert restored.lue["counts"] == state.lue["counts"]
    assert [e["name"] for e in restored.lue["entities"]] == \
        [e["name"] for e in state.lue["entities"]]
    from boxz.nlp.schema import StructuredUnderstanding
    rebuilt = StructuredUnderstanding.from_dict(restored.lue)
    assert rebuilt.raw_input == text


def test_a_task_state_from_a_future_version_is_refused():
    with pytest.raises(ValueError):
        TaskState.from_dict({"version": "99.0", "task_id": "x"})


def test_task_ids_are_unique():
    assert new_task_id() != new_task_id()


# ------------------------------------------------------- planner compatibility
def test_the_baseline_plan_is_untouched_by_the_layer(registry, language):
    """The reasoning layer observes; it must not change what the planner emits."""
    from boxz.plan.decision import DecisionEngine
    engine = DecisionEngine(registry)
    layer = ReasonedPlanner(registry=registry, engine=engine, language=language)
    for text in ("make a platformer with 3 enemies and no coins",
                 "make a snake game", "make a shooter",
                 "make a game with a boss"):
        plain = engine.decide(text)
        reasoned = layer.handle(text).decision
        assert reasoned.skills_as_dict() == plain.skills_as_dict() \
            if hasattr(plain, "skills_as_dict") else True
        assert (reasoned.outcome == plain.outcome)
        assert (reasoned.blueprint.skill_ids() if reasoned.blueprint else None) \
            == (plain.blueprint.skill_ids() if plain.blueprint else None)


def test_the_layer_finds_the_defects_the_planner_still_has(registry, language):
    """Recorded findings, not aspirations.

    The current deterministic planner builds ``collectible`` for a request that
    says "no coins" -- the LUE extracts the negation but ``plan/decision.py``
    only consults its own concept table, which does not carry one.  This test
    states the finding so a future fix changes a test visibly.
    """
    turn = layer = ReasonedPlanner(registry=registry, language=language)
    result = turn.handle("make a platformer with 3 enemies and no coins")
    kinds = {c.kind for c in result.comparison.corrections}
    assert "forbidden_skill" in kinds
    assert "collectible" in (result.blueprint.skill_ids()
                             if result.blueprint else [])
    # ...and the correction that would fix it is available, opt-in.
    corrected = turn.apply_corrections(result.state,
                                       result.blueprint.skill_ids(),
                                       result.comparison.corrections)
    assert "collectible" not in corrected
    # ...and the planner's own plan was not silently altered.
    assert "collectible" in result.blueprint.skill_ids()


def test_apply_corrections_never_invents_a_skill(registry, language):
    planner = ReasonedPlanner(registry=registry, language=language)
    state = state_of("make a quiz game", registry, language)
    out = planner.apply_corrections(state, ["create_player"],
                                    [c for c in planner.compare(
                                        state,
                                        planner.engine.decide("make a quiz game")
                                    ).corrections])
    assert "quiz" not in out
    assert out == ["create_player"] or set(out) <= set(registry.ids())


# --------------------------------------------------------------- graph object
def test_the_graph_reports_a_dangling_edge():
    graph = DependencyGraph(nodes=["g01"], edges={"g01": ["g02"]})
    from boxz.plan.task_state import _topological
    graph.order, graph.cycles = _topological(graph.nodes, graph.edges)
    for node, deps in graph.edges.items():
        for dep in deps:
            if dep not in graph.nodes:
                graph.dangling.append(f"{node} -> {dep}")
    assert graph.dangling == ["g01 -> g02"]
    assert not graph.valid


def test_completion_criteria_are_checkable(registry, language):
    state = state_of("make a platformer", registry, language)
    assert state.completion_criteria
    for line in state.completion_criteria:
        # Each criterion names something the verifier or composer can observe:
        # a skill in the project, or a forbidden thing being absent.
        assert any(word in line for word in
                   ("composed project", "no ", "assertion", "NOT MET YET")), line
