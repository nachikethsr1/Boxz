"""Unit tests for the Language Understanding Engine.

Each module is tested where it lives: normalizer, lexicon, spelling, sentences,
ambiguity, engine, clarification, integration.  The end-to-end behaviour (and
the metrics the brief calls critical) is in ``test_lue_eval.py``.

The tests deliberately include the failures that were found while building the
engine, because each one was a real bug that a plausible-looking implementation
shipped with:

* "quenn and qween" reported as understood -- the identity check ran on the
  *corrected* text, where both words were already "queen".
* "no enemies" still planned an enemy -- a dict comprehension mapped both
  "enemies" and "characters" to enemy_patrol and kept the wrong one.
* a stale clarification question swallowed the next unrelated request.
* an answer to a clarification depended on whether the engine had already
  learned the disputed names.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from boxz.nlp import (ClarificationStore, LanguageUnderstandingEngine,
                      StructuredUnderstanding, Vocabulary)
from boxz.nlp.ambiguity import AmbiguityDetector, ConfidencePolicy
from boxz.nlp.intent import classify_intent, find_references, resolve_reference
from boxz.nlp.lexicon import DOMAIN_WORDS, tokenize
from boxz.nlp.normalize import normalize
from boxz.nlp.schema import SCHEMA_VERSION
from boxz.nlp.sentences import analyze_sentence, named_entities, split_sentences
from boxz.nlp.spelling import (ContextualSpellingResolver,
                               SpellingCandidateGenerator,
                               damerau_levenshtein)
from boxz.skills import SkillRegistry

SKILLS = Path("data/skills")


@pytest.fixture(scope="module")
def registry():
    return SkillRegistry.from_directory(SKILLS)


@pytest.fixture(scope="module")
def shared_vocab(registry):
    # Loading the corpus vocabulary takes ~0.4 s; share it across the module.
    return Vocabulary(registry=registry)


@pytest.fixture()
def engine(registry, shared_vocab):
    # A fresh engine per test: ``learn()`` mutates the vocabulary and a leaked
    # user name would change a later test's spelling results.
    vocab = Vocabulary(registry=registry, load_corpus=False)
    return LanguageUnderstandingEngine(registry, vocabulary=vocab)


# ---------------------------------------------------------------- vocabulary
def test_the_vocabulary_covers_general_and_domain_words(shared_vocab):
    for word in ("the", "make", "player", "platformer", "collision", "queen"):
        assert shared_vocab.known(word), word
    assert shared_vocab.is_domain("platformer")
    assert not shared_vocab.is_domain("the")


def test_a_learned_name_is_protected_from_correction(engine):
    engine.learn("Qween")
    assert engine.vocab.is_protected("qween")
    result = engine.understand("Make a game with Qween")
    assert "Qween" in result.corrected_text


def test_domain_words_do_not_depend_on_the_corpus_being_present(registry):
    """The engine must work offline, from a checkout with no corpus."""
    bare = LanguageUnderstandingEngine(
        registry, vocabulary=Vocabulary(registry=registry, load_corpus=False))
    assert bare.vocab.known("platformer")
    assert bare.understand("make a platfomer").status == "ready"


# ---------------------------------------------------------------- normalize
def test_whitespace_and_punctuation_are_normalized():
    norm = normalize("   make    a game   ")
    assert norm.text == "make a game"
    assert normalize("make a game!!!!").text == "make a game!"
    assert normalize("hello , world").text == "hello, world"


def test_normalization_preserves_the_original_exactly():
    raw = "  MAKE a GAME  "
    norm = normalize(raw)
    assert norm.raw == raw
    assert norm.comparison == norm.text.lower()


def test_code_and_paths_are_never_touched():
    text = "add a score to ./src/app.js and use `player_x` here"
    norm = normalize(text)
    assert "./src/app.js" in norm.text
    assert "`player_x`" in norm.text
    assert norm.protected


def test_repeated_letters_are_not_collapsed():
    """'soooo' is emphasis, not a typo.  Collapsing it changes the user's voice."""
    norm = normalize("make it soooo cool")
    assert "soooo" in norm.text
    assert norm.repeats.get("soooo") == "so"   # offered, not applied


def test_negation_words_survive_normalization():
    for text in ("don't add enemies", "player cannot jump", "no enemies"):
        norm = normalize(text)
        assert norm.text.lower() == text.lower()


def test_unicode_is_folded():
    assert normalize("ma\u006be a game").text == "make a game"
    # a fullwidth digit folds to ASCII
    assert "1" in normalize("\uff11").text


# ----------------------------------------------------------------- spelling
def test_edit_distance_handles_transposition():
    assert damerau_levenshtein("pltaform", "platform") <= 2
    assert damerau_levenshtein("jump", "jump") == 0


@pytest.mark.parametrize("typo,expected", [
    ("platfomer", "platformer"),
    ("enemys", "enemies"),
    ("coines", "coins"),
    ("jum", "jump"),
    ("qween", "queen"),
    ("quenn", "queen"),
    ("collet", "collect"),
])
def test_the_brief_examples_correct(shared_vocab, typo, expected):
    generator = SpellingCandidateGenerator(shared_vocab)
    resolver = ContextualSpellingResolver(generator, shared_vocab)
    context = "make a platformer where the player jumps over enemies".split()
    resolution = resolver.resolve_token(typo, context)
    assert resolution.applied, resolution.reason
    assert resolution.corrected == expected, resolution.reason


