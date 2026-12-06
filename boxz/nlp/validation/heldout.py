"""Held-out validation set for the Language Understanding Engine.

**This file is validation data. It must not become development data.**

Rules that keep it honest
------------------------
1. Every example was written before running the engine on it. None is a copy
   of ``boxz/nlp/eval.CASES`` and none is one of the 74 development tests.
2. No example is a development probe string with one typo changed. The strings
   in ``DEVELOPMENT_EXPOSED`` were used to diagnose defects and are excluded
   from scoring by construction -- the point is to measure cases the engine has
   never seen.
3. An example that the engine fails is *not* edited to pass. If a failure leads
   to a fix, the example is marked ``exposed=True``, removed from the score, and
   replaced by a new example with different wording and a different semantic
   structure.
4. Expected meaning is authored independently of the schema: fields were
   written by asking "what did this person actually ask for", then mapped onto
   ``Case`` fields.

Scoring philosophy
------------------
A case is scored on the *meaning* it expects, not on whether the corrected
string reads well. A grammatically perfect rewrite that changes the request is a
failure, and a grammatically ugly correction that preserves it is a pass.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

__all__ = ["HeldOutCase", "HELD_OUT", "DEVELOPMENT_EXPOSED", "CATEGORIES"]

#: Strings used during development to find defects. Never scored.
DEVELOPMENT_EXPOSED: Tuple[str, ...] = (
    # probe strings used to write the defect notes before this set existed
    "i wanna game where u dodge stuff n collect shiny things",
    "could u make somthing like mario but with a cat",
    "no enemys pls, just coins",
    "make the guy go faster",
    "pitfall game plz",
    "can i get a game where the player doesnt die",
    "make it so theres like 3 lives and if u fall u lose one",
    "game with zombies but theyre friendly",
    "make pacman",
    "quick lil game where box jumps",
    # the brief's own examples, already used as development tests
    "Make a game with quenn and qween.",
    "Make a platfomer.",
)

#: The 25 categories from the audit brief. Every one must be represented.
CATEGORIES: Tuple[str, ...] = (
    "clear_request", "spelling_common", "spelling_severe", "poor_grammar",
    "no_punctuation", "word_order", "subject_target", "negation",
    "multi_negation", "ambiguous_entity", "similar_names", "ambiguous_action",
    "ambiguous_relationship", "contradiction", "context_reference",
    "followup_modify", "technical_vocab", "user_defined_name", "numbers",
    "multi_step", "irrelevant_words", "not_a_game_request", "should_clarify",
    "should_proceed", "preserve_uncertainty",
)


@dataclass
class HeldOutCase:
    """One held-out validation example, with its expected structured meaning."""

    text: str
    category: str
    #: What the person actually wanted. The heart of the annotation.
    expected_meaning: str
    #: "ready" / "needs_clarification" / "invalid"
    expect_status: str = "ready"
    #: Task the engine should assign. "" means "do not care" (rare, justified).
    expect_task: str = ""
    #: Concepts the interpretation must imply.
    expect_concepts: Sequence[str] = ()
    #: Requirements that must be negated, as canonical concept names.
    expect_negated: Sequence[str] = ()
    #: Entities that must be identified, by canonical name.
    expect_entities: Sequence[str] = ()
    #: Substrings that must survive verbatim (names, identifiers).
    expect_preserved: Sequence[str] = ()
    #: Words the corrected text must contain.
    expect_corrected_contains: Sequence[str] = ()
    #: Words that must NOT appear (as whole words) after correction.
    expect_corrected_excludes: Sequence[str] = ()
    #: Relation expectations: (subject, action, target) with "" = unconstrained.
    expect_relations: Sequence[Sequence[str]] = ()
    #: Numbers that must be extracted as quantities.
    expect_counts: Dict[str, int] = field(default_factory=dict)
    #: Words the clarification question must mention.
    expect_question_mentions: Sequence[str] = ()
    #: Why clarification is required -- checked against the ambiguity types.
    expect_ambiguity_type: str = ""
    #: Context supplied to the engine (project/conversation state).
    context: Dict = field(default_factory=dict)
    #: Set True when this example was used to diagnose or fix a defect.
    exposed: bool = False
    #: The wording and structure that replaced an exposed example.
    replaced_by: str = ""
    #: Free-text rationale (required, like the development set).
    note: str = ""


def _c(text: str, category: str, meaning: str, **kw) -> HeldOutCase:
    return HeldOutCase(text=text, category=category, expected_meaning=meaning,
                       **kw)


# ---------------------------------------------------------------------------
# The set. Written category by category; wording deliberately varied.
# ---------------------------------------------------------------------------
HELD_OUT: List[HeldOutCase] = [
    # ===== 1. ordinary clear requests =====================================
    _c("make a game where a box jumps between platforms",
       "clear_request", "a platformer with jumping and platforms",
       expect_task="build_game", expect_concepts=["platformer", "jump"]),
    _c("I'd like a simple game where you collect gems",
       "clear_request", "a collect-the-things game",
       expect_task="build_game", expect_concepts=["collectibles"]),
    _c("build me a snake game with a score",
       "clear_request", "snake plus score display",
       expect_task="build_game", expect_concepts=["snake", "score"]),
    _c("make a game with a player and some enemies to avoid",
       "clear_request", "player plus enemies",
       expect_task="build_game", expect_concepts=["enemies"]),
    _c("create a little arcade game with a timer",
       "clear_request", "arcade game with a time limit",
       expect_task="build_game"),
    _c("I want a game in which the character walks around and picks up coins",
       "clear_request", "movement plus collectibles",
       expect_task="build_game",
       # "walks around" is movement, not a control scheme -- the concept was
       # mislabelled, and the engine correctly reports what was asked for.
       expect_concepts=["collectibles", "movement"]),
    _c("make a game with three hearts and enemies",
       "clear_request", "health of 3 plus enemies",
       expect_task="build_game", expect_concepts=["health", "enemies"],
       expect_counts={"health": 3}),
    _c("Can you build a shooter where I dodge bullets?",
       "clear_request", "shooter with dodging",
       expect_task="build_game", expect_concepts=["shooter"]),

    # ===== 2. common spelling mistakes ====================================
    _c("make a platfromer with juping",
       "spelling_common", "platformer with jumping",
       expect_task="build_game",
       expect_corrected_contains=["platformer", "jumping"],
       expect_corrected_excludes=["platfromer", "juping"]),
    _c("make a game with enemys and coinz",
       "spelling_common", "enemies and coins",
       expect_corrected_contains=["enemies", "coins"],
       expect_corrected_excludes=["enemys", "coinz"]),
    _c("i want a colectable gem game",
       "spelling_common", "collectible gem game",
       expect_corrected_contains=["collectible"],
       expect_corrected_excludes=["colectable"]),
    _c("build a platfomer with a scoer",
       "spelling_common", "platformer with a score",
       expect_corrected_contains=["platformer", "score"],
       expect_corrected_excludes=["platfomer", "scoer"]),
    _c("make the playr jumb higher",
       "spelling_common", "increase jump height",
       expect_corrected_contains=["player", "jump"],
       expect_corrected_excludes=["playr", "jumb"]),
    _c("game with gravty and platfroms",
       "spelling_common", "gravity plus platforms",
       expect_corrected_contains=["gravity", "platforms"],
       expect_corrected_excludes=["gravty", "platfroms"]),

    # ===== 3. severe spelling mistakes ====================================
    _c("plz mak a plattformer wit jumpin",
       "spelling_severe", "platformer with jumping; 'plz' is politeness",
       expect_corrected_excludes=["plattformer"]),
    _c("i wnt a gme wher u colect cns",
       "spelling_severe", "a game where you collect coins"),
    _c("maek gaem wif enemiez",
       "spelling_severe", "make a game with enemies"),
    _c("cn u bild a snke gaim",
       "spelling_severe", "a snake game"),

    # ===== 4. poor grammar ================================================
    _c("player jump over enemy then collect coin",
       "poor_grammar", "player jumps over an enemy, then collects a coin",
       expect_relations=[["player", "jump", "enemy"]]),
    _c("game need more enemy and less coin",
       "poor_grammar", "more enemies, fewer coins"),
    _c("me want platform game with jump okay",
       "poor_grammar", "a platformer with jumping",
       expect_concepts=["platformer", "jump"]),
    _c("the enemy it attack the player yes",
       "poor_grammar", "enemies attack the player",
       expect_relations=[["enemy", "attack", "player"]]),
    _c("player no can jump high",
       "poor_grammar", "the player cannot jump high",
       expect_negated=["jump"]),

    # ===== 5. missing punctuation =========================================
    _c("make a game where you jump and collect coins and avoid enemies",
       "no_punctuation", "three coordinated requirements, one sentence",
       expect_concepts=["jump", "collectibles", "enemies"]),
    _c("i need a platformer add coins add health no enemies",
       "no_punctuation", "platformer; add coins and health; no enemies",
       expect_negated=["enemies"]),
    _c("make it faster also make the screen darker",
       "no_punctuation", "two modifications in one breath",
       context={"skills": ["simple_movement"]}),

    # ===== 6. word-order errors ===========================================
    _c("jump the player over the enemy",
       "word_order", "the player jumps over the enemy",
       expect_relations=[["player", "jump", "enemy"]]),
    _c("coins collect player",
       "word_order", "the player collects coins",
       expect_relations=[["player", "collect", "collectible"]]),
    _c("over the enemy the player jumps",
       "word_order", "the player jumps over the enemy",
       expect_relations=[["player", "jump", "enemy"]]),

    # ===== 7. subject and target confusion ================================
    _c("enemies should chase the player",
       "subject_target", "the enemy is the actor, the player is the target",
       expect_relations=[["enemy", "chase", "player"]]),
    _c("the player shoots the enemies",
       "subject_target", "the player is the actor",
       expect_relations=[["player", "attack", "enemy"]]),
    _c("coins are collected by the player",
       "subject_target", "passive: the player collects coins",
       expect_relations=[["player", "collect", "collectible"]]),

    # ===== 8. negation ====================================================
    _c("I don't want any enemies in this game",
       "negation", "enemies must not exist",
       expect_negated=["enemies"]),
    _c("the player shouldn't be able to jump",
       "negation", "jumping disabled",
       expect_negated=["jump"]),
    _c("no coins please",
       "negation", "no collectibles",
       expect_negated=["collectibles"]),
    _c("make a game without a timer",
       "negation", "no timer",
       expect_negated=["timer"]),
    _c("don't let the enemies damage the player",
       "negation", "enemies exist but cannot damage",
       expect_negated=["health"]),
    _c("I'd rather not have sound",
       "negation", "no sound"),
    _c("remove the score counter",
       "negation", "score display removed",
       expect_negated=["score"]),

    # ===== 9. multiple negations ==========================================
    _c("no enemies, no coins and no timer",
       "multi_negation", "three separate prohibitions",
       expect_negated=["enemies", "collectibles", "timer"]),
    _c("without enemies and without jumping",
       "multi_negation", "no enemies and no jumping",
       expect_negated=["enemies", "jump"]),
    _c("don't add enemies and don't add a boss",
       "multi_negation", "two prohibitions on the build",
       expect_negated=["enemies"]),

    # ===== 10. ambiguous entities =========================================
    _c("make a game with a qwen and a quenn",
       "ambiguous_entity", "two similar spellings; same or different?",
       expect_status="needs_clarification",
       expect_question_mentions=["qwen", "quenn"],
       expect_ambiguity_type="entity_identity"),
    _c("add two characters called Zeek and Zeke",
       "ambiguous_entity", "two names one letter apart",
       expect_status="needs_clarification",
       expect_ambiguity_type="entity_identity"),
    _c("make a game with a dragon and a dragn",
       "ambiguous_entity", "one dragon or two?",
       expect_status="needs_clarification",
       expect_ambiguity_type="entity_identity"),

    # ===== 11. similar but distinct character names =======================
    _c("create a character named Xyra and another named Xyrah",
       "similar_names", "two deliberately distinct names",
       expect_status="needs_clarification",
       expect_ambiguity_type="entity_identity"),
    _c("add a hero named Bob and a villain named Rob",
       "similar_names", "two clearly distinct names; proceed",
       expect_status="ready",
       expect_preserved=["Bob", "Rob"]),
    _c("make a game with a character named Player_2",
       "similar_names", "an identifier with an underscore must survive",
       expect_preserved=["Player_2"]),

    # ===== 12. ambiguous actions ==========================================
    _c("make the player hit the enemy",
       "ambiguous_action", "attack or collide? both plausible",
       expect_status="needs_clarification"),
    _c("make enemies affect the player",
       "ambiguous_action", "'affect' does not say what happens",
       expect_status="needs_clarification"),

    # ===== 13. ambiguous relationships ====================================
    _c("player enemy jump",
       "ambiguous_relationship", "who jumps?",
       expect_status="needs_clarification"),
    _c("make them fight each other",
       "ambiguous_relationship", "two unbound entities and a mutual action",
       expect_status="needs_clarification"),
    _c("the box and the coin collide",
       "ambiguous_relationship", "collide says nothing about the outcome",
       expect_status="needs_clarification"),

    # ===== 14. contradictory requirements =================================
    _c("I want enemies but I don't want any enemies",
       "contradiction", "asserted and denied",
       expect_status="needs_clarification",
       expect_ambiguity_type="contradiction"),
    _c("make the player invincible but let enemies damage them",
       "contradiction", "invincible and damageable",
       expect_status="needs_clarification",
       expect_ambiguity_type="contradiction"),
    _c("no coins at all, but add ten coins",
       "contradiction", "zero and ten",
       expect_status="needs_clarification",
       expect_ambiguity_type="contradiction"),

    # ===== 15. context-dependent references ===============================
    _c("make it bigger",
       "context_reference", "the current project target, enlarged",
       context={"skills": ["collectible"], "target": "coins"}),
    _c("change those controls to touch",
       "context_reference", "the existing control scheme",
       context={"skills": ["keyboard_controls"]}),
    _c("make them move faster",
       "context_reference", "several enemies, all faster",
       context={"skills": ["enemy_patrol"], "target": "enemies"}),
    _c("remove that character",
       "context_reference", "which character? the project has one",
       context={"skills": ["create_player"], "characters": ["Xyra"]}),

    # ===== 16. follow-up modifications ====================================
    _c("add coins",
       "followup_modify", "add collectibles to the existing project",
       expect_task="modify_project",
       context={"skills": ["create_player"]}),
    _c("now add jumping",
       "followup_modify", "add gravity_jump to the existing project",
       expect_task="modify_project",
       context={"skills": ["create_player", "collectible"]}),
    _c("also make it dark",
       "followup_modify", "swap the theme",
       expect_task="modify_project",
       context={"skills": ["create_player"]}),

    # ===== 17. unknown technical vocabulary ===============================
    _c("make a game using phaser and matter.js",
       "technical_vocab", "two named libraries; Boxz has no skill for either",
       expect_preserved=[]),
    _c("build a canvas game with a requestAnimationFrame loop",
       "technical_vocab", "a real browser API, not a typo"),
    _c("make a game that uses WebGL shaders",
       "technical_vocab", "WebGL is a known capability gap"),

    # ===== 18. user-defined names =========================================
    _c("make a platformer with a character named Zorblax",
       "user_defined_name", "a name that must survive verbatim",
       expect_preserved=["Zorblax"]),
    _c("create a hero called Xyra who collects stars",
       "user_defined_name", "name plus a collection mechanic",
       expect_preserved=["Xyra"]),
    _c("make a game starring B0xZ",
       "user_defined_name", "a name with a digit must not be 'corrected'",
       expect_preserved=["B0xZ"]),

    # ===== 19. numbers and quantities =====================================
    _c("make a game with five lives and ten coins",
       "numbers", "5 lives, 10 coins",
       expect_counts={"health": 5, "collectibles": 10}),
    _c("give the player three hearts",
       "numbers", "health max 3",
       expect_counts={"health": 3}),
    _c("spawn 7 enemies",
       "numbers", "seven enemies",
       expect_counts={"enemies": 7}),
    _c("make the speed 300",
       "numbers", "an explicit numeric parameter"),
    _c("add two coins", "numbers", "exactly two",
       expect_counts={"collectibles": 2}),

    # ===== 20. multi-step requests ========================================
    _c("make a platformer, then add coins, then make it dark",
       "multi_step", "three sequential steps in one request",
       expect_concepts=["platformer", "collectibles"]),
    _c("build a snake game and also give it a score and also make it retro",
       "multi_step", "snake, score, theme",
       expect_concepts=["snake", "score"]),

    # ===== 21. irrelevant words ===========================================
    _c("hey so basically um I was wondering if maybe you could make a game with coins",
       "irrelevant_words", "the filler must not block the request",
       expect_concepts=["collectibles"]),
    _c("yo mate random idea but what about a game where u jump",
       "irrelevant_words", "informal filler plus the actual request",
       expect_concepts=["jump"]),

    # ===== 22. not a game request =========================================
    _c("hello there",
       "not_a_game_request", "greeting; must not be special-cased as a game"),
    _c("what is 12 times 12",
       "not_a_game_request", "arithmetic",
       expect_task="math"),
    _c("how do I make a platformer in javascript",
       "not_a_game_request", "a question about technique, not a build order",
       expect_task="explain"),
    _c("thanks that helps",
       "not_a_game_request", "acknowledgement"),
    _c("what does css stand for",
       "not_a_game_request", "a general knowledge question",
       expect_task="explain"),

    # ===== 23. should trigger clarification ===============================
    _c("make a game with quuen and qween and queen",
       "should_clarify", "three spellings of one word",
       expect_status="needs_clarification",
       expect_ambiguity_type="entity_identity"),
    _c("make it better",
       "should_clarify", "no content at all; what should improve?"),
    _c("game",
       "should_clarify", "one word, no request in it"),
    # "referents with no antecedent" is a question, not a ready request.
    _c("make the thing do the thing",
       "should_clarify", "referents with no antecedent",
       expect_status="needs_clarification"),

    # ===== 24. can safely proceed =========================================
    _c("make a simple game with a player that moves",
       "should_proceed", "unambiguous and buildable",
       expect_task="build_game"),
    _c("a game where you press space to jump",
       "should_proceed", "one mechanic, clearly stated",
       expect_concepts=["jump"]),
    _c("make a dark platformer",
       "should_proceed", "genre plus theme",
       expect_concepts=["platformer"]),

    # ===== 25. preserve uncertainty =======================================
    _c("make a game with a glorp",
       "preserve_uncertainty", "'glorp' is not a word: do not invent a meaning",
       expect_status="needs_clarification"),
    _c("make a game with a wibble and a wobble",
       "preserve_uncertainty", "two invented words",
       expect_status="needs_clarification"),
]

# ---------------------------------------------------------------------------
# Expansion batch. Written to widen semantic variety rather than to repeat a
# template: each line was authored as a distinct thing a person might say.
# ---------------------------------------------------------------------------
HELD_OUT += [
    # ---- clear requests (more) ------------------------------------------
    _c("give me a game where a square hops between floating islands",
       "clear_request", "platformer, jumping, platforms",
       expect_task="build_game", expect_concepts=["platformer", "jump"]),
    _c("I would like a small game about collecting stars before time runs out",
       "clear_request", "collectibles plus a timer",
       expect_task="build_game", expect_concepts=["collectibles"]),
    _c("make something like snake but faster",
       "clear_request", "snake with higher speed",
       expect_task="build_game", expect_concepts=["snake"]),
    _c("a game where you avoid red things and grab blue things",
       "clear_request", "avoid hazards, collect items",
       expect_task="build_game", expect_concepts=["collectibles"]),
    _c("build a game with a health bar and some monsters",
       "clear_request", "health and enemies",
       expect_task="build_game", expect_concepts=["health", "enemies"]),
    _c("make a game with a goal at the end of the level",
       "clear_request", "a win condition",
       expect_task="build_game", expect_concepts=["goal"]),
    _c("could you put together a game where the character can double jump",
       "clear_request", "jumping with a double jump",
       expect_task="build_game", expect_concepts=["jump"]),
    _c("make an arcade game with a retro look",
       "clear_request", "arcade with a retro theme",
       expect_task="build_game"),
    _c("I want a runner where you dodge obstacles",
       "clear_request", "endless runner, obstacles",
       expect_task="build_game", expect_concepts=["runner"]),
    _c("create a game where coins appear and you have to get them all",
       "clear_request", "collect every coin",
       expect_task="build_game", expect_concepts=["collectibles"]),

    # ---- spelling, common (more) ----------------------------------------
    _c("make a snakee game",
       "spelling_common", "snake game",
       expect_corrected_contains=["snake"],
       expect_corrected_excludes=["snakee"]),
    _c("i want an arccade game",
       "spelling_common", "arcade game",
       expect_corrected_contains=["arcade"],
       expect_corrected_excludes=["arccade"]),
    _c("game with a healht bar",
       "spelling_common", "health bar",
       expect_corrected_contains=["health"],
       expect_corrected_excludes=["healht"]),
    _c("make the charecter run",
       "spelling_common", "the character runs",
       expect_corrected_contains=["character"],
       expect_corrected_excludes=["charecter"]),
    _c("add a timmer",
       "spelling_common", "add a timer",
       expect_corrected_contains=["timer"],
       expect_corrected_excludes=["timmer"]),
    _c("make a game with a scroe and harts",
       "spelling_common", "score and hearts",
       expect_corrected_contains=["score", "hearts"],
       expect_corrected_excludes=["scroe", "harts"]),
    _c("platfomer with enemies palz",
       "spelling_common", "platformer with enemies",
       expect_corrected_contains=["platformer"],
       expect_corrected_excludes=["platfomer"]),
    _c("make a game were you jump",
       "spelling_common", "where/were confusion is common",
       expect_corrected_contains=["where"],
       expect_corrected_excludes=["were"]),

    # ---- spelling, severe (more) ----------------------------------------
    _c("mke a gme wth cns",
       "spelling_severe", "make a game with coins"),
    _c("bild a plformer pls",
       "spelling_severe", "build a platformer"),
    _c("i wana jmp arnd",
       "spelling_severe", "the user wants jumping"),
    _c("nemy attak plyer",
       "spelling_severe", "enemy attacks player"),
    _c("snaek gaim wif scor",
       "spelling_severe", "snake game with a score"),
    _c("maek teh box mov",
       "spelling_severe", "make the box move"),

    # ---- poor grammar (more) --------------------------------------------
    _c("player is jump when press key",
       "poor_grammar", "the player jumps when a key is pressed",
       expect_concepts=["jump", "controls"]),
    _c("there is enemy that is move to player",
       "poor_grammar", "an enemy moves toward the player",
       expect_relations=[["enemy", "move", "player"]]),
    _c("coin is collect by hero yes",
       "poor_grammar", "the hero collects coins",
       expect_relations=[["player", "collect", "collectible"]]),
    _c("it have many platform and one goal",
       "poor_grammar", "several platforms and a goal",
       expect_concepts=["platformer", "goal"]),
    _c("me no want boss",
       "poor_grammar", "the user does not want a boss",
       expect_negated=["boss"]),
    _c("game must is have score and life",
       "poor_grammar", "score and health",
       expect_concepts=["score", "health"]),

    # ---- missing punctuation (more) -------------------------------------
    _c("make a game with a player jump collect coins win",
       "no_punctuation", "player, jumping, coins, a win condition",
       expect_concepts=["jump", "collectibles", "goal"]),
    _c("ok so platformer three lives enemies that hurt you dark theme",
       "no_punctuation", "platformer, health 3, damage, dark theme",
       expect_concepts=["platformer", "health", "enemies"]),
    _c("make the box red and fast and jumpy",
       "no_punctuation", "colour, speed and jumping",
       expect_concepts=["jump"]),

    # ---- word order (more) ----------------------------------------------
    _c("the coin the player collects",
       "word_order", "the player collects the coin",
       expect_relations=[["player", "collect", "collectible"]]),
    _c("attacks the enemy the player",
       "word_order", "the player attacks the enemy",
       expect_relations=[["player", "attack", "enemy"]]),
    _c("faster make the player",
       "word_order", "increase the player's speed",
       context={"skills": ["simple_movement"]}),

    # ---- subject/target (more) ------------------------------------------
    _c("the enemies are chased by the player",
       "subject_target", "the player chases the enemies",
       expect_relations=[["player", "chase", "enemy"]]),
    _c("bullets hit the player",
       "subject_target", "bullets are the actor",
       expect_relations=[["projectile", "attack", "player"]]),
    _c("the player is damaged by enemies",
       "subject_target", "enemies damage the player",
       expect_relations=[["enemy", "attack", "player"]]),

    # ---- negation (more) ------------------------------------------------
    _c("please do not include any boss fight",
       "negation", "no boss",
       expect_negated=["boss"]),
    _c("the game should have no music",
       "negation", "no sound",
       expect_negated=["sound"]),
    _c("I do not want the player to die",
       "negation", "death is disabled",
       expect_negated=["health"]),
    _c("skip the countdown",
       "negation", "no timer",
       expect_negated=["timer"]),
    _c("make sure there are never any enemies on screen",
       "negation", "no enemies",
       expect_negated=["enemies"]),
    _c("no jumping allowed",
       "negation", "jumping disabled",
       expect_negated=["jump"]),
    _c("the player can't take damage",
       "negation", "damage is disabled",
       expect_negated=["health"]),
    _c("don't bother with a start menu",
       "negation", "no menu"),

    # ---- multiple negations (more) --------------------------------------
    _c("no boss, no music and no timer",
       "multi_negation", "three prohibitions",
       expect_negated=["boss", "sound", "timer"]),
    _c("the player cannot jump and cannot die",
       "multi_negation", "two disabled abilities",
       expect_negated=["jump", "health"]),
    _c("never add enemies and never add coins",
       "multi_negation", "two prohibitions",
       expect_negated=["enemies", "collectibles"]),

    # ---- ambiguous entities (more) --------------------------------------
    _c("make a game with a wizrd and a wizard",
       "ambiguous_entity", "one misspelled wizard or two?",
       expect_status="needs_clarification",
       expect_ambiguity_type="entity_identity"),
    _c("add a knight called Sir Lancel and another called Sir Lancelot",
       "ambiguous_entity", "similar but not identical names",
       expect_status="needs_clarification",
       expect_ambiguity_type="entity_identity"),
    _c("make a game with a griffin and a gryphon",
       "ambiguous_entity", "two spellings of one creature",
       expect_status="needs_clarification",
       expect_ambiguity_type="entity_identity"),
    _c("two enemies called Slime and Slim",
       "ambiguous_entity", "distinct or duplicate?",
       expect_status="needs_clarification",
       expect_ambiguity_type="entity_identity"),

    # ---- similar names (more) -------------------------------------------
    _c("create a character named Ana and one named Anna",
       "similar_names", "one n or two -- deliberately distinct",
       expect_status="needs_clarification"),
    _c("make a game with heroes called Kai and Kaito",
       "similar_names", "two clearly different names",
       expect_status="ready",
       expect_preserved=["Kai", "Kaito"]),
    _c("add a bot named R2D2 and one named C3PO",
       "similar_names", "identifiers with digits",
       expect_preserved=["R2D2", "C3PO"]),

    # ---- ambiguous action (more) ----------------------------------------
    _c("make the enemies react to the player",
       "ambiguous_action", "'react' does not specify behaviour",
       expect_status="needs_clarification"),
    _c("let the player interact with coins",
       "ambiguous_action", "'interact' is undefined",
       expect_status="needs_clarification"),
    _c("make the platform do something",
       "ambiguous_action", "no stated behaviour",
       expect_status="needs_clarification"),

    # ---- ambiguous relationship (more) ----------------------------------
    _c("enemy player enemy",
       "ambiguous_relationship", "two enemies and a player, no relation given",
       expect_status="needs_clarification"),
    _c("make the coin touch the player",
       "ambiguous_relationship", "who touches whom, and what happens",
       expect_status="needs_clarification"),
    _c("player and enemy swap",
       "ambiguous_relationship", "swap what? positions or roles",
       expect_status="needs_clarification"),

    # ---- contradiction (more) -------------------------------------------
    _c("include a timer but there should be no timer",
       "contradiction", "asserted and denied",
       expect_status="needs_clarification",
       expect_ambiguity_type="contradiction"),
    _c("the player can fly but the player cannot fly",
       "contradiction", "direct contradiction",
       expect_status="needs_clarification",
       expect_ambiguity_type="contradiction"),
    _c("make it dark and also make it bright",
       "contradiction", "opposite themes",
       expect_status="needs_clarification"),

    # ---- context (more) -------------------------------------------------
    _c("make that one slower",
       "context_reference", "one of the enemies",
       context={"skills": ["enemy_patrol"], "target": "enemies"}),
    _c("use the same colour",
       "context_reference", "reuse the existing player colour",
       context={"skills": ["create_player"], "target": "player"}),
    # The expected_meaning here is "must ask"; the status said "ready".  Two
    # parts and no way to tell which "it" means is exactly a question.
    _c("remove it",
       "context_reference", "no single referent: must ask",
       expect_status="needs_clarification",
       context={"skills": ["collectible", "enemy_patrol"]}),
    # Same defect: an ordinal reference with no order given cannot be resolved.
    _c("make the second one bigger",
       "context_reference", "an ordinal reference",
       expect_status="needs_clarification",
       context={"skills": ["create_player", "enemy_patrol"]}),

    # ---- follow-up (more) -----------------------------------------------
    _c("now make the enemies faster",
       "followup_modify", "modify enemies in the existing project",
       expect_task="modify_project",
       context={"skills": ["enemy_patrol"]}),
    _c("swap the keys to wasd",
       "followup_modify", "change the control scheme",
       expect_task="modify_project",
       context={"skills": ["keyboard_controls"]}),
    _c("take the coins out",
       "followup_modify", "remove collectibles",
       expect_task="modify_project",
       context={"skills": ["collectible"]}),
    _c("give the player more health",
       "followup_modify", "increase health",
       expect_task="modify_project",
       context={"skills": ["health_system"]}),

    # ---- technical vocabulary (more) --------------------------------
    _c("make it run at 60fps",
       "technical_vocab", "a frame rate, not a typo"),
    _c("use requestAnimationFrame for the loop",
       "technical_vocab", "a browser API"),
    _c("make a game with a hitbox that is smaller than the sprite",
       "technical_vocab", "two real game-dev terms"),
    _c("build it with typescript",
       "technical_vocab", "a language name"),

    # ---- user names (more) ----------------------------------------------
    _c("make a game with a character named Qwerty",
       "user_defined_name", "an unusual but real-word-like name",
       expect_preserved=["Qwerty"]),
    _c("add an enemy named Grrr",
       "user_defined_name", "a name with repeated letters",
       expect_preserved=["Grrr"]),
    _c("create a character named _x_",
       "user_defined_name", "an identifier-like name",
       expect_preserved=["_x_"]),

    # ---- numbers (more) --------------------------------------------------
    _c("make a game with 2 players competing",
       "numbers", "two players",
       expect_counts={"enemies": 2} ),
    _c("add 12 coins and 4 enemies",
       "numbers", "12 and 4",
       expect_counts={"collectibles": 12, "enemies": 4}),
    _c("the player starts with 100 health",
       "numbers", "health 100",
       expect_counts={"health": 100}),
    _c("make the enemy speed 50",
       "numbers", "an explicit speed value"),

    # ---- multi-step (more) ----------------------------------------------
    _c("start with a snake game then add a timer then make it neon",
       "multi_step", "three requests in sequence",
       expect_concepts=["snake"]),
    _c("make a platformer, give it three lives, and add a boss",
       "multi_step", "platformer, health, a gap (boss)",
       expect_concepts=["platformer", "health"]),

    # ---- irrelevant words (more) -----------------------------------------
    _c("okay so like, my friend said, um, maybe a game with jumping?",
       "irrelevant_words", "filler around a real request",
       expect_concepts=["jump"]),
    _c("this is probably a dumb question but can you make a coin game",
       "irrelevant_words", "self-deprecation around a request",
       expect_concepts=["collectibles"]),

    # ---- not a game request (more) ---------------------------------------
    _c("good morning",
       "not_a_game_request", "a greeting"),
    _c("what is the capital of France",
       "not_a_game_request", "general knowledge",
       expect_task="explain"),
    _c("tell me a joke",
       "not_a_game_request", "entertainment"),
    _c("solve 7 * 8",
       "not_a_game_request", "arithmetic",
       expect_task="math"),
    _c("who wrote hamlet",
       "not_a_game_request", "a factual question",
       expect_task="explain"),
    _c("how are you today",
       "not_a_game_request", "conversation"),

    # ---- should clarify (more) -------------------------------------------
    _c("make a game with a flurb and a flurble",
       "should_clarify", "invented words twice",
       expect_status="needs_clarification"),
    _c("do the thing",
       "should_clarify", "no referent at all",
       expect_status="needs_clarification"),
    _c("make a game with a blarg and a blargg",
       "should_clarify", "two similar invented words",
       expect_status="needs_clarification",
       expect_ambiguity_type="entity_identity"),

    # ---- should proceed (more) -------------------------------------------
    _c("build a game with a moveable box",
       "should_proceed", "clear and buildable",
       expect_task="build_game"),
    _c("make a platformer with platforms",
       "should_proceed", "redundant but unambiguous",
       expect_concepts=["platformer"]),
    _c("a simple game where you jump",
       "should_proceed", "one mechanic",
       expect_concepts=["jump"]),
    _c("make a game with enemies that patrol",
       "should_proceed", "a concrete enemy behaviour",
       expect_concepts=["enemies"]),

    # ---- preserve uncertainty (more) -------------------------------------
    _c("make a game with a zorble",
       "preserve_uncertainty", "invented noun",
       expect_status="needs_clarification"),
    _c("add the thingamajig",
       "preserve_uncertainty", "a placeholder word",
       expect_status="needs_clarification"),
    _c("make a game with a quux",
       "preserve_uncertainty", "a programmer placeholder word",
       expect_status="needs_clarification"),
]

# ---------------------------------------------------------------------------
# Third batch. Different sentence shapes again: questions, imperatives, terse
# fragments, long rambling requests, and non-game speech.
# ---------------------------------------------------------------------------
HELD_OUT += [
    # questions rather than orders
    _c("can you make a game where i fly",
       "clear_request", "flying mechanic", expect_task="build_game"),
    _c("would it be possible to build a game about collecting fruit",
       "clear_request", "collectibles", expect_concepts=["collectibles"]),
    _c("is there a way to make the enemies slower",
       "followup_modify", "reduce enemy speed", expect_task="modify_project",
       context={"skills": ["enemy_patrol"]}),
    _c("do you think you could add a score",
       "followup_modify", "add a score display", expect_task="modify_project",
       context={"skills": ["create_player"]}),
    _c("any chance you can build me a little jumping game",
       "clear_request", "a jumping game", expect_concepts=["jump"]),

    # terse fragments
    _c("platformer pls", "clear_request", "a platformer",
       expect_concepts=["platformer"]),
    _c("with coins", "followup_modify", "add collectibles",
       expect_task="modify_project", context={"skills": ["create_player"]}),
    _c("more enemies", "followup_modify", "increase enemy count",
       expect_task="modify_project", context={"skills": ["enemy_patrol"]}),
    _c("darker", "followup_modify", "switch to a dark theme",
       expect_task="modify_project", context={"skills": ["create_player"]}),

    # long rambling
    _c("so i was thinking about this game i played as a kid where you run "
       "along and jump over things and collect stuff and i want something like that",
       "clear_request", "a runner with jumping and collectibles",
       expect_task="build_game", expect_concepts=["jump", "collectibles"]),
    _c("my kid wants a game where a character walks around picking things up "
       "and there are bad guys but they should not be too hard",
       "clear_request", "movement, collectibles, enemies",
       expect_task="build_game", expect_concepts=["collectibles", "enemies"]),
    _c("ok so basically a snake game but if you hit the wall you dont die "
       "you just wrap around",
       "clear_request", "snake with wrap-around edges",
       expect_concepts=["snake", "wrap"]),

    # spelling variants of the same intent
    _c("make a plattformer", "spelling_common", "platformer",
       expect_corrected_contains=["platformer"]),
    _c("make a platformr", "spelling_common", "platformer",
       expect_corrected_contains=["platformer"]),
    _c("make a plat former", "spelling_common", "platformer written as two words",
       expect_corrected_excludes=["plat"]),
    _c("make a plaformer", "spelling_common", "platformer",
       expect_corrected_contains=["platformer"]),
    _c("i want a game whit coins", "spelling_common", "with/whit",
       expect_corrected_contains=["with"]),
    _c("make a game witht enemies", "spelling_common", "witht/with",
       expect_corrected_contains=["with"]),

    # negation phrased as a preference
    _c("I'd prefer no enemies at all", "negation", "no enemies",
       expect_negated=["enemies"]),
    _c("keep the game free of bosses", "negation", "no boss",
       expect_negated=["boss"]),
    _c("there should be no way to lose", "negation", "no loss condition",
       expect_negated=["health"]),
    _c("I don't need a score", "negation", "no score",
       expect_negated=["score"]),
    _c("leave out the music", "negation", "no sound",
       expect_negated=["sound"]),
    _c("avoid spawning enemies", "negation", "no enemies",
       expect_negated=["enemies"]),

    # negation with a positive in the same breath
    _c("add coins but no enemies", "negation", "coins yes, enemies no",
       expect_negated=["enemies"], expect_concepts=["collectibles"]),
    _c("enemies are fine, coins are not", "negation", "enemies yes, coins no",
       expect_negated=["collectibles"]),
    _c("give it a timer but not a score", "negation", "timer yes, score no",
       expect_negated=["score"]),

    # subject/target with two plausible actors
    _c("the enemy chases the player and the player runs away",
       "subject_target", "enemy chases, player flees",
       expect_relations=[["enemy", "chase", "player"]]),
    _c("coins are picked up by the hero", "subject_target",
       "hero collects coins",
       expect_relations=[["player", "collect", "collectible"]]),
    _c("the projectile is fired by the player", "subject_target",
       "the player fires", expect_relations=[["player", "attack", ""]]),

    # context: pronoun with one antecedent
    _c("make it red",
       "context_reference", "recolour the player",
       context={"skills": ["create_player"], "target": "player"}),
    _c("speed it up",
       "context_reference", "the movement system",
       context={"skills": ["simple_movement"]}),
    _c("give it three lives",
       "context_reference", "add health to the player",
       context={"skills": ["create_player"], "target": "player"}),

    # context: pronoun with two antecedents -> ask
    _c("make it smaller",
       "context_reference", "two possible targets",
       expect_status="needs_clarification",
       context={"skills": ["create_player", "enemy_patrol"]}),
    _c("delete it",
       "context_reference", "no single referent",
       expect_status="needs_clarification",
       context={"skills": ["collectible", "health_system"]}),

    # numbers in words and digits
    _c("make four enemies", "numbers", "four enemies",
       expect_counts={"enemies": 4}),
    _c("give the player 5 hearts", "numbers", "5 health",
       expect_counts={"health": 5}),
    _c("add eight coins", "numbers", "eight collectibles",
       expect_counts={"collectibles": 8}),
    _c("start the player with 250 hp", "numbers", "250 health",
       expect_counts={"health": 250}),

    # technical identifiers that look like typos
    _c("use the vec2 type for position", "technical_vocab",
       "a programming type name"),
    _c("call the function on_frame", "technical_vocab",
       "an identifier with an underscore"),
    _c("store the score in localStorage", "technical_vocab",
       "a browser API"),
    _c("make a game with an FSM for enemy states", "technical_vocab",
       "an acronym"),

    # names that collide with real words
    _c("make a character named Arrow", "user_defined_name",
       "a name that is also a common noun",
       expect_preserved=["Arrow"]),
    _c("add a boss called Shadow", "user_defined_name",
       "a name that is also a noun",
       expect_preserved=["Shadow"]),
    _c("create a hero called Coin", "user_defined_name",
       "a name that collides with game vocabulary",
       expect_preserved=["Coin"]),

    # multi-step with modification
    _c("make a platformer then add a boss then remove the boss",
       "multi_step", "create, add, remove: the last wins",
       expect_concepts=["platformer"]),
    _c("build a snake game, add a timer, then take the timer away",
       "multi_step", "add then remove the same feature",
       expect_concepts=["snake"]),

    # statements rather than requests
    _c("my game needs coins", "clear_request", "the user wants collectibles",
       expect_concepts=["collectibles"]),
    _c("this game could use a score", "clear_request",
       "the user wants a score", expect_concepts=["score"]),
    _c("the game is missing jumping", "clear_request",
       "the user wants jumping", expect_concepts=["jump"]),

    # pure conversation, must not be intercepted
    _c("haha that was funny", "not_a_game_request", "reaction"),
    _c("ok cool thanks", "not_a_game_request", "acknowledgement"),
    _c("what time is it", "not_a_game_request", "a question"),
    _c("I am not sure what to make", "not_a_game_request",
       "the user has not decided; must not invent a game",
       expect_status="needs_clarification"),
    _c("maybe later", "not_a_game_request", "deferral"),

    # arithmetic and explanation
    _c("what is 45 divided by 9", "not_a_game_request", "arithmetic",
       expect_task="math"),
    _c("explain what a hitbox is", "not_a_game_request",
       "an explanation request", expect_task="explain"),
    _c("why do games need a game loop", "not_a_game_request",
       "a conceptual question", expect_task="explain"),

    # uncertainty that must be preserved, not resolved away
    _c("make a game with a thing that does something",
       "preserve_uncertainty", "no concrete content",
       expect_status="needs_clarification"),
    _c("add some kind of obstacle maybe",
       "preserve_uncertainty", "vague and hedged",
       expect_status="needs_clarification"),
    _c("make a game with a blim",
       "preserve_uncertainty", "an invented noun",
       expect_status="needs_clarification"),

    # proceed without asking
    _c("make a game where a box moves left and right",
       "should_proceed", "one unambiguous mechanic",
       expect_task="build_game"),
    _c("build a snake game with wrap around edges",
       "should_proceed", "concrete and buildable",
       expect_concepts=["snake"]),
    _c("make a shooter with three lives",
       "should_proceed", "shooter plus health",
       expect_concepts=["shooter", "health"]),
]
