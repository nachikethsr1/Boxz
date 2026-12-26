"""The conversation engine: one turn in, state and memory out, plan only on demand.

This is the piece that makes Boxz's turns belong to each other.  The split of
responsibility is strict, because every one of these already exists and must not
be duplicated:

    reading the sentence      boxz.nlp.engine.LanguageUnderstandingEngine
    resolving "it"            boxz.nlp.intent.resolve_reference (via LUE context)
    deciding what to build    boxz.plan (unchanged)
    turning that into a task  boxz.plan.task_state (reasoning core)
    remembering this turn     boxz.chat.memory + ConversationState (this module)

The engine contributes exactly one thing to that list: **it decides whether a
turn is a build decision at all**, and it maintains the context the other
components read.

Why that decision lives here
----------------------------
``ChatEngine`` currently sends every message through LUE and then to the planner.
For a game request that is right.  For "Bro, I want to make a game" it is not:
the user has not said what the game is, so a plan would be invented, and the
right reply is a question.  For "actually, make it a robot instead" it is worse
than wrong -- it builds a new project.

The rule used here is narrow and stated in one place (``_classify``):

* an explicit commit ("build it", "go ahead") -> build;
* a decision *about* something that already exists -> record the change;
* a hedged possibility ("maybe a maze game?") -> an idea, never a build;
* a concrete specification -> extend what the conversation knows;
* anything else -> talk.

None of that is a new understanding of English: every branch consumes a field
the LUE already produces.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .conversation import (
    _ADD_VILLAIN,
    _ANY_KIND,
    _CHANGE_KIND,
    _GIVE_ABILITY,
    _GIVE_HEALTH,
    _INSTEAD_OF,
    _INTENT_ONLY, _OPEN_GAME_DISCUSSION,
    _MAKE_BOSS,
    _PRONOUN_PROPERTY,
    _REMOVE_VILLAIN,
    _ASK_ABILITY, _BUILD_NOW, _CASUAL, _CONTENT_TERMS, _COPULA, _DEBUG,
    _DECIDES_A_PART, _HEDGE, _INTERRUPT, _PRONOUN_SLOTS, _PROJECT_QUESTION,
    _REVISION, _ROLE_NOUNS, _SETTING_A, _SLOT_ALIASES, MODES, ConversationState,
    ConversationTurn,
)
from .memory import MemoryItem, MemoryStore

__all__ = ["ConversationEngine", "BUILD_MODES"]

#: Modes from which a build may start.  Not a sequence -- an index of permission.
BUILD_MODES = frozenset({"build", "plan"})

#: Genre words that name a project.  Taken from the planner's own genre table so
#: there is one definition of "what genre is this", not two.
def _genres() -> Tuple[str, ...]:
    from ..plan.understanding import GENRES
    return tuple(GENRES)


#: Words that make a bare "I want to make a game" into a specification.
#: A clarification whose ``kind`` is a note is not a question, and a hedge is
#: explicitly the *user's* uncertainty: replying with a question there would
#: answer a different thing from what was said.
_NOTE_KINDS = frozenset({"note", "advisory"})


def _is_a_question(clarification: Any, mode: str) -> bool:
    if isinstance(clarification, Mapping):
        kind = str(clarification.get("kind") or "choice")
    else:
        kind = str(getattr(clarification, "kind", "choice") or "choice")
    if kind in _NOTE_KINDS:
        return False
    # A hedge is the user's own uncertainty; the reply is an acknowledgement,
    # not a question back.
    return not (kind == "hedge" or mode == "brainstorm")


_SPECIFIC = re.compile(
    r"\b(?:platformer|shooter|snake|runner|puzzle|collector|arcade|adventure|"
    r"rpg|racing|fight(?:ing)?|maze|tower|quiz|horror|space|fantasy|"
    r"side ?scroll\w*|top ?down|endless)\b", re.I)

#: A colour, a count or a named thing -- the things a specification names.
_SETTING = re.compile(
    r"\b(?:red|blue|green|yellow|orange|purple|pink|white|black|cyan|gold)\b"
    r"|\b\d+\b", re.I)

#: "I want to make a game", "bro, I want to make a game" -- an intention whose
#: object is unnamed.  Deliberately requires *game/app/project/thing*, so "I
#: want to make it faster" is not caught.
_WANT_A_GAME = re.compile(
    r"\b(?:i|we)\s+(?:really\s+)?(?:want|wanna|need|would like|'d like)\b"
    r"[^.?!]*\b(?:game|app|project|thing)\b", re.I)

_ACTION_NOUNS = re.compile(
    r"\b(?:jump(?:ing)?|run(?:ning)?|shoot(?:ing)?|collect(?:ing)?|"
    r"fight(?:ing)?|dodg(?:e|ing)|escap(?:e|ing)|solv(?:e|ing)|qu(?:ests?)|"
    r"enem(?:y|ies)|coins?|gems?|score|lives|health|levels?)\b", re.I)


_STRETCH = re.compile(r"([a-z])\1{2,}")

#: The part of a design a short "add X" turn names, in the user's own word.
_PART_WORDS = ("quests", "quest", "enemies", "enemy", "jumping", "jump",
               "platforms", "collectibles", "coins", "health", "boss",
               "story", "levels", "level")


def _named_part(message: str) -> str:
    """The design part a turn names, or empty when it names none."""
    low = (message or "").lower()
    for word in _PART_WORDS:
        if re.search(rf"\b{word}\b", low):
            return word
    return ""


def _flatten(text: str) -> str:
    """Collapse stretched letters: "Brooo yoooooo" -> "Bro yo".

    People type greetings like this and it is not a misspelling to correct --
    the LUE is right to leave it alone.  Matching it needs the stretched form
    reduced, which is a conversation concern, not a language one.
    """
    return _STRETCH.sub(r"\1", text)


#: A project's parts, in the words a user says them.  Deliberately the same
#: vocabulary the planner's concept table reads, so a part recorded here is a
#: part that can actually be planned.
_PROJECT_PARTS: Dict[str, str] = {
    "jumping": "jumping", "jump": "jumping", "quests": "quests",
    "quest": "quests", "enemies": "enemies", "enemy": "enemies",
    "platforms": "platforms", "platforming": "platforms",
    "collectibles": "collectibles", "coins": "collectibles",
    "health": "health", "boss": "a boss", "story": "a story",
}

#: Ability words, and the canonical name each maps to.  "fire breath" and
#: "flamethrower" are the same mechanic; storing them as the same name is what
#: lets the villain skill pick a projectile shape for it.
_ABILITY_ALIASES: Dict[str, Tuple[str, ...]] = {
    "laser": ("laser", "beam", "ray", "zap", "blaster"),
    "fire_breath": ("fire", "flame", "flamethrower", "breath", "fireball",
                    "burn"),
    "shockwave": ("shockwave", "slam", "stomp", "quake", "smash"),
    "magnet": ("magnet", "pull", "gravity", "attract"),
    "charge": ("charge", "dash", "rush", "ram", "sprint"),
    "spikes": ("spike", "spikes", "drill", "saw", "quills"),
    "shield": ("shield", "armor", "armour", "barrier", "block"),
    "summon": ("summon", "spawn", "call", "minions"),
    "ice": ("ice", "frost", "freeze", "snow"),
}


def _ability_name(phrase: str) -> str:
    """The canonical ability a phrase names, or the phrase itself, tidied.

    An unrecognised ability is *kept as written* rather than mapped to a
    default: the user chose it, and silently substituting "laser" for something
    the planner cannot draw would be the substitution this project refuses.
    """
    text = (phrase or "").strip().lower()
    text = re.sub(r"^(?:a|an|the)\s+", "", text)
    text = re.split(r"\b(?:instead|rather|for|to|and)\b", text)[0].strip()
    for name, words in _ABILITY_ALIASES.items():
        if any(word in text.split() or text == word for word in words):
            return name
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")


#: Words that take "an" rather than "a".  Used only to keep the replies from
#: reading like machine output -- "a adventure game" is the tell.
_VOWEL_START = ("a", "e", "i", "o", "u")


def _article(word: str) -> str:
    """``"an"`` before a vowel sound, ``"a"`` otherwise, for one word."""
    return "an" if (word or "").lower()[:1] in _VOWEL_START else "a"


def _with_article(word: str) -> str:
    """``"an adventure"`` / ``"a platformer"`` -- never ``"a adventure"``."""
    word = (word or "").strip()
    return f"{_article(word)} {word}" if word else ""


class ConversationEngine:
    """Turns messages into conversation state, and decides when to build.

    ``planner`` is the existing ``PlannerAdapter`` (or anything with the same
    ``handle(message, context)`` shape).  It is optional: with no planner the
    engine still maintains state and memory, which is what the tests for
    follow-ups and decisions exercise -- and what a deployment without a skill
    registry would use.
    """

    def __init__(self, language: Any = None, planner: Any = None,
                 state: Optional[ConversationState] = None,
                 reasoner: Any = None) -> None:
        self.planner = planner
        if language is None:
            from ..nlp.engine import LanguageUnderstandingEngine
            from ..nlp.lexicon import Vocabulary
            registry = getattr(planner, "registry", None)
            language = LanguageUnderstandingEngine(
                registry, vocabulary=Vocabulary(registry=registry))
        self.language = language
        self.state = state or ConversationState()
        #: The reasoning core, when one is available.  Used to attach a
        #: structured task to a build decision -- it is not consulted for a
        #: discussion turn, because there is no task yet.
        self.reasoner = reasoner

    # ------------------------------------------------------------------ public
    def handle(self, message: str,
               context: Optional[Mapping[str, Any]] = None) -> ConversationTurn:
        """Process one user turn.  Always answers; never raises on bad input."""
        state = self.state
        # An explicit new-game request starts a separate design rather than
        # leaking previous confirmed requirements into the new game.
        from .design_notebook import _NEW, parse_note_edit
        note_edit = parse_note_edit(message)
        if note_edit is None and state.design.active and _NEW.search(message or ""):
            state.reset()
        turn_no = state.memory.next_turn()
        state.turns.append(turn_no)

        understanding = self._understand(message, dict(context or {}))
        mode, reason = self._classify(message, understanding)
        turn = ConversationTurn(
            message=message, turn=turn_no, mode=mode,
            understanding=understanding, trace=[reason])
        # The original wording is retained; spelling corrections can change
        # intent. This is evidence for planning, not authorization to build.
        try:
            from ..nlp.definitions import interpret_request
            turn.definition_reading = interpret_request(message)
        except (OSError, UnicodeError, ValueError):
            turn.trace.append("definition reference unavailable or invalid")
        # These commands operate on the current notebook and must not be added
        # as new design statements, mistaken for a build, or silently confirm it.
        if note_edit is not None:
            return self._edit_design_note(turn, message, note_edit)
        from ..plan.contract_review import parse_contract_command
        contract_ids = parse_contract_command(message)
        if contract_ids is not None:
            return self._review_contracts(turn, message, contract_ids)
        from ..plan.game_specification import review_command
        review_action = review_command(message)
        if review_action:
            return self._review_design(turn, message, review_action)
        game_context = bool(state.project or any(role == "user" and re.search(r"\bgame\b", text, re.I)
                                                 for role, text, _ in state.memory.recent))
        language_reading = (understanding.to_dict(include_trace=False)
                            if hasattr(understanding, "to_dict") else None)
        design_added = state.design.record(message, turn_no, turn.definition_reading,
                                           game_context=game_context,
                                           language=language_reading)
        turn.design_notebook = state.design.to_dict()
        if design_added:
            turn.trace.append("design statement saved verbatim; interpretation is not verified")
            # Description turns may be misclassified as casual by the older
            # language layer. A direct game build still proceeds to the guard.
            from .design_notebook import _BUILD_REQUEST
            if _BUILD_REQUEST.search(message):
                mode = turn.mode = "build"
            elif _INTENT_ONLY.search(message) and re.search(r"\b(?:in|for)\s+(?:that|it)\b", message, re.I):
                mode = turn.mode = "discuss"
                turn.trace.append("saved the stated game idea without starting a build")
            elif mode == "casual":
                turn.trace.append("design notebook responds to an otherwise-casual statement")
                mode = turn.mode = "discuss"
        state.mode = mode

        # 1. remember what this turn said, before deciding what to do with it.
        self._update_topic(message, understanding, turn)
        # Villains are extracted before the generic decision reader, because a
        # turn about one villain must be attributed to that villain's slot.  The
        # generic reader would put "the robot has a laser" under one shared
        # ``role:villain`` slot, which is exactly the collision this patch fixes.
        self._extract_villains(message, understanding, turn)
        self._extract_decisions(message, understanding, turn)
        self._extract_ideas(mode, message, understanding, turn)
        self._extract_preferences(message, turn)
        self._extract_questions(understanding, turn)
        state.memory.add_turn("user", message)

        # 2. decide what the turn *does*.  The stage is set first because the
        # reply text and the caller's view of the turn both depend on it.
        self._set_stage(mode)
        turn.stage = state.stage
        turn.action, turn.text = self._act(message, understanding, mode, turn,
                                           dict(context or {}))
        state.memory.add_turn("assistant", turn.text)
        if turn.action == "ask":
            # The question this turn asked *is* the open question; the old one
            # has been answered implicitly by whatever the user just said.
            for previous in state.memory.open_questions():
                if previous.text != turn.text:
                    state.memory.resolve_question(previous, turn.message)
        state.next_action = {
            "build": "report the build",
            "ask": "wait for the answer",
            "proceed": "continue the discussion",
            "chat": "reply",
        }.get(turn.action, "reply")
        return turn

    # ------------------------------------------------------------------ reading
    def _understand(self, message: str, context: Dict[str, Any]) -> Any:
        """Read the message with the LUE, giving it the conversation as context.

        The context is what makes "make it a robot instead" resolve "it" to the
        villain.  Nothing here re-implements resolution; the engine's own
        ``resolve_reference`` does it once it is handed a ``target``.
        """
        ctx = dict(context)
        for key, value in self.state.planner_context().items():
            ctx.setdefault(key, value)
        try:
            return self.language.understand(message, context=ctx or None)
        except Exception as exc:       # pragma: no cover - never break a chat
            return None

    # ------------------------------------------------------------ classifying
    def _classify(self, message: str, understanding: Any) -> Tuple[str, str]:
        """Mode and the one-line reason for it.

        Order matters and is the whole design: a revision outranks a decision,
        a hedge outranks a decision, and an explicit commit outranks everything.
        """
        text = " ".join((message or "").split())
        if not text:
            return "casual", "empty message"
        low = text.lower()
        short = len(text.split()) <= 6

        if _DEBUG.search(low):
            return "debug", "the user reports something is broken"
        if _INTERRUPT.search(low) and (self.state.decided or self.state.project):
            # "wait, before building, ..." is not a commit, and it is checked
            # above the build rule on purpose: a user who interrupts to ask
            # something has postponed the build, and honouring the commit in the
            # same sentence would build what they just paused.
            if "explain" in low:
                return "explain", "the user interrupted to ask for an explanation"
            return "question", "the user paused the build to ask something"
        if _OPEN_GAME_DISCUSSION.fullmatch(text):
            return "plan", "the user wants to discuss a game idea"
        if _BUILD_NOW.search(low) and not _REVISION.search(low) \
                and not _INTENT_ONLY.search(low) \
                and not _PRONOUN_PROPERTY.search(low):
            # "make it stronger" matches the build pattern's "make it", but it
            # is a property change on an existing thing, not a request to build
            # -- the same shape as "make it a robot instead", which the revision
            # rule already catches.  Checked here so the pronoun handler below
            # can resolve it (or ask, when the cast is ambiguous).
            return "build", "explicit request to build now"
        if _REVISION.search(low):
            # "actually, make it a robot instead" is a change to the design, not
            # a request to build: it names one property of one thing.
            return "discuss", "a revision of a decision already made"
        if _HEDGE.search(low):
            # Checked before the specification test, because "maybe the villain
            # is a dragon?" is concrete *and* hedged, and the hedge is the part
            # that decides whether it may be treated as a commitment.
            return "brainstorm", "hedged: a possibility, not a commitment"
        # Only an explicit new game request uses the bounded definition-based
        # defense reader here. It runs on the original text: the older spelling
        # layer can otherwise turn "opponents men" into "opponents menu".
        if re.match(r"^(?:(?:please|can you|could you)\s+)*(?:make|build|create|develop|generate)\s+", low) and re.search(r"\bgame\b", low):
            from ..nlp.definitions import interpret_building_defense
            try:
                if interpret_building_defense(text):
                    return "build", "explicit game request with a recognized defense goal"
            except (OSError, UnicodeError, ValueError):
                # Missing or invalid reference files do not break other chat.
                pass
        task_now = getattr(understanding, "task", "chat") if understanding else "chat"
        # A turn that adds, changes, removes or equips a villain is a change to
        # the design whatever the LUE's task field says: "Add a robot villain."
        # is read as ``modify_project`` with no skills, and the generic reader
        # would otherwise file it as banter while the extractor added a villain.
        # Classifier and memory must agree about what a turn did.
        if self._speaks_about_a_villain(text):
            return "discuss", "a change to the game's cast"
        flat = _flatten(low)
        # A greeting contains no content terms at all.  Checked before the LUE's
        # task, because a stretched-out greeting ("Brooo yoooooo") is read as a
        # low-confidence modification once a project is in context.
        if len(text.split()) <= 5 and not _CONTENT_TERMS.search(flat):
            return "casual", "greeting or acknowledgement: no content terms"
        # A sentence whose form *states what something is* records a decision.
        # The LUE reads "the villain should be a dragon" as chat because it has
        # no verb it recognises, so the decision patterns are consulted here --
        # the same patterns the memory step uses, so the two cannot disagree
        # about what counts as a decision.
        if _COPULA.search(text) or _SETTING_A.search(text):
            return "discuss", "states what part of the design is"
        if text.strip().endswith("?") and (
                _PROJECT_QUESTION.search(low)
                or (self.state.project and not _SPECIFIC.search(low))):
            # "What should its special ability be?" is a question about the
            # game under discussion.  The LUE reads it as explain-with-a-build;
            # here it stays a question, and the answer is a design answer about
            # the project, not an explanation of a concept.
            return "question", "a question about the project under discussion"
        if task_now == "modify_project" and self.state.project \
                and _ACTION_NOUNS.search(low):
            # "Add quests." is a change to the design, and the LUE says so.  It
            # used to fall through to "Got it.", which is the robotic tell: the
            # user named a part of their game and got an acknowledgement that
            # named nothing.  The part is recorded by _update_topic; this is the
            # reply that says which part it was.
            added = _named_part(message)
            if added:
                return "discuss", f"adds {added} to the design"
        if task_now == "chat" and not _SPECIFIC.search(low) \
                and not _ACTION_NOUNS.search(low):
            # The LUE found no task in it, so it is talk, not a request.  Not
            # restricted to a word list: "nice one" and "haha" are conversation,
            # and a list of greetings would keep needing new entries.
            return "casual", "the LUE found no task in this turn"
        if re.search(r"\b(?:want|wanna|need|hoping|planning)\b[^.?!]*"
                     r"\b(?:game|app|project|thing)\b", low) \
                or _WANT_A_GAME.search(low):
            # "I want to make a game" states an *intention* with no content.
            # That is the start of a plan, not a build and not a decision:
            # nothing has been named that could be built, so asking is the
            # honest reply.
            return "plan", "the user wants to make something, but has not said what"
        # The LUE reads any short fragment as a modification when a project is
        # in context, at 0.55 confidence -- "haha nice", "ok cool" and "make it
        # faster" all get the same intent and differ only in that number.  Its
        # own floor for acting on an intent is ``intent_floor``, so a reading at
        # or below it is a guess, and a guess is not a request.
        floor = getattr(getattr(self.language, "policy", None), "intent_floor", 0.5)
        confidence = 1.0
        if understanding is not None:
            confidence = float(getattr(understanding.confidence, "intent", 1.0))
        if task_now in ("build_game", "build_ui", "modify_project") \
                and confidence <= floor + 1e-9 \
                and not _REVISION.search(low) and not _SPECIFIC.search(low):
            return "casual", (f"a guess, not a request (intent {confidence:.2f} "
                              f"<= floor {floor})")
        if _DECIDES_A_PART.search(low):
            return "discuss", "a decision about part of the design"
        task = getattr(understanding, "task", "chat") if understanding else "chat"
        if task == "explain":
            # The LUE's own reading outranks a keyword match here: "explain how
            # jumping works" contains "jumping", and treating that as a
            # specification would answer a question with an acknowledgement.
            return "explain", "the LUE read this as a question"
        implied = list(getattr(understanding, "implied_skills", []) or [])
        if _SPECIFIC.search(low) or (implied and _ACTION_NOUNS.search(low)):
            if not self.state.project and not self.state.decided:
                return "discuss", "names concrete parts of a game idea"
            return "discuss", "adds detail to the game under discussion"
        return "casual", f"nothing to act on (LUE task={task_now})"

    # -------------------------------------------------------------- memory
    def _update_topic(self, message: str, understanding: Any,
                      turn: ConversationTurn) -> None:
        """Track the project and topic, and notice a change of subject."""
        genres = _genres()
        named = ""
        low = message.lower()
        for genre in genres:
            if re.search(rf"\b{re.escape(genre)}\b", low):
                named = genre
                break
        if not named:
            for word in ("adventure", "rpg", "maze", "space", "horror",
                         "racing", "quiz", "tower defence", "battle"):
                if re.search(rf"\b{re.escape(word)}\b", low):
                    named = word
                    break
        if named and named != self.state.project:
            if self.state.project:
                # A change of subject is recorded, not erased: "you were talking
                # about a platformer" stays answerable.
                turn.trace.append(
                    f"topic change: {self.state.project} -> {named}")
                self.state.memory.remember(
                    "fact", "earlier the conversation was about "
                             f"{_with_article(self.state.project)}",
                    source_text=message, importance=0.3)
            self.state.project = named
            self.state.topic = named
            self.state.memory.remember(
                "topic", f"the game under discussion is {_with_article(named)}",
                source_text=message, importance=0.9, turn=turn.turn,
                slot="project", value=named)
            turn.remembered.append(self.state.memory.records[-1])
        elif named and named == self.state.project:
            self.state.topic = named

        # What the user said about the project they are describing, kept as the
        # project's own facts.  "a platformer with jumping" and "an adventure
        # game with quests" both need their parts to survive to the build turn;
        # the genre alone is a shell.
        if self.state.project:
            for word, claim in _PROJECT_PARTS.items():
                if re.search(rf"\b{re.escape(word)}\b", low) \
                        and not any(word in (r.text or "")
                                    for r in self.state.decided):
                    self.state.memory.remember(
                        "fact", f"the {self.state.project} has {word}",
                        source_text=message, importance=0.6,
                        turn=turn.turn, project=self.state.project)

    def _extract_decisions(self, message: str, understanding: Any,
                           turn: ConversationTurn) -> None:
        """Record a confirmed choice, superseding the one it replaces.

        Only *unhedged* statements become decisions.  "maybe the villain is a
        dragon" is an idea, and an idea that became a decision would let a
        build start from something the user never agreed to.
        """
        if _HEDGE.search(message):
            return
        low = message.lower()
        for pattern in (_SETTING_A, _COPULA):
            for match in pattern.finditer(message):
                slot_raw = match.group("slot").strip().lower()
                value = match.group("value").strip().lower()
                slot = _SLOT_ALIASES.get(slot_raw)
                if slot is None and slot_raw in _PRONOUN_SLOTS:
                    # "make it a robot instead" revises whatever the
                    # conversation's current target is -- not a setting called
                    # "it".  The target comes from the state, so this needs no
                    # new reference resolution of its own.
                    target = self.state._current_target()
                    if not target:
                        turn.trace.append(
                            f"pronoun {slot_raw!r} has no antecedent in "
                            f"this conversation")
                        continue
                    slot = f"role:{target}"
                    turn.trace.append(f"pronoun resolved to {target!r}")
                if slot is None:
                    # "make the villain a dragon" and "the villain is a dragon"
                    # are the same slot; "make the sky purple" is a different
                    # one, and is kept as a named slot rather than dropped.
                    if not slot_raw:
                        continue
                    slot = f"setting:{slot_raw}"
                if not value or value in _ROLE_NOUNS:
                    continue
                self._record_decision(slot, value, message, turn)

    # ------------------------------------------------------------- villains
    def _speaks_about_a_villain(self, text: str) -> bool:
        """True when the turn names or changes an antagonist."""
        states_villains = bool(self.state.villains)
        if states_villains and _PRONOUN_PROPERTY.search(text or ""):
            return True
        for pattern in (_ADD_VILLAIN, _REMOVE_VILLAIN, _GIVE_ABILITY,
                        _GIVE_HEALTH, _MAKE_BOSS, _CHANGE_KIND):
            if pattern.search(text or ""):
                return True
        return False

    def _extract_villains(self, message: str, understanding: Any,
                          turn: ConversationTurn) -> None:
        """Read a turn for villain identity, properties and revisions.

        Runs before :meth:`_extract_decisions` and claims the turns it
        understands, so a property of one villain is never written to the shared
        ``role:villain`` slot.  A turn it does not understand is left for the
        generic reader, which is what keeps every Patch 1 conversation working:
        single-villain phrasing is still the generic path until a second villain
        exists.
        """
        from .identity import identity_for, kind_of, make_slot, normalise_identity

        state = self.state

        # ---- a new villain ------------------------------------------------
        added = _ADD_VILLAIN.search(message)
        if added and self._is_a_suggestion(message):
            # A question or a hedge is a possibility, not a commitment.  The
            # idea path records it; nothing is added to the cast.
            turn.trace.append("villain mention is a suggestion, not a decision")
            return
        if added:
            kind = kind_of(next((g for g in (added.group("kind"),
                                             added.group("kind2"),
                                             added.group("kind3")) if g), ""))
            villain = self._add_villain(kind or "villain", message, turn)
            turn.trace.append(f"villain added: {villain.identity} ({villain.kind})")
            return

        # ---- a villain removed --------------------------------------------
        removed = _REMOVE_VILLAIN.search(message)
        if removed and state.villains:
            kind = kind_of(next((g for g in (removed.group("kind"),) if g), ""))
            villain, reason = state.resolve_villain(kind)
            if villain is None:
                turn.trace.append(f"villain removal not resolved: {reason}")
                turn.ambiguous = reason
                return
            state.remove_villain(villain.identity)
            for record in state.memory.by_slot(villain.slot):
                if record.current:
                    record.kind = "superseded"
                    record.superseded_by = "removed"
            if len(state.villains) == 1:
                # Back to a single villain: the shared slot is meaningful again,
                # and without it a Patch 1 style follow-up would see no villain.
                survivor = state.villains[0]
                self._record_decision("role:villain", survivor.kind, message, turn)
            turn.trace.append(f"villain removed: {villain.identity}")
            turn.removed_villains.append(villain.identity)
            return

        # ---- a property change whose subject is a pronoun ------------------
        # "Make it stronger." has no kind in it.  It resolves against the
        # villain the conversation is currently discussing, and when that is
        # ambiguous the reply asks -- guessing here would modify the wrong
        # antagonist, and a wrong modification is worse than a question.
        pronoun = _PRONOUN_PROPERTY.search(message)
        if pronoun and state.villains:
            villain = state.villain(state.active_villain) \
                if state.active_villain else state.sole_villain
            if villain is None:
                turn.ambiguous = (f"there are {len(state.villains)} villains "
                                  f"({', '.join(v.kind for v in state.villains)})")
                return
            adj = (pronoun.group("adj") or "").lower()
            prop = (pronoun.group("prop") or "").lower()
            if adj in ("stronger", "tougher", "harder"):
                villain.health = max(villain.health or 3, 1) + 1
                self._remember_property(villain, "health", str(villain.health),
                                        message, turn)
                turn.trace.append(f"villain {villain.identity}: stronger")
                return
            if adj in ("weaker",):
                villain.health = max((villain.health or 3) - 1, 1)
                self._remember_property(villain, "health", str(villain.health),
                                        message, turn)
                return
            if adj in ("faster", "slower"):
                base = villain.speed or 55.0
                villain.speed = base * (1.5 if adj == "faster" else 0.6)
                self._remember_property(villain, "speed",
                                        f"{villain.speed:.0f}", message, turn)
                return
            unit = (pronoun.group("unit") or "").lower()
            raw = pronoun.group("value")
            if raw and unit:
                villain.health = int(raw)
                self._remember_property(villain, "health", raw, message, turn)
                turn.trace.append(f"villain {villain.identity}: health={raw}")
                return
            if prop == "health":
                turn.ambiguous = ("which villain, and how much health? "
                                  f"({', '.join(v.kind for v in state.villains)})")
                return
            if prop == "ability":
                turn.ambiguous = ("which villain, and which ability? "
                                  f"({', '.join(v.kind for v in state.villains)})")
                return
            turn.trace.append(f"pronoun property change on {villain.identity}")

        # ---- a kind change (identity stays) -------------------------------
        changed = _CHANGE_KIND.search(message)
        if changed and state.villains:
            old = kind_of((changed.group("old") or changed.group("old2") or ""))
            new = kind_of((changed.group("new") or changed.group("new2") or ""))
            villain, reason = state.resolve_villain(old)
            if villain is None:
                turn.trace.append(f"kind change not resolved: {reason}")
                turn.ambiguous = reason
                return
            state.active_villain = villain.identity
            previous = villain.kind
            villain.kind = new
            # The identity is *not* touched: this is the same antagonist with a
            # different appearance, and renaming it would orphan its other
            # decisions and let a later "the ghost" collide with a real one.
            self._remember_property(villain, "kind", new, message, turn)
            turn.trace.append(
                f"villain {villain.identity}: kind {previous} -> {new}")
            return

        # ---- "the dragon is the final boss" -------------------------------
        boss = _MAKE_BOSS.search(message)
        if boss and state.villains:
            villain, reason = state.resolve_villain(kind_of(boss.group("kind")))
            if villain is None:
                turn.ambiguous = reason
                return
            for other in state.villains:
                other.final_boss = False
            villain.final_boss = True
            state.active_villain = villain.identity
            self._remember_property(villain, "role", "final boss", message, turn)
            turn.trace.append(f"villain {villain.identity}: final boss")
            return

        # ---- health ------------------------------------------------------
        health = _GIVE_HEALTH.search(message)
        if health:
            villain, reason = state.resolve_villain(kind_of(
                health.group("kind") or health.group("kind2") or ""))
            if villain is None:
                turn.ambiguous = reason
                return
            value = int(health.group("value") or health.group("value2"))
            state.active_villain = villain.identity
            villain.health = value
            self._remember_property(villain, "health", str(value), message, turn)
            turn.trace.append(f"villain {villain.identity}: health={value}")
            return

        # ---- ability -----------------------------------------------------
        ability = _GIVE_ABILITY.search(message)
        if ability:
            villain, reason = state.resolve_villain(kind_of(
                ability.group("kind") or ability.group("kind2") or ""))
            if villain is None:
                turn.ambiguous = reason
                return
            raw = (ability.group("value") or ability.group("value2") or "")
            value = _ability_name(raw)
            replaced = _INSTEAD_OF.search(message)
            if replaced and not (villain.ability or "").startswith(value):
                turn.trace.append(
                    f"villain {villain.identity}: ability {villain.ability!r} "
                    f"replaced by {value!r}")
            state.active_villain = villain.identity
            villain.ability = value
            self._remember_property(villain, "ability", value, message, turn)
            turn.trace.append(f"villain {villain.identity}: ability={value}")
            return

        # ---- a bare kind mention, for context -----------------------------
        # Nothing to change, but remembering "which villain is being talked
        # about" is what lets the *next* turn's "make it stronger" resolve.
        mentioned = _ANY_KIND.search(message)
        if mentioned and state.villains:
            villain, _ = state.resolve_villain(kind_of(mentioned.group("kind")))
            if villain is not None:
                state.active_villain = villain.identity

    @staticmethod
    def _is_a_suggestion(message: str) -> bool:
        """True when a villain phrase is being floated rather than decided."""
        text = (message or "").strip()
        if text.endswith("?"):
            return True
        return bool(_HEDGE.search(text.lower()))

    def _add_villain(self, kind: str, message: str,
                     turn: ConversationTurn) -> Any:
        """Create one villain, with an identity that no other villain holds."""
        from .identity import identity_for, kind_of
        from .conversation import Villain

        state = self.state
        identity = identity_for(kind, [v.identity for v in state.villains])
        villain = Villain(identity=identity, kind=kind_of(kind),
                          source_text=message, created=turn.turn)
        state.add_villain(villain)
        # Deliberately *not* setting ``active_villain``: adding a villain does
        # not make it the one the conversation is about.  If it did, "add a
        # robot, add a dragon, make it stronger" would silently strengthen the
        # dragon, and the user would be right to call that arbitrary.  Focus is
        # established by a turn that actually discusses one villain.

        # The first villain also occupies the single-villain slot, so every
        # Patch 1 conversation and every single-villain planner path keeps
        # working without knowing identities exist.
        if len(state.villains) == 1:
            self._record_decision("role:villain", villain.kind, message, turn)
        else:
            self._record_decision(villain.slot, villain.kind, message, turn)
            # Once there are two, the shared slot can no longer speak for "the
            # villain": it would name whichever was added first and quietly
            # disagree with the per-identity records.  Retired, not deleted --
            # an older conversation can still read what it said.
            self._retire_shared_villain_slots()
        turn.added_villains.append(identity)
        return villain

    def _retire_shared_villain_slots(self) -> None:
        """Stop the single-villain slots from claiming to speak for the cast.

        With one villain they are a convenience.  With two they are a lie: a
        reader would take "villain is robot" as the project's villain when the
        project has a robot and a dragon.  The records are superseded rather
        than removed, so the history stays readable.
        """
        for record in self.state.memory.records:
            if not record.current:
                continue
            if record.slot == "role:villain" or \
                    record.slot.startswith("role:villain."):
                record.kind = "superseded"
                record.superseded_by = "identity-specific"

    def _remember_property(self, villain: Any, prop: str, value: str,
                           message: str, turn: ConversationTurn) -> None:
        """Store one property of one villain under that villain's own slot."""
        slot = f"{villain.slot}.{prop}"
        previous = self.state.memory.current_value(slot)
        item = self.state.memory.remember(
            "decision", f"the {villain.kind} villain's {prop} is {value}",
            source_text=message, slot=slot, value=value, confirmed=True,
            importance=0.95, turn=turn.turn, project=self.state.project)
        if previous is not None:
            self.state.memory.supersede(previous, item)
        turn.remembered.append(item)
        # A single-villain conversation keeps the shared slot in step, so the
        # planner's existing single-villain path still sees the ability.
        if len(self.state.villains) == 1:
            shared = f"role:villain.{prop}"
            old = self.state.memory.current_value(shared)
            shared_item = self.state.memory.remember(
                "decision", f"villain {prop} is {value}", source_text=message,
                slot=shared, value=value, confirmed=True, importance=0.9,
                turn=turn.turn, project=self.state.project)
            if old is not None:
                self.state.memory.supersede(old, shared_item)
            turn.remembered.append(shared_item)

    def _record_decision(self, slot: str, value: str, message: str,
                         turn: ConversationTurn) -> None:
        memory = self.state.memory
        previous = memory.current_value(slot)
        if previous is not None and (previous.value or "").lower() == value:
            turn.trace.append(f"decision unchanged: {slot} = {value}")
            return
        item = memory.remember(
            "decision", f"{slot.split(':', 1)[-1]} is {value}",
            source_text=message, slot=slot, value=value, confirmed=True,
            importance=0.95, turn=turn.turn,
            # Stamped with the project it was decided for, so the same decision
            # does not silently become a requirement of a different game later.
            project=self.state.project)
        if previous is not None:
            # The revision, not an addition.  Keeping both as *current* is the
            # failure the brief names: two villains, and no way to know which
            # one the project has.
            memory.supersede(previous, item)
            turn.trace.append(
                f"decision replaced: {slot} {previous.value} -> {value}")
            removed = _SETTING_A.sub("", "")  # no-op, kept for clarity
            del removed
        else:
            turn.trace.append(f"decision recorded: {slot} = {value}")
        turn.remembered.append(item)

    def _extract_ideas(self, mode: str, message: str, understanding: Any,
                       turn: ConversationTurn) -> None:
        """Record a possibility as an idea.

        Ideas are marked ``confirmed=False`` and are never eligible to start a
        build.  They exist so Boxz can say "you mentioned a maze earlier"
        without having treated that mention as a commitment.
        """
        if mode != "brainstorm":
            return
        item = self.state.memory.remember(
            "idea", message.strip().rstrip("?."),
            source_text=message, confirmed=False, importance=0.4,
            turn=turn.turn)
        turn.remembered.append(item)
        turn.trace.append("recorded as an idea, not a decision")

    def _extract_preferences(self, message: str,
                             turn: ConversationTurn) -> None:
        """How the user wants things, stated without a build request."""
        low = message.lower()
        for pattern, label in (
                (r"\b(?:keep (?:it|things) )?(2d|3d)\b", "{}"),
                (r"\bsingle file\b", "single file"),
                (r"\bno sound\b|\bno audio\b|\bsilent\b", "no audio"),
                (r"\b(?:dark|neon|retro)\b", "dark arcade look"),
                (r"\b(?:candy|pastel|cute)\b", "candy look"),
                (r"\b(?:hard|difficult)\b", "hard difficulty"),
                (r"\b(?:easy|casual|relaxing)\b", "easy difficulty"),
                (r"\bmobile\b|\btouch\b", "touch controls")):
            match = re.search(pattern, low)
            if not match:
                continue
            text = label.format(match.group(1)) if "{}" in label else label
            if any(p.text == text for p in self.state.preferences()):
                continue
            item = self.state.memory.remember(
                "preference", text, source_text=message, importance=0.7,
                turn=turn.turn, project=self.state.project)
            turn.remembered.append(item)

    def _extract_questions(self, understanding: Any,
                           turn: ConversationTurn) -> None:
        """Keep a question Boxz asked, so it is not lost when the user moves on.

        Only a question that is actually going to be asked is recorded.  A
        clarification attached to a casual turn is not shown to the user, so
        remembering it as open would leave the state asking a question nobody
        ever saw.
        """
        if (understanding is None or turn.mode == "casual" or
                "saved the stated game idea without starting a build" in turn.trace):
            return
        clarification = getattr(understanding, "clarification", None)
        question = getattr(clarification, "question", "") if clarification else ""
        if not question:
            return
        if any(q.text == question for q in self.state.open_questions):
            return
        item = self.state.memory.remember(
            "question", question, source_text=getattr(understanding,
                                                      "raw_input", ""),
            importance=0.8, turn=turn.turn)
        turn.remembered.append(item)

    def _edit_design_note(self, turn: ConversationTurn, message: str,
                          edit: tuple) -> ConversationTurn:
        # Interpret the replacement itself, not the surrounding edit command.
        # Both definition matches and language relationships remain suggestions.
        replacement = edit[2] if edit[0] in ("replace", "change") else None
        reading, language = None, None
        if replacement and replacement.strip():
            try:
                from ..nlp.definitions import interpret_request
                reading = interpret_request(replacement.strip())
            except (OSError, UnicodeError, ValueError):
                turn.trace.append("replacement definition reference unavailable or invalid")
            parsed = self._understand(replacement.strip(), {})
            if hasattr(parsed, "to_dict"):
                language = parsed.to_dict(include_trace=False)
        turn.text = self.state.design.edit_note(*edit, turn.turn,
                                                reading=reading, language=language)
        turn.design_notebook = self.state.design.to_dict()
        turn.mode = self.state.mode = "discuss"
        turn.stage = self.state.stage = "specifying" if self.state.design.active else "opening"
        turn.action = "proceed"
        turn.trace.append("explicit design note edit; no game built")
        self.state.memory.add_turn("user", message)
        self.state.memory.add_turn("assistant", turn.text)
        self.state.next_action = "continue the discussion"
        return turn

    def _review_contracts(self, turn: ConversationTurn, message: str,
                          skill_ids: List[str]) -> ConversationTurn:
        from ..plan.contract_review import inspect_contracts, render_contracts
        from ..skills.registry import SkillRegistry
        registry = getattr(self.planner, "registry", None)
        if registry is None:
            registry = SkillRegistry.from_directory()
        turn.contract_report = inspect_contracts(registry, skill_ids)
        turn.design_notebook = self.state.design.to_dict()
        turn.mode = self.state.mode = "discuss"
        turn.stage = self.state.stage = "specifying" if self.state.design.active else "opening"
        turn.action = "proceed"
        turn.text = render_contracts(turn.contract_report)
        turn.trace.append("checked declared manifest contracts; no code executed")
        self.state.memory.add_turn("user", message)
        self.state.memory.add_turn("assistant", turn.text)
        self.state.next_action = "continue the discussion"
        return turn

    def _review_design(self, turn: ConversationTurn, message: str, action: str) -> ConversationTurn:
        from ..plan.game_specification import (make_specification, assess_skills,
                                               render_spec, render_assessment)
        design = self.state.design
        turn.mode = self.state.mode = "discuss"
        turn.stage = self.state.stage = "specifying" if design.active else "opening"
        turn.action = "proceed"
        if not design.active:
            turn.text = "I have no game-design notes yet. Describe your game first."
        elif action == "show":
            design.presented_revision = design.revision
            turn.game_specification = make_specification(design.to_dict())
            turn.text = render_spec(turn.game_specification)
        elif action == "history":
            turn.game_specification = make_specification(design.to_dict())
            history = turn.game_specification['note_history']
            if history:
                lines = ['Withdrawn design notes (history, not active requirements):']
                lines.extend(f"- note-{note['revision']} (withdrawn in revision {note.get('withdrawn_by')}): {note['text']}"
                             for note in history)
                turn.text = "\n".join(lines)
            else:
                turn.text = "There are no withdrawn design notes in this notebook."
        elif action == "confirm":
            if design.presented_revision != design.revision:
                turn.text = "Please use 'show game specification' and review the current notes before confirming."
            else:
                design.confirmed_revision = design.revision
                turn.game_specification = make_specification(design.to_dict())
                turn.text = ("Confirmed your source notes for this revision. This does not verify my interpretation or skill support, "
                             "and it does not start a build. You can still change the design.")
        else:
            turn.game_specification = make_specification(design.to_dict())
            from ..skills.registry import SkillRegistry
            registry = getattr(self.planner, "registry", None)
            if registry is None:
                registry = SkillRegistry.from_directory()
            turn.skill_assessment = assess_skills(turn.game_specification, registry)
            turn.text = render_assessment(turn.skill_assessment)
        turn.design_notebook = design.to_dict()
        turn.trace.append("reviewed design evidence without executing skills")
        self.state.memory.add_turn("user", message)
        self.state.memory.add_turn("assistant", turn.text)
        self.state.next_action = "continue the discussion"
        return turn

    # ---------------------------------------------------------------- acting
    def _act(self, message: str, understanding: Any, mode: str,
             turn: ConversationTurn, context: Dict[str, Any]) -> Tuple[str, str]:
        """What the turn does, and what to say."""
        if mode == "build":
            # A commit is handled before the clarification check: the LUE reads
            # "build it" as an unresolved "it" and offers to ask about it, but
            # this layer already knows what "it" is.  Asking the user to repeat
            # what they just built up over four turns is the exact failure the
            # conversation state exists to prevent.
            return self._build(message, turn, context)

        if _OPEN_GAME_DISCUSSION.fullmatch(message):
            return "proceed", "Sure! What kind of game do you want to make?"
        if re.search(r"\b(?:didn'?t|did not|haven'?t|have not)\s+(?:even\s+)?(?:tell|say|describe)\b.*\b(?:what|game|idea)\b", message, re.I):
            return "proceed", "You're right—tell me what you want the game to be, and I won't start building yet."
        if ("saved the stated game idea without starting a build" in turn.trace
                and turn.design_notebook):
            if re.search(r"\btower[ -]defen[cs]e\b", message, re.I) and re.search(r"\b(?:i|me|player)\b[^.?!]{0,50}\benemy\b", message, re.I):
                return "proceed", ("I've saved your idea for a tower-defense game where you are the enemy. "
                                   "What would you control as the enemy, and what would you be trying to do?")
            return "proceed", ("I've saved that game idea in your words. "
                               "What would you like the player to do?")
        if turn.design_notebook and turn.design_notebook.get("notes"):
            notes = [n for n in turn.design_notebook["notes"] if not n.get("withdrawn")]
            if (notes and notes[-1].get("turn") == turn.turn and
                    "design notebook responds to an otherwise-casual statement" in turn.trace):
                return "proceed", ("I've saved that in the game-design notes. "
                                   "I can remember the wording, but the design and "
                                   "skill support have not been fully verified yet.")
            if re.search(r"\b(?:what|how|why|when|where|who|which|does|do|can|is|are|summari[sz]e|describe)\b", message, re.I):
                from ..plan.game_specification import _words
                query = _words(message)
                ranked = [(len(query & _words(note['text'])), index, note)
                          for index, note in enumerate(notes)]
                matches = sorted((item for item in ranked if item[0]), key=lambda item: (-item[0], item[1]))[:5]
                general = bool(re.search(r"\b(?:game|design)\b", message, re.I))
                if matches or general:
                    chosen = sorted(matches, key=lambda item: item[1]) if matches else [(0, i, n) for i, n in enumerate(notes[:5])]
                    current_damage = next((a for a in reversed(turn.design_notebook["attributes"])
                                           if a.get("key") == "bullet_damage" and a.get("current")), None)
                    latest = (f" Your latest stated bullet damage is {current_damage['value']}."
                              if current_damage and re.search(r"\b(?:bullet|damage)\b", message, re.I) else "")
                    if chosen:
                        excerpts = " ".join(f"[note-{note['revision']}] {note['text']}" for _, _, note in chosen)
                        return "proceed", ("Here are potentially relevant design notes in your words (older notes may be revised): " +
                                           excerpts + latest +
                                           " These are word matches, not a verified answer; please clarify anything missing.")
                    return "proceed", "There are no active design notes to answer from yet. Please describe the game."

        clarification = getattr(understanding, "clarification", None)
        # A turn that *states a decision* is not asking for help: "the villain is
        # a dragon" has no action verb, so the LUE offers an open "tell me a bit
        # more".  The decision has already been extracted by this point, so
        # asking would ignore what the user just said.
        decided_this_turn = any(m.kind in ("decision", "idea")
                                for m in turn.remembered)
        # A casual turn never asks.  "Brooo yoooooo" reaches here as an unknown
        # word and would otherwise be met with "is Brooo a name you want me to
        # keep?" -- an interrogation in reply to a hello.
        if mode == "casual":
            # Banter is not a request.  Asking "what is haha?" of a laugh would
            # turn every friendly turn into an interrogation, which is worse
            # than missing a meaning the user did not intend.
            turn.trace.append("casual turn: the clarification is not asked")
            return "chat", self._casual_reply(message)

        if turn.ambiguous:
            # A pronoun this layer cannot resolve is a more specific question
            # than the LUE's "which part of the project", and it is the one the
            # user can actually answer.  Asked before the generic clarification
            # so the reply names the villains, not the whole project.
            reason = turn.ambiguous
            reason = reason[0].upper() + reason[1:] if reason else ""
            return "ask", (f"Which villain do you mean? {reason}. "
                           f"I have not changed anything.")
        if clarification is not None and not decided_this_turn \
                and _is_a_question(clarification, mode):
            turn.trace.append("the LUE asked a question; nothing may build")
            return "ask", clarification.question

        if mode in ("casual",):
            return "chat", self._casual_reply(message)

        # discuss / brainstorm / explain / question / research / debug:
        # acknowledged, remembered, and deliberately not built.
        return "proceed", self._discuss_reply(mode, turn)

    def _build(self, message: str, turn: ConversationTurn,
               context: Dict[str, Any]) -> Tuple[str, str]:
        """Hand the decision to the existing planner, with the conversation.

        "build it" carries no content of its own; what makes it actionable is
        the conversation.  The target and the confirmed decisions are passed as
        context, and the sentence handed to the planner is the user's words plus
        what the conversation settled on -- never the bare "it".
        """
        if self.planner is None:
            # The decision itself still resolves whatever was open: the user
            # answered by deciding.
            for question in self.state.open_questions:
                self.state.memory.resolve_question(question, "the user decided")
            return "chat", ("I would build that, but no planner is available "
                            "in this session.")
        bare_it = re.fullmatch(r"(?:ok[,\s]*|so[,\s]*|alright[,\s]*)?"
                               r"(?:build|make|create)\s+it\.?",
                               message.strip(), re.I)
        # The chat app retains the unabridged city request through the format
        # choice. The generic dialogue summary may otherwise forget "GTA" or
        # even fail to establish a project, causing "build it" to misroute.
        city_request = getattr(self.planner, "_city_chat_request", "")
        if bare_it and city_request:
            from ..plan.gta_city import matches as matches_city
            if matches_city(city_request):
                message = city_request
                bare_it = None
                turn.trace.append("city request restored from the format-choice context")
        if bare_it and not self.state.project and not self.state.decided and not self.state.design.active:
            # "build it" with nothing yet to build.  Ask, and say what is
            # missing rather than inventing a project.
            turn.trace.append("'it' has no antecedent; nothing to build yet")
            return "ask", "Build what, exactly? Tell me the kind of game first."
        if bare_it and self.state.project:
            # "build it" expands to what the conversation has actually settled
            # on -- the genre plus every confirmed decision.  Without this the
            # planner is handed a sentence whose only object is "it", which it
            # resolves to nothing.
            summary = self._build_text(message, self._confirmed_requirements())
            turn.trace.append(f"'it' expanded from the conversation: {summary}")
            message = summary
        ctx = dict(context)
        ctx.update(self.state.planner_context())
        if self.state.design.active:
            ctx["game_design"] = self.state.design.to_dict()
        if turn.definition_reading is not None:
            ctx["definition_reading"] = turn.definition_reading
        if self.state.villains:
            # The cast goes to the planner as structured data.  The phrase list
            # below is still built, because a single villain is expressed that
            # way throughout Patch 1, but a second villain cannot be: two prose
            # lines ("villain is robot", "villain is dragon") are ambiguous by
            # construction and would collapse onto one slot again at the
            # boundary this patch exists to fix.
            ctx["villains"] = [v.to_dict() for v in self.state.villains]
        requirements = self._confirmed_requirements()
        if requirements:
            # The build is of *this conversation's* design, not of the bare
            # sentence.  Stated as a list so the planner (and a reader) can see
            # exactly what was confirmed.
            ctx["confirmed_requirements"] = requirements
        task_state = self._task_state(message, requirements)
        if task_state is not None:
            ctx["task_state"] = task_state.to_dict()
        try:
            reply = self.planner.handle(self._build_text(message, requirements),
                                        ctx)
        except Exception as exc:       # pragma: no cover - never break a chat
            turn.trace.append(f"planner raised {type(exc).__name__}: {exc}")
            return "chat", ("I could not start the build: "
                            f"{type(exc).__name__}: {exc}")
        turn.reply = reply
        if getattr(reply, "game_review", None):
            turn.game_specification = reply.game_review.get("specification")
            turn.skill_assessment = reply.game_review.get("skill_assessment")
        if getattr(reply, "outcome", "") == "unsupported":
            if self.state.design.active:
                self.state.stage = turn.stage = "specifying"
            turn.trace.append("recognized request, but no matching reviewed build is available")
            return "chat", getattr(reply, "text", "")
        for question in self.state.open_questions:
            self.state.memory.resolve_question(question, "the build started")
        if not getattr(reply, "handled", False):
            # "answer" means the planner declined to treat this as a build.
            turn.trace.append(f"planner declined: {getattr(reply, 'outcome', '')}")
            return "chat", (getattr(reply, "text", "") or
                            "I did not read that as something to build.")
        self.state.memory.add_turn("user", self._build_text(message, requirements))
        self.state.memory.add_turn("assistant", getattr(reply, "text", ""))
        turn.trace.append(f"planner outcome: {getattr(reply, 'outcome', '')}")
        return "build", getattr(reply, "text", "")

    def _build_text(self, message: str, requirements: Sequence[str]) -> str:
        """The sentence the planner reads.

        The user's own words when they asked for a build; otherwise their words
        plus the decisions the conversation settled on, because "build it" alone
        says nothing about what to build.
        """
        if _BUILD_NOW.search(message.lower()) and len(message.split()) > 3:
            return message
        if requirements:
            return f"{message}. {', '.join(requirements)}."
        return message

    def _confirmed_requirements(self) -> List[str]:
        """What the conversation has settled on, as requirement phrases.

        Only decisions that belong to the *current* project are included.  When
        the user changes the subject from an adventure game to a platformer, the
        robot villain they designed for the adventure is not a requirement of the
        platformer -- carrying it over is how a build ends up with a character
        from a different conversation in it.
        """
        out: List[str] = []
        if self.state.project:
            # The project name plus what the conversation said about *it*, so a
            # bare "build it" still knows this is "a platformer with jumping".
            # Without the second clause the genre arrives and its parts do not,
            # and the plan is a genre-shaped shell.
            out.append(f"{_with_article(self.state.project)} game")
        for item in self.state.memory.records:
            if item.kind != "fact" or not item.current:
                continue
            if self.state.project and item.project != self.state.project:
                continue
            if not item.text.startswith("the "):
                continue
            out.append(item.text)
        for item in self.state.decided:
            if item.slot == "project":
                continue
            if self._belongs_to_another_project(item):
                continue
            out.append(item.text)
        for pref in self.state.preferences():
            if self._belongs_to_another_project(pref):
                continue
            out.append(pref.text)
        return out

    def _belongs_to_another_project(self, item: Any) -> bool:
        """True when a decision was made about a project since replaced."""
        project = getattr(item, "project", "") or ""
        return bool(project and self.state.project and project != self.state.project)

    def _task_state(self, message: str, requirements: Sequence[str]) -> Any:
        """Attach the reasoning core's state to a build decision.

        Optional and best-effort: a missing reasoning core must not stop a
        build, and a task state is *context*, not a plan.
        """
        if self.reasoner is None:
            return None
        try:
            state, _reading = self.reasoner.analyse(
                self._build_text(message, requirements),
                context=self.state.planner_context())
            return state
        except Exception:              # pragma: no cover - optional component
            return None

    # --------------------------------------------------------------- replies
    def _casual_reply(self, message: str) -> str:
        low = _flatten(message.lower().strip())
        if re.search(r"\b(?:bye|goodbye|see you|later)\b", low):
            return "Later! Come back when you want to build something."
        if re.search(r"\b(?:thanks|thank you|thx)\b", low):
            return "Any time."
        if re.search(r"\bhow(?:'s| is| are) (?:it going|you)(?: doing)?\b", low):
            return "I'm doing well, thanks for asking! How are you?"
        if re.search(r"\b(?:hi|hey|hello|yoo*|sup|what'?s up)\b", low):
            return "Hey! Good to see you. What's on your mind?"
        if re.search(r"\b(?:nice|awesome|cool|ok|okay|sure|alright|haha|lol)\b", low):
            return "Cool."
        return "Got it."

    def _discuss_reply(self, mode: str, turn: ConversationTurn) -> str:
        """A reply that keeps the discussion going without building.

        Every line here is derived from the state; nothing is a canned
        personality.  Where the conversation has a decision, the reply names it,
        so a revision is visibly acknowledged ("the villain is a robot now").
        """
        state = self.state
        # A turn about a specific villain is answered in villain terms ("the
        # robot villain's ability is laser now"), not with the generic "Got it --
        # villain ability is laser", which is how a two-villain game reads as
        # if it had one.
        villain_reply = self._villain_reply(turn)
        if villain_reply:
            return villain_reply
        changed = [i for i in turn.remembered if i.kind == "decision"]
        superseded = [i for i in state.memory.records
                      if i.kind == "superseded"
                      and i.id in {r.id for r in turn.remembered}
                      or i.superseded_by in {r.id for r in changed}]
        if changed:
            new = changed[-1]
            old = next((i for i in superseded if i.superseded_by == new.id), None)
            if old is not None:
                return (f"Got it -- {new.text} (that replaces {old.text}). "
                        f"Anything else about it?")
            return f"Got it -- {new.text}. Anything else about it?"
        ideas = [i for i in turn.remembered if i.kind == "idea"]
        if mode == "brainstorm" and ideas:
            return (f"Could work. I have not built anything -- want to add "
                    f"detail, or should I start?")
        if turn.ambiguous:
            # A reference this layer cannot resolve must not be guessed at.  The
            # reply names the candidates and asks, which is the only honest
            # answer when "make it stronger" could mean either villain.
            reason = turn.ambiguous
            reason = reason[0].upper() + reason[1:] if reason else ""
            return (f"Which villain do you mean? {reason}. "
                    f"I have not changed anything.")
        if mode == "debug":
            return ("Tell me what is going wrong: what you expected and what "
                    "happened.")
        added = _named_part(turn.message or "")
        if added and mode == "discuss" and self.state.project:
            return (f"Added {added} to the {self.state.project}. Anything else "
                    f"before I build it?")
        if mode in ("explain", "question") and self.state.project:
            return self._design_answer(mode)
        if mode == "plan" and not self.state.project:
            return ("Yooo! What kind of game are you thinking?")
        project = state.project
        if project and mode == "discuss":
            return (f"Adding that to the {project} idea -- say when you want "
                    f"me to build it.")
        return self._design_answer(mode)

    def _villain_reply(self, turn: ConversationTurn) -> str:
        """Say what changed about *which* villain, or nothing at all.

        Derived from the turn's own record of what it did, so the reply cannot
        claim a change the state does not hold.
        """
        state = self.state
        if turn.added_villains:
            villain = state.villain(turn.added_villains[-1])
            if villain is None:
                return ""
            others = [v.kind for v in state.villains if v is not villain]
            if others:
                return (f"Added a {villain.kind} villain ({villain.identity}). "
                        f"That is {len(state.villains)} now: "
                        f"{', '.join(v.kind for v in state.villains)}.")
            return (f"Added a {villain.kind} villain. Anything else about it?")
        if turn.removed_villains:
            remaining = [v.kind for v in state.villains]
            if remaining:
                return (f"Removed the villain from the {state.project}. "
                        f"Still here: {', '.join(remaining)}.")
            return "Removed the villain. Do you want another one?"
        for item in turn.remembered:
            slot = (item.slot or "")
            if ".ability" in slot:
                villain = state.villain(slot.split(".")[0].split(":")[-1])
                if villain is not None:
                    return (f"The {villain.kind} villain's ability is "
                            f"{villain.ability.replace('_', ' ')} now.")
            if ".health" in slot:
                villain = state.villain(slot.split(".")[0].split(":")[-1])
                if villain is not None:
                    return f"The {villain.kind} villain has {villain.health} health."
            if ".kind" in slot:
                villain = state.villain(slot.split(".")[0].split(":")[-1])
                if villain is not None:
                    return (f"Changed it to a {villain.kind}. Its identity is "
                            f"still {villain.identity}.")
            if ".role" in slot:
                bosses = [v for v in state.villains if v.final_boss]
                if bosses:
                    return f"The {bosses[0].kind} villain is the final boss now."
        return ""

    def _design_answer(self, mode: str) -> str:
        """A reply about the design, built from what the conversation settled on.

        Deliberately not a personality: each sentence states something the state
        actually holds, so an answer cannot claim a decision that was never
        made.  Where the conversation has no view, the reply says so and asks --
        which is what a collaborator does, and what a template does not.
        """
        state = self.state
        bits: List[str] = []
        villain = state.slot_value("role:villain")
        hero = state.slot_value("role:hero")
        if villain:
            bits.append(f"the villain is {_with_article(villain)}")
        if hero:
            bits.append(f"the player is {_with_article(hero)}")
        for pref in state.preferences()[:2]:
            bits.append(pref.text)
        project = state.project or "game"
        if bits:
            opening = f"In the {project} we are discussing, " + ", ".join(bits) + "."
        elif state.project:
            opening = f"Nothing about the {project} design is settled yet."
        else:
            opening = "There is no game design settled on yet."
        if not state.project:
            return (opening + " Tell me the kind of game and the main character "
                    "and I can answer properly.")
        if mode == "explain":
            return (opening + " I have not built anything, so this is a design "
                    "answer rather than a description of running code.")
        if mode == "question":
            return (opening + " Nothing is built yet. Want to settle the rest of "
                    "the design, or should I build it and explain as I go?")
        return (opening + " Nothing is built yet. Want to settle the rest of "
                "the design, or should I build it and explain as I go?")

    # ------------------------------------------------------------------ stage
    def _set_stage(self, mode: str) -> None:
        state = self.state
        previous = state.stage
        if mode == "build":
            state.stage = "building"
        elif previous in ("building", "revising") and mode in ("discuss", "debug"):
            # The project exists and the user is changing it.  Read from the
            # previous stage, not from the mode, because the mode is overwritten
            # before this runs.
            state.stage = "revising"
        elif state.decided:
            state.stage = "specifying"
        elif state.topic:
            state.stage = "exploring"
        else:
            state.stage = "opening"

    # ---------------------------------------------------------------- helpers
    def brief(self, query: str = "") -> str:
        """The context block a prompt or a log would include."""
        return self.state.brief(query)

    def reset(self) -> None:
        self.state.reset()