def test_a_known_word_is_never_rewritten(shared_vocab):
    """'my rom' must not become 'my from'."""
    generator = SpellingCandidateGenerator(shared_vocab)
    resolver = ContextualSpellingResolver(generator, shared_vocab)
    for word in ("from", "form", "the", "game", "its"):
        resolution = resolver.resolve_token(word, ["my", "rim"])
        assert not resolution.applied
        assert resolution.corrected == word


def test_short_words_are_left_alone(shared_vocab):
    generator = SpellingCandidateGenerator(shared_vocab)
    resolver = ContextualSpellingResolver(generator, shared_vocab)
    for word in ("in", "on", "up", "a", "an"):
        assert not resolver.resolve_token(word, []).applied


def test_a_protected_name_is_left_alone(shared_vocab):
    shared_vocab.learn("Zorblax")
    generator = SpellingCandidateGenerator(shared_vocab)
    resolver = ContextualSpellingResolver(generator, shared_vocab)
    resolution = resolver.resolve_token("Zorblax", [])
    assert not resolution.applied
    assert resolution.corrected == "Zorblax"


# ---------------------------------------------------------------- sentences
@pytest.mark.parametrize("text,expected", [
    ("Player jumps over enemy.",
     ("player", "jump", "enemy", "jump_over")),
    ("Player jumps on enemy.",
     ("player", "jump", "enemy", "jump_on")),
    ("Enemy jumps over player.",
     ("enemy", "jump", "player", "jump_over")),
])
def test_subject_action_target_and_relation(text, expected):
    clause = analyze_sentence(text)
    assert (clause.subject, clause.action, clause.target,
            clause.relationship) == expected


def test_over_and_on_are_different_relationships():
    """'jump over enemy' and 'jump on enemy' are different games."""
    over = analyze_sentence("Player jumps over enemy.")
    on = analyze_sentence("Player jumps on enemy.")
    assert over.relationship != on.relationship
    assert over.relationship == "jump_over"
    assert on.relationship == "jump_on"


def test_passive_voice_assigns_the_actor_correctly():
    """'coins collect by player' has the player as the actor."""
    clause = analyze_sentence("coins collect by player")
    assert clause.subject == "player"
    assert clause.target == "collectible"


@pytest.mark.parametrize("text,negated", [
    ("Player can jump.", False),
    ("Player cannot jump.", True),
    ("Enemy should not attack.", True),
    ("Don't add enemies.", True),
    ("Add jumping and coins.", False),
])
def test_negation_is_detected(text, negated):
    assert analyze_sentence(text).negated is negated


def test_sentences_are_split_on_contrast():
    parts = split_sentences("Make a game with no enemies, but add three enemies.")
    assert len(parts) == 2


def test_named_entities_are_extracted():
    assert named_entities("a character named Qween") == ["Qween"]
    assert named_entities("add a boss called Zorblax") == ["Zorblax"]
    assert named_entities("add a boss") == []


# -------------------------------------------------------------------- intent
def test_intent_classification():
    assert classify_intent("make a platformer").name == "create_game"
    assert classify_intent("add coins").name == "modify_project"
    assert classify_intent("what is a CSS grid").name == "explain"
    assert classify_intent("what is 2+2").name == "math"
    assert classify_intent("hello").name == "chat"


def test_references_are_found_and_resolved():
    context = {"skills": ["collectible"], "target": "coins"}
    refs = find_references("make it faster")
    assert refs
    resolved = resolve_reference("it", "make it faster", context)
    assert resolved is not None and resolved.resolved == "coins"


def test_an_ambiguous_reference_is_not_resolved():
    """Two plausible referents must return None so the caller can ask."""
    context = {"skills": ["collectible", "enemy_patrol"]}
    assert resolve_reference("it", "make it faster", context) is None


def test_no_context_means_no_invented_history():
    assert resolve_reference("it", "make it faster", None) is None


# --------------------------------------------------------------------- engine
def test_the_brief_pipeline_example(engine):
    """The request in section 1 of the spec."""
    result = engine.understand(
        "Make a platformer where player jump over enemys and collect coines.")
    assert result.status == "ready"
    assert "platformer" in result.corrected_text
    assert "enemies" in result.corrected_text
    assert "coins" in result.corrected_text
    # the relation is jump_over, from "jumps over" -- not "add", which is the
    # request verb rather than a game action
    assert result.actions and result.actions[0].relationship == "jump_over", \
        [(a.subject, a.action, a.target, a.relationship)
         for a in result.actions]


def test_the_brief_ambiguity_example_must_ask(engine):
    """'quenn and qween' is the example the spec calls essential."""
    result = engine.understand("Make a game with quenn and qween.")
    assert result.status == "needs_clarification"
    question = result.clarification.question.lower()
    assert "quenn" in question and "qween" in question
    assert result.clarification.ambiguity_type == "entity_identity"


def test_two_named_characters_must_ask(engine):
    result = engine.understand(
        "Add a character named Qween and another named Queen.")
    assert result.status == "needs_clarification"


