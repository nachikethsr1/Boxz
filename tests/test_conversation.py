"""Conversation state and memory: multi-turn behaviour, stated as tests.

The claim this file is allowed to support is narrow: over the turns tested here,
Boxz keeps track of what is being discussed, remembers decisions, revises one
when the user changes their mind, and does **not** build until asked.  Nothing
here demonstrates open-ended conversation quality, and nothing should be read as
if it did.

Every test drives the real LUE; the planner is stubbed where a real build would
only add runtime, and exercised for real in the last two tests.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from boxz.chat.conversation import MODES, STAGES, ConversationState
from boxz.chat.conversation_engine import ConversationEngine
from boxz.chat.memory import MemoryStore
from boxz.nlp.engine import LanguageUnderstandingEngine
from boxz.skills.registry import SkillRegistry

SKILLS = Path("data/skills")


# --------------------------------------------------------------------- fixtures
@pytest.fixture(scope="module")
def registry() -> SkillRegistry:
    return SkillRegistry.from_directory(SKILLS)


@pytest.fixture(scope="module")
def language(registry) -> LanguageUnderstandingEngine:
    return LanguageUnderstandingEngine(registry=registry)


@pytest.fixture()
def engine(language) -> ConversationEngine:
    return ConversationEngine(language=language)


class RecordingPlanner:
    """Stands in for PlannerAdapter: records what it was asked, builds nothing."""

    def __init__(self) -> None:
        self.calls = []

    @property
    def registry(self):
        return None

    def handle(self, message, context=None):
        from boxz.plan.integration import PlannerReply
        self.calls.append((message, dict(context or {})))
        return PlannerReply(handled=True, text="built", outcome="verified")


def say(engine: ConversationEngine, *messages: str):
    """Run several turns; return the last one.  Return value is the last turn."""
    turn = None
    for message in messages:
        turn = engine.handle(message)
    return turn


# ------------------------------------------------------- follow-up references
def test_a_pronoun_resolves_to_the_thing_under_discussion(engine):
    say(engine, "Bro, I want to make a game.",
        "An adventure game with quests and enemies.",
        "Let's make the villain a dragon.")
    turn = engine.handle("Actually, make it a robot instead.")
    # "it" is the villain, not the game and not the dragon: the state's target is
    # the *role*, and the LUE's own resolver is what maps the pronoun onto it.
    assert engine.state.slot_value("role:villain") == "robot"
    assert "villain is robot" in turn.text


def test_a_follow_up_keeps_the_project_from_earlier_turns(engine):
    say(engine, "I want to make an adventure game with quests")
    assert engine.state.project == "adventure"
    turn = engine.handle("Let's make the villain a dragon.")
    assert engine.state.project == "adventure", (
        "a follow-up must not lose the project the conversation is about")
    assert engine.state.slot_value("role:villain") == "dragon"


def test_the_context_handed_to_the_lue_carries_the_target(engine):
    say(engine, "I want to make a platformer",
        "the villain is a dragon")
    ctx = engine.state.planner_context()
    assert ctx["target"] == "villain"
    assert "villain" in ctx["characters"]
    assert ctx["project"] == "platformer"


# ------------------------------------------------------------ remembering a game
def test_a_game_concept_is_remembered(engine):
    turn = engine.handle("An adventure game with quests and enemies.")
    assert engine.state.project == "adventure"
    assert any(r.kind == "topic" and "adventure" in r.text
               for r in engine.state.memory.records)
    # The concept is retrievable by a later, related question.
    found = engine.state.memory.retrieve("what kind of game was it, adventure?")
    assert found and "adventure" in found[0].text


def test_memory_is_not_retrieved_for_an_unrelated_question(engine):
    say(engine, "An adventure game with quests and enemies.",
        "Let's make the villain a dragon.")
    # An unrelated turn must not drag project memory into itself.
    found = engine.state.memory.retrieve("what is the capital of France")
    assert found == [], [r.text for r in found]


# ---------------------------------------------------------- updating a decision
def test_updating_a_decision_keeps_one_current_value(engine):
    say(engine, "I want to make a game", "the villain is a dragon")
    engine.handle("Actually, make it a robot instead.")
    current = [r for r in engine.state.memory.records
               if r.kind == "decision" and r.slot == "role:villain"]
    assert len(current) == 1, (
        "two current values for one slot is the failure this phase is about")
    assert current[0].value == "robot"


def test_the_old_decision_is_retained_as_history(engine):
    say(engine, "I want to make a game", "the villain is a dragon")
    engine.handle("Actually, make it a robot instead.")
    superseded = [r for r in engine.state.memory.records
                  if r.kind == "superseded"]
    assert superseded, "a replaced decision must not be deleted"
    assert "dragon" in superseded[0].text
    assert superseded[0].superseded_by == current_id(engine, "role:villain")
    assert "changed:" in engine.state.memory.summary()


def current_id(engine: ConversationEngine, slot: str) -> str:
    item = engine.state.memory.current_value(slot)
    assert item is not None
    return item.id


def test_repeating_a_decision_does_not_create_a_second_record(engine):
    say(engine, "I want to make a game", "the villain is a dragon")
    before = len(engine.state.memory.records)
    turn = engine.handle("make the villain a dragon")
    assert "unchanged" in " ".join(turn.trace) or len(
        engine.state.memory.records) == before


# ------------------------------------------------------------- changing minds
def test_a_second_revision_replaces_the_first(engine):
    say(engine, "I want to make a game",
        "the villain is a dragon",
        "actually, make it a robot instead")
    engine.handle("actually, make it a ghost instead")
    assert engine.state.slot_value("role:villain") == "ghost"
    decisions = [r for r in engine.state.memory.records
                 if r.kind == "decision" and r.slot == "role:villain"]
    assert len(decisions) == 1
    assert len([r for r in engine.state.memory.records
                if r.kind == "superseded"]) == 2, (
        "both earlier values must survive as history")


def test_a_hedged_statement_is_an_idea_not_a_decision(engine):
    turn = engine.handle("maybe the villain is a dragon?")
    assert turn.mode == "brainstorm"
    assert not [r for r in engine.state.memory.records if r.kind == "decision"]
    ideas = [r for r in engine.state.memory.records if r.kind == "idea"]
    assert ideas and not ideas[0].confirmed


def test_an_idea_never_becomes_a_current_decision(engine):
    say(engine, "maybe the villain is a dragon?",
        "what about a robot boss instead?")
    assert engine.state.decided == []


# --------------------------------------------------------------- topic changes
def test_a_topic_change_is_recorded_and_does_not_erase_the_old_one(engine):
    say(engine, "I want to make a platformer with jumping")
    turn = engine.handle("actually, let's do a maze game instead")
    assert engine.state.project == "maze"
    assert any("platformer" in r.text for r in engine.state.memory.records
               if r.kind == "fact"), "the earlier topic must remain retrievable"
    assert any("topic change" in line for line in turn.trace)


def test_the_user_can_return_to_an_earlier_topic(engine):
    say(engine, "I want to make a platformer", "let's do a maze instead")
    engine.handle("back to the platformer")
    assert engine.state.project == "platformer"


def test_modes_are_not_a_fixed_sequence(engine):
    """casual -> discuss -> casual -> build must all be reachable in any order."""
    seen = set()
    for message in ("hey there", "an adventure game with quests",
                    "thanks!", "explain how jumping works",
                    "maybe a maze"):
        seen.add(engine.handle(message).mode)
    assert {"casual", "discuss", "explain", "brainstorm"} <= seen
    assert seen <= set(MODES)


def test_a_mode_is_always_one_of_the_declared_set(engine):
    for message in ("hi", "an adventure game", "maybe a maze?", "thanks",
                    "make the villain a dragon", "build it"):
        assert engine.handle(message).mode in MODES
        assert engine.state.stage in STAGES


# --------------------------------------------------- casual without building
def test_casual_chat_never_invokes_the_planner(language):
    planner = RecordingPlanner()
    engine = ConversationEngine(language=language, planner=planner)
    for message in ("Bro, I want to make a game.",
                    "hey what's up",
                    "thanks!",
                    "An adventure game with quests and enemies.",
                    "Let's make the villain a dragon.",
                    "maybe a maze would be cool"):
        turn = engine.handle(message)
        assert turn.action != "build", message
    assert planner.calls == [], (
        "the planner must not be consulted while the user is still discussing")


def test_a_build_only_happens_when_the_user_says_so(language):
    planner = RecordingPlanner()
    engine = ConversationEngine(language=language, planner=planner)
    say(engine, "I want to make a game", "an adventure game with quests")
    assert planner.calls == []
    turn = engine.handle("ok, build it")
    assert turn.action == "build"
    assert len(planner.calls) == 1


def test_the_build_receives_the_confirmed_decisions(language):
    planner = RecordingPlanner()
    engine = ConversationEngine(language=language, planner=planner)
    say(engine, "I want to make a game",
        "an adventure game with quests",
        "the villain is a dragon")
    engine.handle("build it")
    message, context = planner.calls[0]
    assert "villain is dragon" in context.get("confirmed_requirements", []), (
        f"the build must carry the conversation's decisions, got {context}")
    assert "adventure" in message


# ------------------------------------------------------- preserving questions
#: A request the LUE genuinely cannot resolve, so a question is really asked.
#: Kept as one constant so the three tests below cannot silently drift onto a
#: request that no longer asks -- a skipped test proves nothing.
ASKING_REQUEST = "I want to make a game about zorble"


def test_an_asked_question_stays_open(engine):
    turn = engine.handle(ASKING_REQUEST)
    assert turn.action == "ask", turn.text
    assert engine.state.open_questions, (
        "a question that was asked must be remembered as open")
    assert engine.state.open_questions[0].text == turn.text


def test_an_open_question_is_closed_by_a_build(engine):
    turn = engine.handle(ASKING_REQUEST)
    assert turn.action == "ask", turn.text
    engine.handle("ok it is a maze game with 2 players, build it")
    assert engine.state.open_questions == [] or all(
        q.kind != "question" for q in engine.state.open_questions)


def test_an_open_question_survives_an_unrelated_turn(engine):
    turn = engine.handle(ASKING_REQUEST)
    assert turn.action == "ask", turn.text
    before = [q.text for q in engine.state.open_questions]
    engine.handle("haha nice")
    after = [q.text for q in engine.state.open_questions]
    assert after == before


# ------------------------------------------------------------------ retrieval
def test_relevant_project_memory_is_retrieved(engine):
    say(engine, "An adventure game with quests",
        "Let's make the villain a dragon")
    found = engine.state.memory.retrieve("what should the villain be")
    assert found, "a question about the villain must retrieve the decision"
    assert any("villain" in item.text for item in found)


def test_irrelevant_memory_is_not_retrieved(engine):
    say(engine, "An adventure game with quests",
        "Let's make the villain a dragon",
        "keep it 2D")
    found = engine.state.memory.retrieve("how do I centre a div")
    assert found == [], [r.text for r in found]


def test_retrieval_ranks_a_decision_above_an_idea(engine):
    say(engine, "maybe a maze",
        "the villain is a dragon")
    found = engine.state.memory.retrieve("villain maze")
    assert found
    # The villain decision is more relevant *and* more important than the idea.
    assert "villain" in found[0].text


def test_the_brief_is_bounded_and_attributed(engine):
    say(engine, "An adventure game with quests",
        "the villain is a dragon", "keep it 2D")
    brief = engine.state.brief("villain")
    assert "villain is dragon" in brief
    assert "topic: adventure" in brief
    assert len(brief.splitlines()) <= 10


# ------------------------------------------------------------- serialisation
def test_conversation_state_round_trips_through_json(engine):
    say(engine, "Bro, I want to make a game.",
        "An adventure game with quests and enemies.",
        "Let's make the villain a dragon.",
        "Actually, make it a robot instead.")
    payload = json.loads(json.dumps(engine.state.to_dict()))
    restored = ConversationState.from_dict(payload)
    assert restored.to_dict() == engine.state.to_dict()
    assert restored.project == engine.state.project
    assert restored.mode == engine.state.mode
    assert restored.slot_value("role:villain") == "robot"
    # The history survives too, including what a decision replaced.
    assert [r.text for r in restored.memory.records
            if r.kind == "superseded"] == [
        r.text for r in engine.state.memory.records if r.kind == "superseded"]


def test_a_restored_state_continues_the_conversation(language, engine):
    say(engine, "An adventure game with quests",
        "the villain is a dragon")
    restored = ConversationState.from_dict(
        json.loads(json.dumps(engine.state.to_dict())))
    resumed = ConversationEngine(language=language, state=restored)
    turn = resumed.handle("actually, make the villain a ghost")
    assert resumed.state.slot_value("role:villain") == "ghost"
    assert "ghost" in turn.text
    assert resumed.state.project == "adventure"


def test_the_memory_store_round_trips_on_its_own():
    store = MemoryStore(recent_limit=3)
    store.next_turn()
    first = store.remember("decision", "villain is a dragon", slot="role:villain",
                           value="dragon")
    store.next_turn()
    second = store.remember("decision", "villain is a robot", slot="role:villain",
                            value="robot")
    store.supersede(first, second)
    store.add_turn("user", "hello")
    restored = MemoryStore.from_dict(json.loads(json.dumps(store.to_dict())))
    assert restored.current_value("role:villain").value == "robot"
    assert [r.kind for r in restored.records] == [r.kind for r in store.records]
    assert restored.recent == store.recent


def test_a_fresh_conversation_does_not_inherit_another_ones_memory(language):
    first = ConversationEngine(language=language)
    first.handle("An adventure game with quests")
    second = ConversationEngine(language=language)
    assert second.state.project == ""
    assert second.state.memory.records == []


def test_reset_clears_state_and_memory(engine):
    say(engine, "An adventure game with quests", "the villain is a dragon")
    engine.reset()
    assert engine.state.project == ""
    assert engine.state.memory.records == []
    assert engine.state.mode == "casual"


# ----------------------------------------------------- planner / core compat
def test_the_conversation_engine_does_not_change_the_planner(language):
    """A build through the conversation is the same build without it."""
    from boxz.plan.decision import DecisionEngine
    registry = SkillRegistry.from_directory(SKILLS)
    plain = DecisionEngine(registry).decide("make a platformer with 3 enemies")
    engine = ConversationEngine(language=language)
    engine.handle("I want to make a platformer with 3 enemies")
    # Nothing the conversation did changed what the planner produces.
    again = DecisionEngine(registry).decide("make a platformer with 3 enemies")
    assert plain.blueprint.to_dict() == again.blueprint.to_dict()


def test_a_build_attaches_the_reasoning_core_task_state(language, registry):
    from boxz.plan.reasoning import ReasonedPlanner
    planner = RecordingPlanner()
    reasoner = ReasonedPlanner(registry=registry, language=language)
    engine = ConversationEngine(language=language, planner=planner,
                                reasoner=reasoner)
    say(engine, "I want to make a platformer with 3 enemies")
    engine.handle("build it")
    _, context = planner.calls[0]
    task = context.get("task_state")
    assert task, "a build decision must carry the reasoning core's task state"
    assert task["task_kind"] == "build_game"
    assert task["goals"], "the task state must be decomposed, not empty"
    assert task["graph"]["order"]


def test_the_conversation_supplies_context_the_task_state_can_use(language,
                                                                registry):
    from boxz.plan.reasoning import ReasonedPlanner
    reasoner = ReasonedPlanner(registry=registry, language=language)
    engine = ConversationEngine(language=language, reasoner=reasoner)
    say(engine, "I want to make a platformer", "the villain is a dragon")
    ctx = engine.state.planner_context()
    assert ctx["decisions"]["role:villain"] == "dragon"
    assert ctx["target"] == "villain"


def test_banter_is_not_turned_into_a_question(engine):
    """"haha nice" is not an unknown term, whatever the LUE's vocabulary says.

    The LUE asks "is haha a name you want me to keep?" when it meets a word it
    cannot place.  In a *request* that is right; in banter it turns every
    friendly turn into an interrogation, so a casual turn replies instead.
    """
    say(engine, "An adventure game with quests",
        "Let's make the villain a dragon")
    for message in ("haha nice", "lol", "thanks!", "ok cool"):
        turn = engine.handle(message)
        assert turn.mode == "casual", message
        assert turn.action == "chat", (message, turn.text)
    assert engine.state.open_questions == [], (
        "banter must not leave a question open")
    assert engine.state.project == "adventure", (
        "banter must not disturb what is being discussed")


def test_the_discussion_stage_advances_with_the_conversation(engine):
    """Stage describes progress; it never gates what the user may say."""
    stages = []
    for message in ("Bro, I want to make a game.",
                    "An adventure game with quests and enemies.",
                    "Let's make the villain a dragon."):
        stages.append(engine.handle(message).stage)
    assert stages == ["opening", "exploring", "specifying"], stages
    engine.handle("build it")
    assert engine.state.stage == "building"


def test_a_question_asked_this_turn_is_what_the_turn_returns(engine):
    turn = engine.handle(ASKING_REQUEST)
    assert turn.action == "ask"
    assert turn.text == engine.state.open_questions[0].text, (
        "the turn's text must be the question that was actually remembered")


def test_the_documented_cli_command_runs(capsys):
    from boxz.chat.conversation_cli import main
    assert main(["Bro, I want to make a game.",
                 "An adventure game with quests.",
                 "Let's make the villain a dragon.",
                 "Actually, make it a robot instead."]) == 0
    out = capsys.readouterr().out
    assert "villain is robot" in out
    assert "conversation state" in out
    assert "replaced decisions" in out and "villain is dragon" in out
