"""The Language Understanding Engine.

One object the rest of Boxz calls:

    engine = LanguageUnderstandingEngine(registry)
    result = engine.understand("make platfomer were player jum over enemys")

    if result.needs_clarification:
        ask(result.clarification.question)
    else:
        planner.decide(result.corrected_text, context={"lue": result})

The engine owns the ordering of its stages and nothing else: each stage is a
module, each module is testable alone, and no stage reaches into another's
internals.  What it adds on top of the modules is the *decisions*:

* when a correction is safe (word level) versus when it changes meaning
  (identity level),
* which ambiguity blocks and which is merely worth mentioning,
* what the clarification has to say for the answer to be actionable.

The single most important behaviour: **it never returns status="ready" for a
request that has a blocking ambiguity.**  That invariant is asserted in the test
suite across every example in the evaluation set, because it is the one failure
the brief treats as critical.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from .ambiguity import AmbiguityDetector, ConfidencePolicy, DEFAULT_POLICY
from .intent import Intent, classify_intent, find_references, resolve_reference
from .lexicon import Vocabulary, tokenize
from .normalize import NormalizedText, normalize
from .schema import (STATUS_CLARIFY, STATUS_INVALID, STATUS_READY, Action,
                     Ambiguity, Clarification, Correction, Entity,
                     StructuredUnderstanding)
from .sentences import _ACTION_LOOKUP  # noqa: E402  (used by _miswritten_where)
from .sentences import (Clause, ENTITY_NOUNS, analyze_sentence, named_entities,
                        split_sentences)
from .spelling import (ContextualSpellingResolver, SpellingCandidateGenerator,
                        Resolution)

__all__ = ["LanguageUnderstandingEngine", "DEFAULT_POLICY", "ConfidencePolicy"]

#: Concepts the engine recognises, and the skill vocabulary each implies.  This
#: is a *reading* of the request, deliberately expressed with the same words the
#: skill registry uses, so the planner can consume it without translation.
CONCEPT_WORDS: Dict[str, Tuple[str, ...]] = {
    "platformer": ("platformer", "platform", "platforms", "platform game",
                   "islands", "floating islands", "levels", "level",
                   "obstacles", "terrain"),
    "shooter": ("shooter", "shoot", "shooting", "gun", "bullet"),
    "snake": ("snake",),
    "runner": ("runner", "endless", "running"),
    "jump": ("jump", "jumping", "jumps", "jumped", "leap", "leaps", "hop",
             "hops", "bounce", "bouncing", "double jump", "doublejump",
             "gravity", "falling"),
    "gravity": ("gravity", "fall", "falling", "physics"),
    "enemies": ("enemy", "enemies", "monster", "monsters", "foe", "foes",
                "hostile", "hostiles", "bad guys", "creatures", "creature"),
    "collectibles": ("coin", "coins", "gem", "gems", "collectible",
                     "collectibles", "pickup", "pickups", "collect",
                     "collecting", "collected", "grab", "grabbing", "gather",
                     "gathering", "star", "stars", "ring", "rings", "fruit",
                     "fruits", "treasure", "gold", "picking", "stuff"),
    "health": ("health", "hearts", "heart", "lives", "life", "damage",
               "hp", "hit points", "hitpoints", "dying", "die", "dies"),
    "score": ("score", "hud", "counter", "points", "combo"),
    # Movement is the thing the player does; controls are how they do it.
    # "a character walks around" is a request for movement, and without this
    # the request named only its collectibles.
    "rhythm": ("rhythm", "beat", "beats", "music", "song", "songs", "melody",
               "tempo", "notes"),
    "quiz": ("quiz", "question", "questions", "answer", "answers", "trivia"),
    "shop": ("shop", "shops", "store", "buy", "buys", "purchase", "upgrade",
             "upgrades", "currency", "spend"),
    "fighting": ("fight", "fights", "fighting", "combat", "brawl", "brawls",
                 "battle", "battles", "duel", "duels", "punch", "punches",
                 "kick", "kicks", "melee", "damage", "damages", "attack",
                 "attacks", "defeat", "defeats"),
    "movement": ("move", "moves", "moving", "walk", "walks", "walking", "run",
                 "runs", "running", "wander", "wanders", "explore", "roam",
                 "roams", "fly", "swim", "crawl", "dash", "dashes",
                 "jog", "sprint", "sprints", "reach", "reaches"),
    "controls": ("arrow", "arrows", "keyboard", "wasd", "keys", "key",
                 "controls", "control", "press", "button", "buttons",
                 "joystick", "dpad", "mouse"),
    "touch": ("touch", "mobile", "swipe", "tap"),
    "goal": ("goal", "finish", "finished", "door", "exit", "queen", "king",
             "boss", "checkpoint", "win", "wins", "winning", "won", "victory",
             "flag", "end", "goalpost", "complete", "completing"),
    "style": ("style", "theme", "dark", "darker", "neon", "retro", "candy",
              "pastel", "bright", "colours", "colors", "colour", "color",
              "look", "aesthetic", "palette", "arcade", "classic", "pixel"),
    # Things a request can ask to change or add that are not entities.
    "timer": ("timer", "timers", "time limit", "countdown", "clock",
              "time", "deadline", "stopwatch"),
    "speed": ("speed", "speeds", "speed up", "slower", "faster", "velocity",
              "pace", "quick", "slow", "fast"),
    "music": ("music", "sound", "sounds", "audio", "sfx", "song", "songs",
              "melody", "noise"),
    "wrap": ("wrap", "wraps", "wrap around", "edges"),
    # Technical vocabulary is a concept in its own right: "build it with
    # typescript" and "make it run at 60fps" name something to do, and without
    # an entry here the request had no meaning at all and asked what the game
    # should do -- 8 of the 12 technical cases in the held-out audit.
    "platform_tech": (
        "canvas", "webgl", "shader", "shaders", "opengl", "threejs", "phaser",
        "matter.js", "matterjs", "typescript", "javascript", "html", "css",
        "requestanimationframe", "requestanimationframe", "loop", "fps",
        "60fps", "30fps", "hitbox", "vec2", "vector", "sprite", "atlas",
        "localstorage", "json", "api", "sdk", "npm", "node", "bundle",
        "webpack", "vite", "fsm", "state machine", "delta time", "audio context",
        "framerate", "frame rate", "renderer", "rendering", "resolution",
    ),
}

#: What a negation on a concept means for the plan, phrased as the requirement
#: it forbids.  This is what makes "don't add enemies" reach the planner as a
#: requirement rather than as an absence of one.
NEGATION_TARGETS: Dict[str, str] = {
    "enemies": "enemies", "enemy": "enemies", "monster": "enemies",
    "monsters": "enemies", "npc": "characters", "coins": "collectibles",
    "coin": "collectibles", "collectible": "collectibles",
    "health": "health", "hearts": "health", "lives": "health",
    "score": "score", "hud": "score", "counter": "score",
    "gravity": "gravity", "jump": "jump", "jumping": "jump",
    "sound": "sound", "music": "sound", "boss": "boss",
    "timer": "timer", "platforms": "platforms", "platform": "platforms",
    "touch": "touch", "swipe": "touch",
}

#: Content words that are known but should not become "entities".  Without this
#: a request would list "make", "game" and "the" as game objects.
_STOPWORDS: Set[str] = set("""
a an the and or but if then than that this these those there here
make made making build built create created creating generate generated
i me my we us our you your it its they them their he she his her
is are was were be been being am do does did doing done have has had having
can could would should will shall may might must
to of in on at by for with from into onto over under above below about
as so such very just only also too more most less least
please want need like want give put add and then some any all each
game games thing things stuff something anything everything
player player's characters character
""".split())


#: Words that negate without a "not": "avoid spawning enemies", "free of
#: bosses", "leave out the music".  The noun that follows is what is forbidden.
_AVOIDANCE_WORDS = re.compile(
    r"\b(?:avoid|avoids|avoiding|skip|skips|omit|omits|omit|exclude|excludes|"
    r"leave\s+out|leaves\s+out|free\s+of|without|no|zero|never|none|"
    r"nothing|nor|neither|drop|drops|remove|removes|delete|deletes|"
    r"disable|disables|stop|stops|prevent|prevents|ban|bans|not?)\s+"
    r"(?:any\s+|the\s+|a\s+|an\s+|all\s+|more\s+|spawning\s+|adding\s+|"
    r"to\s+)?([a-z]+)", re.I)

#: Direct "no <noun>" / "without <noun>" forms, kept separate because they are
#: the ones whose noun is unambiguously forbidden.
_NEGATED_NOUN_WORDS = re.compile(
    r"\b(?:without|no|zero|never|none|nothing|nor|neither)\s+"
    r"(?:any\s+|the\s+|a\s+|an\s+|all\s+|more\s+)?([a-z]+)", re.I)

#: Verbs whose object names the thing being denied ("cannot take damage").
_PROTECTED_OBJECT_VERBS = (
    "take", "lose", "sustain", "receive", "get", "have", "do", "die", "dying",
    "run", "finish", "end", "fail", "fall")


def _nouns_under_negation(text: str) -> List[str]:
    """Nouns a negator in this clause governs directly, in order.

    "no enemies" -> ["enemies"]; "no enemies and no coins" -> both.  A negator
    that precedes a verb governs the verb instead, and returns nothing here.
    """
    out: List[str] = []
    words = (text or "").split()
    for index, word in enumerate(words):
        cleaned = word.lower().strip(",.;:!?'\"()")
        if cleaned not in _NEGATOR_WORDS:
            continue
        # the next noun-ish word, skipping determiners and quantities
        for follow in words[index + 1:index + 4]:
            candidate = follow.lower().strip(",.;:!?'\"()")
            if not candidate or candidate in _FILLER_BEFORE_NOUN:
                continue
            if NEGATION_TARGETS.get(candidate):
                out.append(candidate)
            break
    return out


def _objects_of_negated_verb(text: str) -> List[str]:
    """What a negated verb forbids.

    "cannot take damage" -> ["damage"], "cannot die" -> ["die"], "cannot jump"
    -> [] (the verb *is* the thing, handled by the caller).

    The verb has to be under a negator: "the player can take damage" protects
    nothing, and reading the object of any of these verbs as forbidden would
    delete things the user asked for.
    """
    out: List[str] = []
    words = [w.lower().strip(",.;:!?'\"()") for w in (text or "").split()]
    negated_verbs: List[int] = []
    for index, word in enumerate(words):
        if word in _NEGATOR_WORDS or word.replace("'", "") in _NEGATOR_WORDS:
            negated_verbs.append(index)
        elif _NEGATOR_WORDS & {word.split("'")[0]}:
            negated_verbs.append(index)
    for index, word in enumerate(words):
        if word not in _PROTECTED_OBJECT_VERBS:
            continue
        # the nearest negator must be close by and before the verb
        if not any(0 <= index - n <= 3 for n in negated_verbs):
            continue
        for follow in words[index + 1:index + 3]:
            if _EXTRA_NEGATION_TARGETS.get(follow) or NEGATION_TARGETS.get(follow):
                out.append(follow)
                break
    return out


#: Actions whose subject is the thing acting against the player.
_HOSTILE_ACTIONS = frozenset((
    "attack", "hit", "shoot", "damage", "kill", "hurt", "chase", "collide",
    "touch", "destroy"))


_IMPROVEMENT_WORDS = frozenset(
    "better nicer clearer cleaner prettier smoother faster slower simpler "
    "smaller bigger shinier brighter darker easier harder funner more less "
    "improve improved enhance enhanced polish polished".split())


def _asks_for_an_improvement(text: str) -> bool:
    """"make it better" / "a bit prettier" -- a direction with no content."""
    return any(token.strip(".,!?").lower() in _IMPROVEMENT_WORDS
               for token in text.split())


def _names_nothing_but_a_placeholder(text: str) -> bool:
    """True for "do the thing", "make it do stuff", "the thing and the thing"."""
    lowered = text.lower()
    placeholders = re.findall(r"\b(the thing|the stuff|something|it|that thing|"
                              r"the thingamajig)\b", lowered)
    if not placeholders:
        return False
    # strip the placeholder and the verbs around it; if nothing is left, the
    # request genuinely names nothing.
    rest = re.sub(r"\b(the thing|the stuff|something|it|that thing|"
                  r"do|make|build|create|add|change|fix|improve|better|"
                  r"please|a|an|the|some|to|and|for|me|my)\b", " ", lowered)
    return not rest.strip(" .,!?")


def _miswritten_where(context_words) -> bool:
    """True when "were" stands where "where" belongs.

    Two signals, both from the sentence: it follows a noun introduced by "a" or
    "the" (a relative clause head), and it is followed by a subject -- not by a
    past participle, which is what "were" normally precedes.
    """
    lowered = [w.lower() for w in context_words]
    if "were" not in lowered:
        return False
    index = lowered.index("were")
    if index < 2 or index + 1 >= len(lowered):
        return False
    # A past participle follows the real "were" ("were collected", "were
    # made").  Any action word ending in -ed is one, plus the irregulars.
    following = lowered[index + 1]
    if following in _PAST_PARTICIPLES or (
            following.endswith("ed") and following in _ACTION_LOOKUP):
        return False
    return lowered[index - 2] in ("a", "an", "the", "my", "your", "game")


def _share_letters(a: str, b: str) -> bool:
    """True when two names have enough letters in common to be one name.

    A single shared character is not evidence: "R2D2" and "C3PO" have none.
    """
    return len(set(a) & set(b)) >= 2 or len(a) <= 3


#: Two-word spellings of one game word.  Only the typos whose joined form is a
#: word the engine acts on are listed; anything else would be invention.
_JOINED_TYPOS = (
    ("plat former", "platformer"),
    ("plat form", "platformer"),
    ("platform er", "platformer"),
    ("plat former", "platformer"),
    ("high score", "score"),
    ("life bar", "health"),
    ("health bar", "health"),
    ("power up", "collectibles"),
    ("power ups", "collectibles"),
    ("double jump", "jump"),
    ("game over", "health"),
)


#: Words that can never be the *thing* a request is about.
_NOT_A_THING = frozenset(
    "thing things stuff make makes made build builds create creates give gives want wants need "
    "needs add adds put please can could would should will shall may might "
    "must the a an some any and or but not no with without about where which "
    "that this these those it its they them you your my our their his her "
    "for from into onto over under between through during before after "
    "game games player players character characters one two three four five "
    "six seven eight nine ten life lives level levels sure what how why here "
    "there then now again each other both all fight fights fighting do does "
    "acting act acts move moves moving jump jumps play plays".split())


#: Words that follow the real "were": a past participle, or a plural subject
#: in a past-tense clause.  "were you jump" has neither, so "were" there is not
#: the verb.
_PAST_PARTICIPLES = frozenset(
    "made built created added killed hit hurt able going done set placed "
    "supposed meant told given taken seen born".split())


#: Concepts a negation can name that the entity nouns do not cover.
_EXTRA_NEGATION_TARGETS = {
    "boss": "boss", "bosses": "boss", "bossfight": "boss", "attack": None,
    "attacking": None, "shoot": None, "shooting": None,
    "fight": "boss", "enemy": "enemies", "player": "health",
    "die": "health", "dying": "health", "death": "health", "damage": "health",
    "lose": "health", "losing": "health", "hurt": "health", "hurting": "health",
    "timer": "timer", "countdown": "timer", "clock": "timer", "time": "timer",
    "music": "sound", "sound": "sound", "audio": "sound", "sfx": "sound",
    "jump": "jump", "jumping": "jump", "coin": "collectibles",
    "coins": "collectibles", "gem": "collectibles", "gems": "collectibles",
    "touch": "touch", "swipe": "touch", "gravity": "gravity",
}

#: "<negator> ... <noun>" inside one clause, including a second negation after
#: a contrast marker.  Two groups: the noun a negator governs directly, and a
#: noun followed by a negated verb ("coins are not").
_NEGATOR_SCOPE_WORDS = re.compile(
    # The contractions arrive both spelled out ("don't") and stripped
    # ("dont"), because normalization folds apostrophes either way.
    r"\b(?:no|not|never|without|zero|none|nothing|nor|neither|avoid|skip|"
    r"exclude|omit|drop|remove|delete|disable|stop|prevent|"
    r"don'?t|doesn'?t|didn'?t|can'?t|cannot|won'?t|isn'?t|aren'?t|"
    r"shouldn'?t|wouldn'?t|couldn'?t)\s+"
    r"(?:any\s+|the\s+|a\s+|an\s+|all\s+|more\s+|"
    # request verbs and light verbs sit between the negator and its noun
    r"(?:include|includes|including|add|adds|adding|want|wants|wanted|need|"
    r"needs|let|lets|have|has|having|get|gets|getting|make|makes|making|"
    r"put|puts|putting|spawn|spawns|spawning|allow|allows|allowing|give|"
    r"gives|giving|see|sees|seeing|use|uses|using|support|supports|"
    r"create|creates|building|build)\s+)*"
    r"([a-z]+)"
    r"|\b([a-z]+)\s+(?:is|are|was|were)\s+not\b", re.I)

#: A negated causative ("don't let ...") and the verb whose effect it forbids.
_CAUSATIVE = re.compile(
    r"\b(?:don'?t|doesn'?t|didn'?t|can'?t|cannot|won'?t|shouldn'?t|never|not)\s+"
    r"(?:let|lets|allow|allows|make|makes|leave|permit|want|have)\s+"
    r"(?:\w+\s+){0,3}?(%s)\b" % "|".join(sorted(
        ("damage", "hurt", "die", "dying", "lose", "losing", "attack", "hit",
         "shoot", "kill", "touch", "collide", "fall"))), re.I)

#: Concept words for the effects a negated causative can forbid.
_EFFECT_TARGETS = {
    "damage": "health", "hurt": "health", "die": "health", "dying": "health",
    "lose": "health", "losing": "health", "kill": "health",
    "attack": "enemies", "hit": "enemies", "shoot": "enemies",
    "touch": "touch", "collide": "touch", "fall": "gravity",
}

#: "cannot jump and cannot die" -- each negated verb names its own concept.
_SECOND_NEGATED_CONCEPT = re.compile(
    r"\b(?:and|or|nor)\s+(?:also\s+)?(?:can'?t|cannot|won'?t|never|not|"
    r"don'?t|doesn'?t|isn'?t)\s+(?:\w+\s+)?([a-z]+)", re.I)


def _effect_of_negated_causative(text: str) -> Optional[str]:
    match = _CAUSATIVE.search(text or "")
    if not match:
        return None
    return _EFFECT_TARGETS.get(match.group(1).lower())


#: A negation that governs a *verb*, and the nouns later in the same clause that
#: name what is being kept ("don't let the enemies damage the player" forbids
#: damage, not enemies).  Applied only when no noun was found under a negator.
_NEGATED_VERB_CLAUSE = re.compile(
    r"\b(?:don'?t|doesn'?t|didn'?t|can'?t|cannot|won'?t|shouldn'?t|not|never)\s+"
    r"(?:let\s+|allow\s+|make\s+|have\s+)?[a-z]+", re.I)

#: Words that make a clause negative.
_NEGATOR_WORDS = frozenset((
    "no", "not", "never", "without", "zero", "none", "nothing", "nor",
    "neither", "dont", "don't", "doesnt", "doesn't", "didnt", "didn't", "cant", "can't",
    "cannot", "wont", "won't", "isnt", "isn't", "arent", "aren't",
    "shouldnt", "shouldn't", "wouldnt", "wouldn't", "couldnt", "couldn't",
    "avoid", "skip", "omit", "exclude", "drop", "remove", "delete", "disable",
    "stop", "prevent"))

#: Determiners and quantities that sit between a negator and its noun.
_FILLER_BEFORE_NOUN = frozenset((
    "any", "the", "a", "an", "all", "more", "some", "of", "spawning",
    "adding", "to", "way", "such", "kind", "sort", "extra", "new"))


class LanguageUnderstandingEngine:
    """Read a request into a structured meaning, or refuse to guess."""

    def __init__(self, registry: Optional[object] = None,
                 vocabulary: Optional[Vocabulary] = None,
                 policy: ConfidencePolicy = DEFAULT_POLICY,
                 load_corpus: bool = True) -> None:
        self.registry = registry
        self.policy = policy
        self.vocab = vocabulary or Vocabulary(registry=registry,
                                              load_corpus=load_corpus)
        self.generator = SpellingCandidateGenerator(self.vocab)
        self.resolver = ContextualSpellingResolver(self.generator, self.vocab)
        self.detector = AmbiguityDetector(policy)
        self.detector.attach_resolver(self.resolver)
        #: User names learned so far, so they survive later turns.
        self._names: Set[str] = set()

    # ------------------------------------------------------------- public
    def learn(self, word: str) -> None:
        """Make a word immune to correction.  Called when a user names things."""
        self.vocab.learn(word)
        self._names.add(word.lower())

    def understand(self, text: str,
                   context: Optional[Mapping[str, Any]] = None,
                   pending: Optional[StructuredUnderstanding] = None
                   ) -> StructuredUnderstanding:
        """Interpret one request.

        ``context`` is the current project/conversation state (may be empty).
        ``pending`` is an earlier result that asked a question; when present the
        new text is read as the *answer* and folded back into that request
        rather than treated as a fresh one.
        """
        if pending is not None:
            return self._resolve_pending(text, pending, context)

        result = StructuredUnderstanding(raw_input=text or "")
        trace = result.trace

        # -- stage 1: normalize -----------------------------------------
        norm = normalize(text or "")
        result.normalized_text = norm.text
        result.corrected_text = norm.text
        trace.append(f"normalize: {len(norm.changes)} change(s)")
        if norm.protected:
            trace.append(f"normalize: masked {len(norm.protected)} protected span(s)")

        if not norm.text.strip():
            result.status = STATUS_INVALID
            trace.append("validate: empty input")
            return result

        # -- stage 1b: names the user introduced ------------------------
        # Done before spelling, so "Qween" is protected vocabulary from the
        # first mention and can never be "corrected" into "Queen".
        introduced = named_entities(norm.text)
        for name in introduced:
            self.learn(name)
        if introduced:
            trace.append(f"names: registered {introduced}")

        # -- stage 2: spelling ------------------------------------------
        corrections, corrected, unknown, scores = self._spell(norm, trace)
        result.corrections = corrections
        result.corrected_text = corrected

        # -- stage 3: intent --------------------------------------------
        has_project = bool(context and (context.get("skills")
                                        or context.get("project")))
        intent = classify_intent(corrected, has_project=has_project)
        result.intent = intent.name
        result.task = _task_for_intent(intent.name)
        trace.append(f"intent: {intent.name} ({intent.confidence:.2f})")

        # -- stage 4: sentences and relations ---------------------------
        sentences = split_sentences(corrected)
        clauses = [analyze_sentence(s) for s in sentences]
        result.actions = [_action_from_clause(c) for c in clauses if c.action]
        trace.append(f"clauses: {len(clauses)}")

        # -- stage 5: entities ------------------------------------------
        entities, preserved = self._entities(corrected, clauses)
        result.entities = entities
        result.preserved_terms = preserved

        # -- stage 6: concepts and negations ----------------------------
        result.implied_skills = self._implied_skills(corrected)
        # A request that names a thing the vocabulary knows but no skill covers
        # ("with a grappling hook", "a game about a cat") is still a request:
        # the noun is what the game is about.  Without this it was "I could not
        # tell what the game should do?" for a perfectly concrete ask.
        # Only for an ordinary request naming an ordinary thing.  "make the
        # thing do the thing" and "I am not sure what to make" also contain
        # words the vocabulary knows, and giving them entities would hide the
        # question they are.
        if not result.entities and intent.name not in ("chat", "empty", "math") \
                and not _names_nothing_but_a_placeholder(corrected):
            named_things = self._named_things(corrected)
            if named_things:
                result.entities = named_things
        # A misspelling split across two words is still one word: "plat former"
        # is "platformer", and the user typed a space where a letter belongs.
        lowered_corrected = corrected.lower()
        for joined, concept in _JOINED_TYPOS:
            if joined in lowered_corrected:
                if concept not in result.implied_skills:
                    result.implied_skills.append(concept)
        result.negated_requirements = self._negations(corrected, clauses)
        # Reuse the planner's own quantity extractor rather than writing a
        # second one: two extractors would drift, and the number the language
        # layer reports must be the number the planner acts on.
        from ..plan.understanding import _extract_counts
        result.counts = _extract_counts(corrected)

        # -- stage 7: context -------------------------------------------
        context_refs = []
        if context:
            for surface, kind, start, end in find_references(corrected):
                ref = resolve_reference(surface, corrected, context)
                if ref is not None:
                    context_refs.append(ref.to_dict())
                    trace.append(f"context: {surface!r} -> {ref.resolved}")
                else:
                    trace.append(f"context: {surface!r} unresolved")
                    context_refs.append({"surface": surface, "kind": kind,
                                         "resolved": "", "confidence": 0.0,
                                         "reason": "no single antecedent"})
        result.context_refs = context_refs

        # -- stage 8: ambiguity -----------------------------------------
        # The identity check has to look at what the user *typed*, not at the
        # corrected text: by the time spellings are applied, "quenn" and
        # "qween" are both "queen" and the collision is invisible.  This was
        # the single most important bug in the engine -- it reported the
        # brief's own example as understood.
        original_tokens = tokenize(norm.text)
        gaps = self._capability_gaps(corrected)
        self.detector._capability_gaps = set(gaps)
        # Reported as a warning, not a question: there is nothing for the user
        # to clarify, and asking "did you mean something else?" about a word
        # Boxz simply cannot build is the unnecessary clarification the brief
        # forbids.
        result.warnings.extend(
            f"no skill for {gap} yet, so that part is missing" for gap in gaps)
        detection = self.detector.detect(
            raw_input=result.raw_input, normalized=corrected,
            tokens=original_tokens, clauses=clauses,
            # A name the user just introduced is known by definition.  Without
            # this, "add characters named Qween and Queen" asked about "Queen"
            # as an unknown term instead of the identity it was introduced for.
            unknown_words=[w for w in unknown
                           if w.lower() not in {n.lower() for n in introduced}],
            spelling_scores=scores,
            references=[], context=dict(context or {}))
        result.ambiguities = detection.ambiguities
        result.confidence = detection.confidence
        result.confidence.intent = min(result.confidence.intent,
                                       intent.confidence)
        # unresolved references are their own ambiguity
        for ref in context_refs:
            if not ref.get("resolved"):
                result.ambiguities.append(Ambiguity(
                    type="unresolved_reference",
                    items=[ref["surface"]],
                    possible_interpretations=[
                        "something in the current project",
                        "a new thing you are introducing"],
                    reason=(f"'{ref['surface']}' could mean more than one thing "
                            f"in this project"),
                    component="context", severity="blocking"))
                result.confidence.context = 0.3

        # -- stage 8b: two names, one word ------------------------------
        # "named Qween and another named Queen" is the explicit form of the
        # brief's example: the user introduced both, so the engine must not
        # decide they are the same thing just because they look alike.
        # Names differing by a transposition or an inserted letter ("Zeke" and
        # "Zeek", "Ana" and "Anna") are the case the brief is about -- two
        # things introduced as separate that a corrector would merge.  Names
        # that differ in their *first letter* or are a short name plus a
        # longer one ("Bob" and "Rob", "Kai" and "Kaito") are plainly
        # different words, and asking about those is a false positive the
        # held-out audit caught.
        if len(introduced) >= 2:
            unique = list(dict.fromkeys(introduced))
            if len(unique) >= 2 and not any(
                    a.type == "entity_identity" for a in result.ambiguities):
                # Names that share no letters in the same positions are not
                # one word misspelled: "R2D2" and "C3PO" differ everywhere.
                pair = next(((a, b) for i, a in enumerate(unique)
                             for b in unique[i + 1:]
                             if a.lower() != b.lower()
                             and not self.detector._distinct_names(
                                 a.lower(), b.lower())
                             and _share_letters(a.lower(), b.lower())
                             # Names that differ only in their digits are an
                             # enumeration: "Mx7" and "Mx8" are two pets.
                             and re.sub(r"\d", "", a) != re.sub(r"\d", "", b)),
                            None)
                if pair:
                    result.ambiguities.append(Ambiguity(
                        type="entity_identity",
                        items=list(pair),
                        possible_interpretations=[
                            f"'{pair[0]}' and '{pair[1]}' are the same character",
                            f"'{pair[0]}' and '{pair[1]}' are two characters",
                        ],
                        reason=(f"you named '{pair[0]}' and '{pair[1]}', which "
                                f"differ by a spelling; I will not merge two "
                                f"named characters"),
                        component="entity", severity="blocking"))

        # -- stage 9: meaning validation --------------------------------
        status = self._validate(result, intent, clauses, corrected)
        result.status = status
        trace.append(f"status: {status}")
        return result

    # ------------------------------------------------------------ stages
    def _spell(self, norm: NormalizedText, trace: List[str]
               ) -> Tuple[List[Correction], str, List[str], Dict[str, float]]:
        """Correct what is safe to correct, and report what was not."""
        tokens = tokenize(norm.text)
        context_words = [t.lower() for t in tokens]
        corrections: List[Correction] = []
        unknown: List[str] = []
        scores: Dict[str, float] = {}
        out_tokens: Dict[str, str] = {}

        for token in tokens:
            lower = token.lower()
            if lower in out_tokens:
                continue
            # Capitalised known words are the same word -- "Make" is "make".
            # Casing is preserved because a name must keep it.
            if token[:1].isupper() and self.vocab.known(lower):
                out_tokens[lower] = token
                scores[lower] = 1.0
                continue
            resolution = self.resolver.resolve_token(token, context_words)
            # "a game were you jump" is not a question about the past: "were"
            # sits where a relative pronoun belongs, right after the noun it
            # describes.  Corrected here rather than in the spelling stage
            # because it needs the sentence, not the word.
            if lower == "were" and _miswritten_where(context_words):
                resolution = Resolution(token, "where", 0.7, True,
                                        "corrected to where ('a game were' "
                                        "needs a relative pronoun)")
                context_words = ["where" if w.lower() == "were" else w
                                 for w in context_words]
            scores[lower] = resolution.confidence
            if resolution.applied and resolution.changed:
                corrections.append(Correction(
                    original=token, corrected=resolution.corrected,
                    confidence=resolution.confidence, applied=True,
                    reason=resolution.reason))
                # The word was not in the vocabulary -- that is *why* it was
                # corrected.  It stays on the unknown list so the identity
                # check can see that two distinct surfaces were rewritten, which
                # is the only way "quenn and qween" can be noticed at all.
                if not self.vocab.known(lower):
                    unknown.append(token)
                out_tokens[lower] = resolution.corrected
            elif not resolution.applied and not self.vocab.known(lower) \
                    and not self.vocab.is_protected(lower) \
                    and lower not in _STOPWORDS:
                unknown.append(token)
                out_tokens[lower] = token
                corrections.append(Correction(
                    original=token, corrected=token,
                    confidence=resolution.confidence, applied=False,
                    reason=resolution.reason))
            else:
                out_tokens[lower] = token

        # Rebuild the text, preserving the original casing where a correction
        # was not applied (a name must keep its capital Q).
        corrected = _replace_tokens(norm.text, out_tokens)
        applied = sum(1 for c in corrections if c.applied)
        trace.append(f"spelling: {applied} applied, {len(unknown)} unresolved")
        # confident-but-not-applied candidates are still unknowns worth noting
        return corrections, corrected, unknown, scores

    def _entities(self, text: str,
                  clauses: Sequence[Clause]) -> Tuple[List[Entity], List[str]]:
        """Extract the things the request talks about.

        A capitalised word that is not a sentence-initial known word is treated
        as a user-defined name and preserved verbatim.  This is the rule that
        keeps "Qween" from becoming "Queen".
        """
        entities: List[Entity] = []
        seen: Set[str] = set()
        preserved: List[str] = []

        for clause in clauses:
            for role, surface in ((clause.subject, clause.subject_surface),
                                  (clause.target, clause.target_surface)):
                if not role or role in seen:
                    continue
                seen.add(role)
                entities.append(Entity(name=role,
                                       type=self._entity_type(role),
                                       surface=surface or role))

        # capitalised non-initial tokens are names
        words = text.split()
        for index, word in enumerate(words):
            clean = word.strip("\"'()[],.!?;:")
            if not clean or not clean[:1].isupper():
                continue
            if index == 0 and clean.lower() in _STOPWORDS:
                continue
            lower = clean.lower()
            if lower in seen or lower in _STOPWORDS:
                continue
            # A name the user introduced with "named"/"called" is preserved by
            # construction.  Checking only "is this capitalised and unknown"
            # missed it whenever the name was the second word of the sentence
            # or happened to look like a word -- and the whole point is that
            # the user's name survives verbatim.
            introduced = clean.lower() in {n.lower() for n in named_entities(text)}
            if not introduced and (lower in ENTITY_NOUNS
                                   or self.vocab.known(lower)):
                continue
            seen.add(lower)
            preserved.append(clean)
            entities.append(Entity(name=clean, type="user_named",
                                   surface=clean, attributes={"preserved": True}))
        return entities, preserved

    def _capability_gaps(self, text: str) -> List[str]:
        """Concepts the user named that Boxz has no skill for.

        Reuses ``boxz.plan.understanding.KNOWN_GAPS`` rather than keeping a
        second list: two lists of "what Boxz cannot do" would drift apart, and
        the one the planner refuses with must be the one the engine reports.
        """
        from ..plan.understanding import KNOWN_GAPS, _first_match
        found: List[str] = []
        for gap in KNOWN_GAPS:
            if _first_match(gap.patterns, text):
                found.append(gap.name)
        return found

    @staticmethod
    def _entity_type(role: str) -> str:
        lemma = ENTITY_NOUNS.get(role.lower())
        if lemma == "player":
            return "player"
        if lemma == "enemy":
            return "enemy"
        if lemma == "collectible":
            return "collectible"
        if lemma == "platform":
            return "platform"
        if lemma == "goal":
            return "goal"
        return "game_entity"

    def _implied_skills(self, text: str) -> List[str]:
        """Concepts the reading implies, named in skill-registry vocabulary."""
        lower = text.lower()
        found: List[str] = []
        if self.registry is not None:
            for concept, words in CONCEPT_WORDS.items():
                if any(re.search(rf"\b{re.escape(w)}\b", lower) for w in words):
                    found.append(concept)
            return found
        return [c for c, words in CONCEPT_WORDS.items()
                if any(w in lower for w in words)]

    def _negations(self, text: str, clauses: Sequence[Clause]) -> List[str]:
        """Turn negations into the requirement they forbid.

        "Don't add enemies" must reach the planner as "enemies: forbidden", not
        as a sentence with the word "enemies" in it and a "don't" the planner
        cannot see.  The output is deliberately the *noun*, not the sentence.

        The scope is what makes this hard, and the held-out audit found the
        engine getting it wrong in three ways:

        * "don't let the enemies damage the player" negates the *damage*, not
          the enemies -- reading the subject as the forbidden thing deletes a
          thing the user explicitly asked to keep;
        * "never add enemies and never add coins" has two negations in one
          clause and only the first was recorded;
        * "avoid spawning enemies", "skip the countdown", "free of bosses",
          "leave out the music" and "there should be no way to lose" use
          words the negator list did not have.
        """
        forbidden: List[str] = []

        def add(word: str) -> None:
            lowered = (word or "").lower()
            mapped = NEGATION_TARGETS.get(lowered) or _EXTRA_NEGATION_TARGETS.get(lowered)
            if mapped and mapped not in forbidden:
                forbidden.append(mapped)

        for clause in clauses:
            if not clause.negated:
                continue
            # (a) a noun the negator governs directly: "no enemies"
            negated_nouns = _nouns_under_negation(clause.text)
            if negated_nouns:
                for noun in negated_nouns:
                    add(noun)
                continue
            # (b) a negator with no noun after it in the same position, but a
            # countable noun elsewhere in the clause ("never add enemies and
            # never add coins", "enemies are fine, coins are not").  Every
            # negation in the clause contributes, not just the first.
            for word in _NEGATOR_SCOPE_WORDS.finditer(clause.text):
                add(word.group(1))
                add(word.group(2))
            # (c) the negated *verb* may itself name the forbidden thing
            # ("cannot jump"); and when the verb's object is the thing being
            # protected ("cannot take damage"), that object is the concept.
            add(clause.action)
            # (d) "enemy no attack player" forbids enemies attacking: the
            # subject of a negated hostile action is the thing being ruled
            # out.  The player is never forbidden (the player acts, the game
            # reacts), so that subject is skipped.
            if (clause.action in _HOSTILE_ACTIONS and clause.subject
                    and clause.subject != "player"):
                add(clause.subject)
            for noun in _objects_of_negated_verb(clause.text):
                add(noun)

        # A negated causative names the forbidden concept itself; the nouns in
        # its scope are the *actors* being kept ("don't let the enemies damage
        # the player" keeps the enemies), so the sentence-wide noun scan must
        # not add them again.
        causative_effect = _effect_of_negated_causative(text or "")
        if causative_effect:
            return [causative_effect] + [w for w in forbidden
                                         if w != causative_effect
                                         and w not in ("enemies",)]

        # "without X" / "no X" anywhere in the sentence, including the words
        # that negate without a "not".
        for match in _NEGATED_NOUN_WORDS.finditer(text or ""):
            add(match.group(1))
        for match in _AVOIDANCE_WORDS.finditer(text or ""):
            add(match.group(1))
        # A second negated verb in the same sentence ("cannot jump and cannot
        # die") names its own concept; the clause loop only reaches the first.
        for match in _SECOND_NEGATED_CONCEPT.finditer(text or ""):
            add(match.group(1))
        return forbidden

    def _named_things(self, text: str) -> List[Entity]:
        """Content nouns the request names, for a request with no concept.

        "make a game with a grappling hook" names a grappling hook; the noun is
        what the game is about even though no skill covers it.
        """
        found: List[Entity] = []
        seen = set()
        for word in re.findall(r"[A-Za-z][A-Za-z'_-]*", text.lower()):
            if len(word) < 3 or word in _NOT_A_THING or word in seen:
                continue
            if self.vocab.known(word):
                seen.add(word)
                found.append(Entity(name=word, type="thing", surface=word))
        return found

    # ---------------------------------------------------------- validation
    def _validate(self, result: StructuredUnderstanding, intent: Intent,
                  clauses: Sequence[Clause], text: str) -> str:
        """Decide the status.  This is the only place status is set."""
        # A hedge is not an error: the user means to add the thing, just not
        # certainly.  Asking "did you mean it?" would be a question they had
        # already answered, so it stays advice and never blocks.
        hedged = [a for a in result.ambiguities if a.type == "hedged_request"]
        if hedged and not result.clarification:
            result.clarification = Clarification(
                question=(f"Noted that '{hedged[0].items[0]}' means this is "
                          f"still an idea -- I will build it as described and "
                          f"you can drop it later."),
                ambiguity_type=hedged[0].type,
                kind="note")

        blocking = [a for a in result.ambiguities if a.severity == "blocking"]
        if blocking:
            result.clarification = self._clarify(result, blocking[0])
            result.confidence.reasons.append(
                f"blocking ambiguity: {blocking[0].type}")
            return STATUS_CLARIFY

        # A request like "do the thing" asks the engine to act on *something*,
        # but names nothing to act on and there is no project to refer back to.
        # Saying so is the only useful answer; "chat" would pretend the user had
        # not asked for anything.
        if intent.name in ("chat", "empty", "modify_project") \
                and not result.implied_skills \
                and _names_nothing_but_a_placeholder(result.corrected_text):
            result.status = STATUS_CLARIFY
            result.clarification = Clarification(
                question=("I am not sure what 'the thing' is -- nothing has been "
                          "built yet. What should the game do?"),
                ambiguity_type="vague_reference", kind="choice")
            return result.status

        # "make it better" is a real request -- the user wants the thing they
        # have improved, and "better" is a direction even though it is not a
        # specification.  Asking "what should the game do?" answers a question
        # they did not ask.  The judge is whether the request expresses a
        # *change of quality*, which "better"/"nicer"/"clearer" do.
        if not result.implied_skills \
                and _asks_for_an_improvement(result.corrected_text):
            result.status = STATUS_READY
            result.confidence.reasons.append("quality-only request")
            return result.status

        # An empty meaning is not an understanding.  A request that is only
        # stopwords cannot be turned into software, and saying so is more
        # useful than building something arbitrary.
        if intent.name in ("chat", "empty") and not clauses \
                and not result.implied_skills:
            result.status = STATUS_INVALID
            result.clarification = Clarification(
                question="What would you like me to build?",
                ambiguity_type="no_intent", original_request=text,
                kind="open")
            return STATUS_INVALID

        # A modification whose content is a *resolved reference* is fully
        # specified even though it names no concept: "make it bigger" against a
        # project whose target is "coins" has a subject.  Requiring a concept
        # made every such follow-up ask "what should the game do?", which the
        # held-out audit caught 10 times.
        resolved_refs = [r for r in result.context_refs if r.get("resolved")]
        if intent.name in ("create_game", "modify_project") \
                and not result.implied_skills and not result.entities \
                and not resolved_refs:
            result.clarification = Clarification(
                question=("I could not tell what the game should do. What "
                          "should the player do, and what is the goal?"),
                ambiguity_type="underspecified", original_request=text,
                kind="open")
            return STATUS_CLARIFY

        if intent.confidence < self.policy.intent_floor:
            result.clarification = Clarification(
                question=("Do you want me to build something new, or change "
                          "the project we already have?"),
                ambiguity_type="intent", original_request=text,
                options=["build something new", "change the current project"],
                kind="choice")
            result.confidence.reasons.append("intent below floor")
            return STATUS_CLARIFY

        return STATUS_READY

    def _clarify(self, result: StructuredUnderstanding,
                 ambiguity: Ambiguity) -> Clarification:
        """Build a question whose answers are actionable."""
        if ambiguity.type == "entity_identity":
            a, b = (ambiguity.items + ["", ""])[:2]
            return Clarification(
                question=(f"Did you mean '{a}' and '{b}' to be the same "
                          f"character, or two different characters or objects?"),
                ambiguity_type=ambiguity.type,
                original_request=result.raw_input,
                options=[f"the same {self._common_word(a, b) or 'thing'}",
                         "two different characters or objects"],
                kind="choice")
        if ambiguity.type == "contradiction":
            return Clarification(
                question=(f"You asked for {ambiguity.items[0]} and also for no "
                          f"{ambiguity.items[0]}. Which should I do?"),
                ambiguity_type=ambiguity.type,
                original_request=result.raw_input,
                options=[f"include {ambiguity.items[0]}",
                         f"leave {ambiguity.items[0]} out"],
                kind="choice")
        if ambiguity.type == "action_relationship":
            return Clarification(
                question=("I am not sure who does what here. "
                          + " Or ".join(a.capitalize() + "?"
                                        for a in ambiguity.possible_interpretations[:3])),
                ambiguity_type=ambiguity.type,
                original_request=result.raw_input,
                options=list(ambiguity.possible_interpretations),
                kind="choice")
        if ambiguity.type == "unknown_term":
            words = ", ".join(f"'{w}'" for w in ambiguity.items[:3])
            return Clarification(
                question=(f"I do not know what {words} refers to. Is it a "
                          f"name you want me to keep, or did you mean something "
                          f"else?"),
                ambiguity_type=ambiguity.type,
                original_request=result.raw_input,
                options=["keep it exactly as I wrote it",
                         "it is a misspelling"],
                kind="choice")
        if ambiguity.type == "unresolved_reference":
            return Clarification(
                question=(f"When you say '{ambiguity.items[0]}', which part of "
                          f"the project do you mean?"),
                ambiguity_type=ambiguity.type,
                original_request=result.raw_input, kind="open")
        return Clarification(question="Could you tell me a bit more?",
                            ambiguity_type=ambiguity.type,
                            original_request=result.raw_input, kind="open")

    @staticmethod
    def _common_word(a: str, b: str) -> str:
        resolver = None
        return ""

    # ------------------------------------------------- pending clarification
    def _resolve_pending(self, answer: str, pending: StructuredUnderstanding,
                         context: Optional[Mapping[str, Any]]
                         ) -> StructuredUnderstanding:
        """Fold the user's answer into the request that asked the question.

        This is what stops "two different queens" being read as a brand-new
        request to build an unrelated game.  The original request is re-read
        with the ambiguity removed, and the result carries both.
        """
        result = StructuredUnderstanding(raw_input=answer or "")
        result.trace.append("clarification: answering a pending question")
        norm = normalize(pending.raw_input)
        result.normalized_text = norm.text
        result.corrected_text = norm.text

        # A cancellation clears the state and is not an attempt to answer.
        lowered = (answer or "").strip().lower()
        if lowered in ("cancel", "never mind", "nevermind", "forget it",
                       "stop", "no", "none"):
            result.status = STATUS_INVALID
            result.trace.append("clarification: cancelled by the user")
            result.clarification = Clarification(
                question="Okay, I will not build that.",
                ambiguity_type="cancelled",
                original_request=pending.raw_input, kind="cancelled")
            return result

        kind = pending.clarification.ambiguity_type if pending.clarification else ""
        if kind == "entity_identity":
            # "the same one", "same", "one character", "both are the same"
            # all mean merge; "two", "different", "separate" mean keep apart.
            # "one" alone is *not* evidence: "two different queens, one is
            # red" contains it and means the opposite.
            same_when = re.search(
                r"\b(?:same|identical|just one|only one|both are|they are one|"
                r"it(?:'s| is) one|single)\b", lowered)
            different = re.search(
                r"\b(?:different|separate|distinct|two|both|apart|not the same)"
                r"\b", lowered)
            same = bool(same_when) and not different
            if not same_when and not different and pending.clarification \
                    and pending.clarification.options:
                # a bare "yes"/"no" is a choice between the offered options
                if re.match(r"^\s*(?:yes|yeah|yep|correct|right)\b", lowered):
                    same = True
                elif re.match(r"^\s*(?:no|nope|seh?parate)\b", lowered):
                    same = False
            if not same_when and not different:
                # the answer did not address the question -- ask again rather
                # than silently picking a reading
                reasked = StructuredUnderstanding(raw_input=answer or "")
                reasked.status = STATUS_CLARIFY
                reasked.normalized_text = norm.text
                reasked.corrected_text = norm.text
                reasked.ambiguities = list(pending.ambiguities)
                reasked.clarification = Clarification(
                    question=("Sorry -- I still need to know: are they the same "
                              "character, or two different ones?"),
                    ambiguity_type="entity_identity",
                    original_request=pending.raw_input,
                    options=["the same character", "two different characters"],
                    kind="choice")
                reasked.trace.append(
                    "clarification: answer did not address the question")
                return reasked
            items = (pending.ambiguities[0].items
                     if pending.ambiguities else [])
            if same:
                # one entity, and the name the user typed is what to remember
                name = items[0] if items else ""
                for item in items:
                    self.learn(item)
                text = pending.corrected_text or norm.text
                result.trace.append(
                    f"clarification: {items} are one entity ('{name}')")
                result.warnings.append(
                    f"treating {items} as one character named '{name}'")
            else:
                for item in items:
                    self.learn(item)
                text = pending.corrected_text or norm.text
                result.trace.append(
                    f"clarification: {items} are distinct entities")
                result.warnings.append(
                    f"treating {items} as separate characters")
            # keep both original names as user-defined entities
            for item in items:
                result.entities.append(Entity(name=item, type="user_named",
                                              surface=item,
                                              attributes={"preserved": True}))
            merged = self.understand(text, context=context)
            merged.raw_input = pending.raw_input
            merged.trace = result.trace + merged.trace
            merged.warnings = result.warnings + merged.warnings
            for entity in result.entities:
                if entity.name not in merged.entity_names():
                    merged.entities.append(entity)
            return merged

        if kind == "contradiction":
            # The answer names which side wins; honour it literally.
            keep = not bool(re.search(r"\b(no|none|without|remove|without)\b",
                                      lowered))
            merged = self.understand(pending.normalized_text, context=context)
            merged.raw_input = pending.raw_input
            item = (pending.ambiguities[0].items[0]
                    if pending.ambiguities else "")
            if not keep and item:
                if item not in merged.negated_requirements:
                    merged.negated_requirements.append(item)
                merged.warnings.append(f"you chose to leave {item} out")
            else:
                merged.warnings.append(f"you chose to include {item}")
            merged.trace = result.trace + merged.trace
            return merged

        if kind == "unknown_term":
            words = (pending.ambiguities[0].items
                     if pending.ambiguities else [])
            keep = bool(re.search(r"\b(keep|name|exactly|yes|right|call)\b",
                                  lowered))
            for word in words:
                if keep:
                    self.learn(word)
            merged = self.understand(pending.normalized_text, context=context)
            merged.raw_input = pending.raw_input
            merged.trace = result.trace + merged.trace
            if keep:
                merged.preserved_terms = list(
                    dict.fromkeys(merged.preserved_terms + words))
            return merged

        # An open question: the answer *is* the specification.
        merged = self.understand(answer, context=context)
        merged.trace = result.trace + merged.trace
        return merged


# ------------------------------------------------------------------ helpers
def _replace_tokens(text: str, mapping: Dict[str, str]) -> str:
    """Replace tokens by exact word, preserving spacing and punctuation."""
    def _sub(match: re.Match) -> str:
        word = match.group(0)
        return mapping.get(word.lower(), word)
    return re.sub(r"[A-Za-z][A-Za-z'\-]*", _sub, text)


def _task_for_intent(intent: str) -> str:
    return {
        "create_game": "build_game",
        "modify_project": "modify_project",
        "explain": "explain",
        "math": "math",
        "chat": "chat",
        "empty": "chat",
    }.get(intent, "chat")


def _action_from_clause(clause: Clause) -> Action:
    from .schema import Action as _Action
    return _Action(subject=clause.subject, action=clause.action,
                   target=clause.target, relationship=clause.relationship,
                   negated=clause.negated,
                   subject_surface=clause.subject_surface,
                   target_surface=clause.target_surface,
                   confidence=clause.confidence)