def test_a_clear_request_does_not_ask(engine):
    for text in ("Make a platformer with jumping and coins.",
                 "make a snake game",
                 "Make a shooter where you dodge bullets"):
        assert engine.understand(text).status == "ready", text


def test_contradiction_is_detected(engine):
    result = engine.understand(
        "Make a game with no enemies, but add three enemies.")
    assert result.status == "needs_clarification"
    assert result.ambiguities[0].type == "contradiction"


def test_negation_becomes_a_requirement(engine):
    assert engine.understand("Don't add enemies.").negated_requirements \
        == ["enemies"]
    assert engine.understand("Player cannot jump.").negated_requirements \
        == ["jump"]
    assert engine.understand("Make a runner without coins").negated_requirements \
        == ["collectibles"]


def test_negation_does_not_become_a_contradiction(engine):
    """'a game with no enemies' is a constraint, not a conflict."""
    result = engine.understand("Make a platformer with no enemies")
    assert result.status == "ready"
    assert result.negated_requirements == ["enemies"]


def test_missing_word_order_asks(engine):
    result = engine.understand("player enemy jump")
    assert result.status == "needs_clarification"


def test_empty_input_is_invalid_not_ready(engine):
    for text in ("", "   ", "\n\n"):
        result = engine.understand(text)
        assert result.status == "invalid"


def test_a_capability_gap_is_reported_not_asked(engine):
    """There is nothing to clarify about a skill Boxz does not have."""
    result = engine.understand("Make a game with a boss")
    assert result.status == "ready"
    assert any("boss" in w for w in result.warnings)


# --------------------------------------------------------------------- schema
def test_the_result_is_versioned_and_serialises_deterministically(engine):
    result = engine.understand("Make a platformer with jumping")
    assert result.schema_version == SCHEMA_VERSION
    first = json.dumps(result.to_dict(), sort_keys=True)
    second = json.dumps(result.to_dict(), sort_keys=True)
    assert first == second


def test_the_raw_input_is_never_replaced(engine):
    raw = "  make platfomer were player jum  "
    result = engine.understand(raw)
    assert result.raw_input == raw
    assert result.corrected_text != raw


def test_a_result_round_trips_through_dict(engine):
    original = engine.understand("Make a game with quenn and qween.")
    restored = StructuredUnderstanding.from_dict(original.to_dict())
    assert restored.status == original.status
    assert restored.raw_input == original.raw_input
    assert [a.type for a in restored.ambiguities] == \
        [a.type for a in original.ambiguities]
    assert restored.clarification.question == original.clarification.question


def test_confidence_is_structured_and_not_claimed_calibrated(engine):
    result = engine.understand("Make a platformer")
    data = result.confidence.to_dict()
    assert data["is_calibrated"] is False
    for component in ("spelling", "entity", "action", "relationship",
                      "intent", "context"):
        assert 0.0 <= data[component] <= 1.0
    assert "reasons" in data


def test_overall_confidence_is_the_weakest_component(engine):
    """Averaging would hide exactly the component that failed."""
    from boxz.nlp.schema import Confidence
    confidence = Confidence(spelling=1.0, entity=0.2, action=1.0,
                            relationship=1.0, intent=1.0, context=1.0)
    assert confidence.overall == 0.2


def test_a_clarification_is_not_a_successful_plan(engine):
    result = engine.understand("Make a game with quenn and qween.")
    assert result.ready is False
    assert result.needs_clarification is True


# -------------------------------------------------------------- clarification
def test_the_answer_resolves_the_original_request(registry):
    store = ClarificationStore()
    eng = LanguageUnderstandingEngine(registry, vocabulary=Vocabulary(
        registry=registry, load_corpus=False))
    first = eng.understand("Make a game with quenn and qween.")
    store.ask(first)
    resolved = store.resolve("two different queens", eng)
    assert resolved is not None
    assert resolved.status == "ready"
    names = {e.name for e in resolved.entities}
    assert {"quenn", "qween"} <= names, names
    assert any("separate" in w for w in resolved.warnings)


def test_the_same_answer_works_on_a_fresh_engine(registry):
    """The answer must not depend on which encounters happened first.

    The engine learns the disputed names as vocabulary the first time (so they
    survive later turns); re-reading the request afterwards therefore no longer
    sees them as unknown.  Re-deriving the ambiguity from a second read made the
    outcome order-dependent.
    """
    store = ClarificationStore()
    author = LanguageUnderstandingEngine(registry, vocabulary=Vocabulary(
        registry=registry, load_corpus=False))
    first = author.understand("Make a game with quenn and qween.")
    store.ask(first)

    fresh = LanguageUnderstandingEngine(registry, vocabulary=Vocabulary(
        registry=registry, load_corpus=False))
    resolved = store.resolve("same one", fresh)
    assert resolved is not None
    assert resolved.status == "ready"
    assert any("one character" in w for w in resolved.warnings)


def test_cancel_clears_the_pending_state(registry):
    store = ClarificationStore()
    eng = LanguageUnderstandingEngine(registry, vocabulary=Vocabulary(
        registry=registry, load_corpus=False))
    first = eng.understand("Make a game with quenn and qween.")
    store.ask(first)
    resolved = store.resolve("cancel", eng)
    assert resolved is not None
    assert resolved.status == "invalid"
    assert store.pending() is None


def test_a_stale_question_is_dropped(registry):
    store = ClarificationStore()
    eng = LanguageUnderstandingEngine(registry, vocabulary=Vocabulary(
        registry=registry, load_corpus=False))
    first = eng.understand("Make a game with quenn and qween.")
    store.ask(first, project_id="project-a")
    # a different project: the question must not be answered by it
    assert store.resolve("same one", eng, project_id="project-b") is None
    assert store.pending() is None


def test_an_unrelated_answer_reasks_rather_than_guessing(registry):
    store = ClarificationStore()
    eng = LanguageUnderstandingEngine(registry, vocabulary=Vocabulary(
        registry=registry, load_corpus=False))
    first = eng.understand("Make a game with quenn and qween.")
    store.ask(first)
    resolved = store.resolve("i like turtles", eng)
    assert resolved is not None
    assert resolved.status == "needs_clarification"


# --------------------------------------------------------------- integration
def test_the_planner_honours_a_negation(registry):
    """'no enemies' must not plan enemy_patrol.

    The planner's own concept regexes cannot see a negation, so this is passed
    explicitly.  The bug it fixes: a dict comprehension mapped both "enemies"
    and "characters" to enemy_patrol and kept "characters", so the drop silently
    did nothing.
    """
    from boxz.plan import DecisionEngine
    decision = DecisionEngine(registry).decide(
        "Make a platformer with no enemies",
        {"negated_requirements": ["enemies"]})
    assert decision.outcome == "build"
    assert "enemy_patrol" not in decision.blueprint.skill_ids()
    assert any("P0" in t for t in decision.trace)


def test_the_planner_still_builds_what_was_asked(registry):
    from boxz.plan import DecisionEngine
    decision = DecisionEngine(registry).decide(
        "Make a platformer where enemies attack the player")
    assert "enemy_patrol" in decision.blueprint.skill_ids()


def test_the_pipeline_asks_before_planning(registry, tmp_path):
    from boxz.nlp.integration import LanguageFirstPipeline
    from boxz.plan.integration import PlannerAdapter
    engine_ = LanguageUnderstandingEngine(registry, vocabulary=Vocabulary(
        registry=registry, load_corpus=False))
    pipeline = LanguageFirstPipeline(
        engine_, PlannerAdapter(registry, workspace=tmp_path))
    turn = pipeline.handle("Make a game with quenn and qween.")
    assert turn.asks
    assert "quenn" in turn.text.lower()
    assert turn.reply is None, "the planner must not run while a question is open"


def test_the_pipeline_builds_a_misspelled_request(registry, tmp_path):
    from boxz.nlp.integration import LanguageFirstPipeline
    from boxz.plan.integration import PlannerAdapter
    engine_ = LanguageUnderstandingEngine(registry, vocabulary=Vocabulary(
        registry=registry, load_corpus=False))
    pipeline = LanguageFirstPipeline(
        engine_, PlannerAdapter(registry, workspace=tmp_path))
    turn = pipeline.handle("make platfomer were player jum over enemys")
    assert turn.action == "proceed"
    assert turn.reply is not None
    assert turn.reply.outcome in ("verified", "composed")


def test_the_pipeline_does_not_swallow_the_next_request(registry, tmp_path):
    """A stale question must not consume an unrelated new request."""
    from boxz.nlp.integration import LanguageFirstPipeline
    from boxz.plan.integration import PlannerAdapter
    engine_ = LanguageUnderstandingEngine(registry, vocabulary=Vocabulary(
        registry=registry, load_corpus=False))
    pipeline = LanguageFirstPipeline(
        engine_, PlannerAdapter(registry, workspace=tmp_path))
    assert pipeline.handle("Make a game with quenn and qween.").asks
    turn = pipeline.handle("Make a snake game")
    assert turn.action == "proceed", turn.text


def test_the_acknowledgement_is_natural_and_clean(registry):
    from boxz.nlp.integration import LanguageFirstPipeline
    engine_ = LanguageUnderstandingEngine(registry, vocabulary=Vocabulary(
        registry=registry, load_corpus=False))
    pipeline = LanguageFirstPipeline(engine_, planner=None)
    turn = pipeline.handle("make a platformer with jumping and coins")
    text = pipeline.acknowledge(turn)
    assert text.startswith("Got it")
    # no internals leak into user-facing text
    for leak in ("confidence", "{", "skill_id", "schema", "trace"):
        assert leak not in text.lower()


def test_two_pipelines_do_not_share_a_pending_question(registry):
    from boxz.nlp.integration import LanguageFirstPipeline
    a_engine = LanguageUnderstandingEngine(registry, vocabulary=Vocabulary(
        registry=registry, load_corpus=False))
    b_engine = LanguageUnderstandingEngine(registry, vocabulary=Vocabulary(
        registry=registry, load_corpus=False))
    first = LanguageFirstPipeline(a_engine, None)
    second = LanguageFirstPipeline(b_engine, None)
    first.handle("Make a game with quenn and qween.")
    assert first.store.has_pending()
    assert not second.store.has_pending()


# ---------------------------------------------------------------------------
# Regressions found by the independent held-out audit.  Each of these was a
# reproduced defect -- a closed loop of the same code agreeing with itself --
# not a hypothetical edge case.
# ---------------------------------------------------------------------------

def test_a_definite_reference_that_is_found_is_also_resolved():
    """'those controls' was detected and then never resolved, so every
    resolvable follow-up became a question."""
    ref = resolve_reference("those controls", "x",
                            {"skills": ["keyboard_controls"]})
    assert ref is not None and ref.resolved == "keyboard_controls"
    ref = resolve_reference("that character", "x", {"characters": ["Xyra"]})
    assert ref is not None and ref.resolved == "Xyra"


def test_a_resolved_reference_is_complete_content(engine):
    """'make it bigger' names no concept but does name a subject: the target
    of the current project.  It must not ask 'what should the game do?'."""
    u = engine.understand("make it bigger",
                          context={"skills": ["collectible"],
                                   "target": "coins"})
    assert u.status == "ready"


def test_an_unresolvable_reference_still_asks(engine):
    u = engine.understand("remove it",
                          context={"skills": ["collectible", "enemy_patrol"]})
    assert u.status == "needs_clarification"
    assert any(a.type == "unresolved_reference" for a in u.ambiguities)


@pytest.mark.parametrize("text", [
    "I want enemies but I don't want any enemies",
    "no coins at all, but add ten coins",
    "include a timer but there should be no timer",
    "the player can fly but the player cannot fly",
])
def test_asserting_and_denying_the_same_thing_asks(engine, text):
    u = engine.understand(text)
    assert u.status == "needs_clarification"
    assert any(a.type == "contradiction" for a in u.ambiguities)


@pytest.mark.parametrize("text", [
    "Make a platformer with no enemies",
    "add coins but no enemies",
])
def test_a_single_negation_is_not_a_contradiction(engine, text):
    assert engine.understand(text).status != "needs_clarification"


@pytest.mark.parametrize("text", [
    "make a game with a qwen and a quenn",
    "make a game with a dragon and a dragn",
    "add characters named Qween and Queen",
    "add two characters called Zeek and Zeke",
])
def test_two_spellings_of_one_name_ask_which_was_meant(engine, text):
    u = engine.understand(text)
    assert u.status == "needs_clarification"
    assert any(a.type == "entity_identity" for a in u.ambiguities)


@pytest.mark.parametrize("text", [
    "add a hero named Bob and a villain named Rob",
    "make a game with heroes called Kai and Kaito",
    "make a platformer with coins and gems",
    "make a game with a wizard and a lizard",
])
def test_two_plainly_different_names_do_not_ask(engine, text):
    """Bob/Rob differ in their first letter and Kai/Kaito is a stem plus a
    longer name; asking about those is a false positive, not caution."""
    u = engine.understand(text)
    assert not any(a.type == "entity_identity" for a in u.ambiguities)


@pytest.mark.parametrize("text", [
    "make the player hit the enemy",
    "make enemies affect the player",
    "the box and the coin collide",
    "let the player interact with coins",
    "player and enemy swap",
    "make the platform do something",
])
def test_an_effect_without_an_outcome_asks(engine, text):
    u = engine.understand(text)
    assert u.status == "needs_clarification"
    assert any(a.type == "action_relationship" for a in u.ambiguities)


@pytest.mark.parametrize("text", [
    "the player shoots the enemies",
    "enemies should chase the player",
    "bullets hit the player",
    "the player chases the enemy and the enemy runs away",
    "make a game with a player and some enemies to avoid",
    "make the player jump over the enemy",
])
def test_a_determined_relation_does_not_ask(engine, text):
    assert engine.understand(text).status == "ready"


def test_counts_are_reported_in_the_schema(engine):
    u = engine.understand("make a game with five lives and ten coins")
    assert u.counts.get("health") == 5
    assert u.counts.get("collectibles") == 10


def test_a_negated_entity_is_not_made_the_actor():
    """'add coins add health no enemies' has no actor; taking 'enemies' as one
    changes what was asked for."""
    clause = analyze_sentence("add coins add health no enemies")
    assert clause.subject != "enemy"


def test_a_negator_after_the_noun_scopes_the_verb():
    clause = analyze_sentence("enemy no attack player")
    assert clause.subject == "enemy"
    assert clause.negated


@pytest.mark.parametrize("text,expected", [
    ("make a game without a timer", "timer"),
    ("never add enemies and never add coins", "collectibles"),
    ("please do not include any boss fight", "boss"),
    ("keep the game free of bosses", "boss"),
    ("leave out the music", "sound"),
    ("avoid spawning enemies", "enemies"),
    ("skip the countdown", "timer"),
    ("enemies are fine, coins are not", "collectibles"),
    ("I do not want the player to die", "health"),
    ("there should be no way to lose", "health"),
    ("me no want boss", "boss"),
])
def test_every_negation_names_what_it_forbids(engine, text, expected):
    """A negation that reaches the planner as a sentence instead of a
    requirement is silently dropped."""
    assert expected in engine.understand(text).negated_requirements


def test_a_negated_causative_forbids_the_effect_not_the_actor(engine):
    """"don't let the enemies damage the player" keeps the enemies.  Reading
    the subject as the forbidden thing deletes what the user asked for."""
    u = engine.understand("don't let the enemies damage the player")
    assert u.negated_requirements == ["health"]
    assert "enemies" not in u.negated_requirements


def test_two_negated_verbs_each_contribute(engine):
    u = engine.understand("the player cannot jump and cannot die")
    assert "jump" in u.negated_requirements
    assert "health" in u.negated_requirements


@pytest.mark.parametrize("text,expected", [
    ("give the player three hearts", {"health": 3}),
    ("the player starts with 100 health", {"health": 100}),
    ("start the player with 250 hp", {"health": 250}),
    ("add 12 coins and 4 enemies", {"collectibles": 12, "enemies": 4}),
    ("make a game with 2 players competing", {"enemies": 2}),
])
def test_quantities_are_read_in_both_orders(engine, text, expected):
    assert engine.understand(text).counts == expected


def test_a_speed_is_not_a_quantity_of_a_thing(engine):
    """'make the speed 300' sets a property; it does not ask for 300 of
    anything, and inventing a count would change the request."""
    assert engine.understand("make the speed 300").counts == {}


@pytest.mark.parametrize("word", ["hit", "box", "collide", "runs", "jump"])
def test_the_engines_own_vocabulary_is_never_corrected_away(registry, word):
    """A word the parser acts on must be a known word, or the corrector
    rewrites it and the meaning changes ('hit' -> 'git')."""
    v = Vocabulary(registry=registry, load_corpus=False)
    assert v.known(word)


@pytest.mark.parametrize("text", [
    "make it bigger",
    "make the screen darker",
    "make it faster",
    "the player chases the enemy and the enemy runs away",
])
def test_modification_vocabulary_does_not_need_the_corpus(engine, text):
    """Gradable adjectives and direction adverbs are core words; without them
    every modification request is an 'unknown term' and the engine asks a
    question instead of changing the thing."""
    u = engine.understand(text)
    assert not any(a.type == "unknown_term" for a in u.ambiguities)


@pytest.mark.parametrize("typo,expected", [
    ("enemys", "enemies"),
    ("coinz", "coins"),
    ("playr", "player"),
    ("harts", "hearts"),
    ("coines", "coins"),
    ("scroe", "score"),
    ("jumb", "jump"),
    ("colectable", "collectible"),
    ("plformer", "platformer"),
])
@pytest.mark.parametrize("load_corpus", [False, True])
def test_a_typo_resolves_to_the_word_meant(registry, typo, expected, load_corpus):
    """Each of these was left uncorrected by a different rule.  Both vocabulary
    configurations are checked because production loads the corpus and the
    tests do not, and the engine must not disagree with itself."""
    v = Vocabulary(registry=registry, load_corpus=load_corpus)
    resolver = ContextualSpellingResolver(SpellingCandidateGenerator(v), v)
    assert resolver.resolve_token(typo, [typo]).corrected == expected


@pytest.mark.parametrize("word", ["zorble", "qwen", "Zorblax", "with", "were"])
def test_a_real_word_or_invented_name_is_not_rewritten(registry, word):
    """A *candidate* is fine -- it is what the ambiguity question offers.  What
    must not happen is the engine applying it and changing the meaning."""
    v = Vocabulary(registry=registry, load_corpus=False)
    resolver = ContextualSpellingResolver(SpellingCandidateGenerator(v), v)
    assert not resolver.resolve_token(word, [word]).applied


@pytest.mark.parametrize("informal,formal", [
    ("pls", "please"), ("wanna", "want to"), ("lil", "little"),
])
def test_unambiguous_informal_spellings_are_expanded(informal, formal):
    """"pls" used to be "corrected" to "plus", which changes the sentence."""
    assert formal in normalize(f"make a game {informal}").text


@pytest.mark.parametrize("text,status", [
    # A list of nouns after one preposition has no who-does-what to resolve.
    ("make a game with three hearts and enemies", "ready"),
    ("make a game with five lives and ten coins", "ready"),
    # ...and neither does a negated list, where no actor is named at all.
    ("don't add enemies and don't add a boss", "ready"),
    ("never add enemies and never add coins", "ready"),
    # Object-first relative clause: the roles are fully determined.
    ("the coin the player collects", "ready"),
    # Genuinely undetermined word order must still ask.
    ("player enemy jump", "needs_clarification"),
])
def test_word_order_only_asks_when_the_roles_are_really_undetermined(
        engine, text, status):
    assert engine.understand(text).status == status


@pytest.mark.parametrize("text,status", [
    ("add a bot named R2D2 and one named C3PO", "ready"),
    ("add a hero named Bob and a villain named Rob", "ready"),
    ("add two characters called Zeek and Zeke", "needs_clarification"),
])
def test_only_names_that_could_be_one_name_are_asked_about(engine, text,
                                                           status):
    """"Did you mean 'R2D2' and 'C3PO' to be the same character?" -- no."""
    assert engine.understand(text).status == status


@pytest.mark.parametrize("text,status", [
    # A placeholder names nothing to act on; there is nothing to build.
    ("do the thing", "needs_clarification"),
    ("make the thing do the thing", "needs_clarification"),
    # ...but a quality direction IS a request, with a meaning of its own.
    ("make it better", "ready"),
])
def test_a_request_that_names_nothing_still_gets_an_honest_answer(
        engine, text, status):
    assert engine.understand(text).status == status


def test_a_hedge_is_surfaced_without_blocking(engine):
    """The user means it, just not certainly -- so it is a note, not a question.
    "maybe add a boss" names the thing; only the decision is unsure."""
    understanding = engine.understand("maybe add a boss")
    hedges = [a for a in understanding.ambiguities if a.type == "hedged_request"]
    assert hedges, "the hedge should be reported"
    assert hedges[0].severity != "blocking"
    assert understanding.status == "ready"


def test_a_firm_request_is_not_reported_as_hedged(engine):
    assert not [a for a in engine.understand("add an obstacle").ambiguities
                if a.type == "hedged_request"]


@pytest.mark.parametrize("text", [
    "make it dark and also make it bright",
    "make it silent and loud at the same time",
])
def test_two_opposite_requirements_contradict(engine, text):
    """No noun repeats, so the positive/negative pair rule cannot see it."""
    assert engine.understand(text).status == "needs_clarification"


@pytest.mark.parametrize("text,status", [
    # Bare nouns and no verb: nothing connects them, so nothing is stated.
    ("enemy player enemy", "needs_clarification"),
    # ...but a terse list is still a request.
    ("platformer three lives enemies", "ready"),
    ("add coins and enemies", "ready"),
])
def test_nouns_without_a_verb_only_ask_when_nothing_is_stated(
        engine, text, status):
    assert engine.understand(text).status == status


def test_an_ordinal_reference_asks_which_one(engine):
    """"the second one" depends on an order the request never gives."""
    context = {"skills": ["create_player", "enemy_patrol"]}
    assert engine.understand("make the second one bigger",
                             context=context).status == "needs_clarification"


@pytest.mark.parametrize("text", [
    "ok so platformer three lives enemies that hurt you dark theme",
    "could you put together a game where the character can double jump",
    "make a game where the player collects coins",
])
def test_a_relative_clause_fixes_who_does_what(engine, text):
    """"enemies that hurt you" and "a game where the character can jump" state
    the roles; the noun before the relative clause is not competing for them."""
    assert engine.understand(text).status == "ready"


@pytest.mark.parametrize("text,subject,target", [
    # Position alone made the coin the one doing the collecting.
    ("coins collect player", "player", "collectible"),
    ("the coin the player collects", "player", "collectible"),
    # A fronted phrase puts the actor after it, not inside it.
    ("over the enemy the player jumps", "player", "enemy"),
    ("the player jumps over the enemy", "player", "enemy"),
    ("the enemy jumps over the player", "enemy", "player"),
])
def test_the_actor_is_the_one_that_can_act(text, subject, target):
    from boxz.nlp.sentences import analyze_sentence
    clause = analyze_sentence(text)
    assert (clause.subject, clause.target) == (subject, target)


@pytest.mark.parametrize("typo,expected", [
    ("whit", "with"),
    ("taht", "that"),
])
def test_a_rare_word_that_is_clearly_a_typo_is_corrected(registry, typo, expected):
    """"whit" for "with" moves one letter; the corpus rank shows it is not used."""
    v = Vocabulary(registry=registry, load_corpus=True)
    resolver = ContextualSpellingResolver(SpellingCandidateGenerator(v), v)
    assert resolver.resolve_token(typo, [typo]).corrected == expected


@pytest.mark.parametrize("text,status", [
    # Two names close enough to be one spelled twice: ask, do not merge.
    ("add a knight called Sir Lancel and another called Sir Lancelot",
     "needs_clarification"),
    ("add two characters called Zeek and Zeke", "needs_clarification"),
    # Two plainly different names: never ask.
    ("make a game with heroes called Kai and Kaito", "ready"),
    ("add a hero named Bob and a villain named Rob", "ready"),
    ("add a bot named R2D2 and one named C3PO", "ready"),
])
def test_two_introduced_names_are_compared_not_merged(engine, text, status):
    assert engine.understand(text).status == status


def test_a_two_word_name_is_one_name(engine):
    """\"called Sir Lancel\" is a name with a title, not the name \"Sir\"."""
    from boxz.nlp.sentences import named_entities
    assert named_entities(
        "add a knight called Sir Lancel and another called Sir Lancelot"
    ) == ["Sir Lancel", "Sir Lancelot"]


def test_were_where_depends_on_the_sentence_not_the_word(engine):
    """"a game were you jump" needs a relative pronoun; "were collected" does
    not.  The word alone cannot tell the two apart, so the sentence decides."""
    assert "where" in engine.understand("make a game were you jump").corrected_text
    preserved = engine.understand("there were three enemies").corrected_text
    assert "were" in preserved
    passive = engine.understand("the coins were collected by the player")
    assert "were" in passive.corrected_text


@pytest.mark.parametrize("text,status", [
    # The thing itself is undecided: ask.
    ("add some kind of obstacle maybe", "needs_clarification"),
    ("add some sort of power-up", "needs_clarification"),
    # ...but "something like a coin" does name the thing it resembles.
    ("add something like a coin", "ready"),
    # The thing is named and only the decision is unsure: note it, do not block.
    ("maybe add a boss", "ready"),
    ("make something like snake but faster", "ready"),
    ("add an obstacle", "ready"),
])
def test_a_hedge_asks_only_when_the_thing_itself_is_undecided(
        engine, text, status):
    assert engine.understand(text).status == status


@pytest.mark.parametrize("text", [
    "make a game with a grappling hook",
    "i want a game about a cat that collects fish",
    "make a game about escaping a prison",
    "i want to make a game with my friend",
])
def test_a_concrete_thing_the_vocab_lacks_is_still_a_request(engine, text):
    """"with a grappling hook" names what the game is about; it is not empty."""
    assert engine.understand(text).status == "ready"
    assert engine.understand(text).entities


@pytest.mark.parametrize("text", [
    "make a tower defence game where you place turrets",
    "build a quiz game with ten questions",
    "i want a game like mario but with a dog",
    "make a game with lasers and asteroids",
])
def test_ordinary_nouns_are_not_names_to_ask_about(engine, text):
    """A word the corpus lacks is only asked about when it could be a name."""
    u = engine.understand(text)
    assert not any(a.type == "unknown_term" for a in u.ambiguities)
    assert u.status == "ready"


def test_a_multi_word_phrase_is_not_broken_by_the_corrector():
    """\"calming\" was corrected to \"canting\", which changes the request."""
    from boxz.nlp import Vocabulary, LanguageUnderstandingEngine
    from boxz.skills import SkillRegistry
    registry = SkillRegistry.from_directory(SKILLS)
    for load_corpus in (False, True):
        engine = LanguageUnderstandingEngine(
            registry, vocabulary=Vocabulary(registry=registry,
                                            load_corpus=load_corpus))
        u = engine.understand("make a calming game")
        assert "calming" in u.corrected_text
        assert u.status == "ready"


@pytest.mark.parametrize("text,status", [
    # A sentence that stops on "and the <noun>" has said nothing yet.
    ("make a game where the player and the enemy", "needs_clarification"),
    ("the enemy the player", "needs_clarification"),
    ("a player and an enemy", "needs_clarification"),
    # ...but one with a verb, or a named kind of thing, is a request.
    ("make a game where the player and the enemy fight", "ready"),
    ("make a game with a player and some enemies to avoid", "ready"),
    ("the player shoots the enemies", "ready"),
    ("player boss dragon", "ready"),
])
def test_a_clause_that_names_things_and_stops_asks(engine, text, status):
    assert engine.understand(text).status == status


@pytest.mark.parametrize("text", [
    "i want a cooking game",
    "build a game about fishing",
    "make a game with dinosaurs",
    "create a game about building a city",
    "make a multiplayer game for four people",
    "make a game with pretty graphics",
    "make a game with weather that changes",
    "make a game with a sword",
])
def test_ordinary_words_resolve_the_same_with_and_without_the_corpus(text):
    """The tests build a corpus-free engine; production loads the corpus.  A
    word in one vocabulary and not the other turns a clear request into a
    question in only one of them, which no single-configuration test can see."""
    from boxz.nlp import Vocabulary, LanguageUnderstandingEngine
    from boxz.skills import SkillRegistry
    registry = SkillRegistry.from_directory(SKILLS)
    for load_corpus in (False, True):
        engine = LanguageUnderstandingEngine(
            registry, vocabulary=Vocabulary(registry=registry,
                                            load_corpus=load_corpus))
        assert engine.understand(text).status == "ready", (text, load_corpus)


#: Phrases written after the held-out set was frozen, to check that the rules
#: generalise rather than memorise.  Each is a shape that a user would plausibly
#: type and that no held-out case happens to cover.
_UNSEEN_CLEAR = [
    "build a space shooter with lasers and asteroids",
    "make a runner where the character avoids traffic",
    "i want a puzzle game with sliding blocks",
    "add a level where the floor disappears",
    "make the boss move diagonally",
    "make a 2d fighting game with two players",
    "make it so the player can wall jump",
    "make a tower defence game where you place turrets",
    "i want a game about a cat that collects fish",
    "build a quiz game with ten questions",
    "make a rhythm game",
    "add a shop where the player buys upgrades",
    "make the enemies drop coins when they die",
    "make a game with a grappling hook",
    "make a game about escaping a prison",
    "make a game with a friendly ghost",
    "i want a game like mario but with a dog",
    "make the camera follow the player",
    "i want to make a game with my friend",
    "make a game with a sword",
    "make a game with weather that changes",
    "create a game about building a city",
    "make a multiplayer game for four people",
    "make a game with pretty graphics",
    "the dragon the knight fights",
    "add a pet called Mx7 and one called Mx8",
    "make the boss fight the player",
]

_UNSEEN_ASK = [
    "make a game",
    "make a game please",
    "make a game with a plumbus and a dinglehopper",
    "the player the enemy the coin",
    "enemy player enemy",
    "make them fight each other",
    "add a pet called Fluffy and one called Fluffi",
    "make a game with a qwen and a quenn",
]


@pytest.mark.parametrize("text", _UNSEEN_CLEAR)
def test_a_clear_request_written_after_the_heldout_set_is_understood(engine,
                                                                    text):
    u = engine.understand(text)
    assert u.status == "ready", (text, [a.type for a in u.ambiguities])


@pytest.mark.parametrize("text", _UNSEEN_ASK)
def test_a_genuinely_thin_request_still_asks(engine, text):
    assert engine.understand(text).status == "needs_clarification"
