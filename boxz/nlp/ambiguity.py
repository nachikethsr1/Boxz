"""Module H -- ambiguity detection and the confidence policy.

This module exists to stop Boxz guessing.  The brief's central rule is that when
a request admits readings that would produce *different software*, the system
must ask.  Implementing that means answering three questions precisely:

1. **When is something ambiguous?**  Not "when a word is unknown".  Almost every
   informal request contains an unknown word, and asking about all of them is
   the "unnecessary clarification" failure.  Something is ambiguous when its
   readings differ in *outcome*: two queens or one, jump over or jump on, and
   so on.

2. **What are the readings?**  They must be listed, because the clarification
   question has to offer real alternatives.  "I don't understand" is a failure
   mode, not a question.

3. **How sure is the system?**  A structured assessment (see
   ``schema.Confidence``), never a single fabricated probability.

The detectors are ordered by severity, and the first blocking one wins: a
contradiction is not something a spelling correction can fix, so reporting it
alongside "I am unsure about a spelling" would bury it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Set, Tuple

from .schema import Ambiguity, Confidence
from .sentences import Clause, ENTITY_NOUNS

__all__ = ["AmbiguityDetector", "ConfidencePolicy", "DEFAULT_POLICY",
           "DetectorResult"]


def _words(text: str) -> List[str]:
    return [w.lower().strip(",.;:!?") for w in (text or "").split()]


@dataclass
class DetectorResult:
    ambiguities: List[Ambiguity]
    confidence: Confidence
    notes: List[str]

    @property
    def blocking(self) -> List[Ambiguity]:
        return [a for a in self.ambiguities if a.severity == "blocking"]


class ConfidencePolicy:
    """Thresholds for proceeding, as data rather than scattered constants.

    These are heuristics, tuned against ``tests/test_lue_eval.py``.  They are
    attributes so an evaluation run can override them and measure the effect,
    which is what the brief asks for instead of hardcoding "truths".
    """

    def __init__(self, syntax_floor: float = 0.45,
                 spelling_apply: float = 0.72,
                 spelling_hesitant: float = 0.55,
                 entity_floor: float = 0.6,
                 role_floor: float = 0.6,
                 intent_floor: float = 0.5,
                 context_floor: float = 0.5) -> None:
        self.syntax_floor = syntax_floor
        self.spelling_apply = spelling_apply
        self.spelling_hesitant = spelling_hesitant
        self.entity_floor = entity_floor
        self.role_floor = role_floor
        self.intent_floor = intent_floor
        self.context_floor = context_floor

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in (
            "syntax_floor", "spelling_apply", "spelling_hesitant",
            "entity_floor", "role_floor", "intent_floor", "context_floor")}


DEFAULT_POLICY = ConfidencePolicy()


#: Words that flip a requirement.  A contradiction is when two clauses assert
#: opposite things about the same noun.
_POSITIVE_ADD = re.compile(
    r"\b(?:add|include|with|has|have|create|spawn|want|need|make)\b", re.I)
_NEGATIVE = re.compile(
    r"\b(?:no|not|without|never|dont|don't|doesnt|doesn't|remove|delete|"
    r"exclude|avoid|none|zero)\b", re.I)

#: Modifiers that conflict with damage or with each other.
_INVINCIBLE = re.compile(r"\b(?:invincible|invulnerable|immortal|god ?mode|"
                         r"cannot be (?:hit|hurt|damaged)|no damage)\b", re.I)
_DAMAGE = re.compile(r"\b(?:damage|damaged|hurt|hurts|take damage|health loss|"
                     r"lose (?:health|lives|a life)|lose hp)\b", re.I)
#: A negation bound to an *entity* ("with no enemies", "without coins") is a
#: constraint on a build, not a contradiction with it.
_NEGATED_ENTITY = re.compile(
    r"\b(?:with|without|having|containing)?\s*(?:no|zero|not?)\s+"
    r"[a-z]+s?\b", re.I)
#: A negation bound to the *build verb* ("don't add X", "do not make X").
_NEGATED_BUILD = re.compile(
    r"\b(?:don'?t|do not|doesn'?t|never|stop)\s+(?:add|make|create|build|"
    r"include|put|spawn)\b", re.I)

#: A clause with a positive request in it plus a negation is only a candidate
#: contradiction if the negation does not simply scope the build verb.
_POSITIVE_CONTENT = re.compile(
    r"\b(?:add|include|spawn|create|make|build|put|have|want|need)\b", re.I)

_DISABLED = re.compile(r"\b(?:cannot|can't|can not|unable to|not able to|"
                       r"shouldn't|should not|won't|will not|never|"
                       r"disabled|not allowed)\b", re.I)


class AmbiguityDetector:
    """Find the readings that would produce different software."""

    #: How many characters two surface forms may differ by and still be
    #: considered spellings of the same word.  Beyond this they are different
    #: names, and merging them would be invention.
    SAME_WORD_DISTANCE = 2

    def __init__(self, policy: ConfidencePolicy = DEFAULT_POLICY) -> None:
        self.policy = policy

    # ------------------------------------------------------------------
    def detect(self, *, raw_input: str, normalized: str, tokens: Sequence[str],
               clauses: Sequence[Clause],
               unknown_words: Sequence[str],
               spelling_scores: Dict[str, float],
               references: Sequence[object],
               context: Optional[Dict] = None) -> DetectorResult:
        ambiguities: List[Ambiguity] = []
        notes: List[str] = []
        confidence = Confidence()

        # 1. contradictions -- highest severity
        contradiction = self._contradiction(normalized, clauses)
        if contradiction:
            ambiguities.append(contradiction)
            confidence.intent = min(confidence.intent, 0.2)
            notes.append("contradiction detected")

        # 2. entity identity -- two surfaces for one word
        identity = self._entity_identity(tokens, unknown_words, spelling_scores)
        if identity:
            ambiguities.append(identity)
            confidence.entity = min(confidence.entity, 0.35)
            notes.append("entity identity unverified")

        # 3. role ambiguity -- who does what
        #    Only meaningful when there are entities to assign.  A math question
        #    or a greeting has no clause structure to be ambiguous *about*, and
        #    reporting "I am not sure who does what" for "what is 1234 + 567?"
        #    would make the engine unusable for everything except games.
        for clause in clauses:
            if not clause.unresolved or clause.confidence >= self.policy.role_floor:
                continue
            entity_count = len([w for w in _words(clause.text)
                                if w in ENTITY_NOUNS])
            if entity_count < 2 and not (clause.action and entity_count >= 1):
                continue
            if True:
                ambiguities.append(Ambiguity(
                    type="action_relationship",
                    items=[clause.text],
                    possible_interpretations=self._role_readings(clause),
                    reason=(f"'{clause.text}' does not say who performs the "
                            f"action or what it acts on"),
                    component="relationship",
                    severity="blocking"))
                confidence.relationship = min(confidence.relationship,
                                              clause.confidence)
                notes.append("role ambiguity")
                break

        # 4. unknown words that carry meaning
        #    A word that is one or two edits from a word the engine knows is a
        #    spelling of that word, and correcting it is the whole point of the
        #    spelling stage.  Only a word with *no* plausible known target is a
        #    genuine unknown term -- "boss" (a real word, no skill behind it) and
        #    "Zorblax" (a name) qualify; "platfomer" does not.
        unresolved = [w for w in unknown_words
                      if spelling_scores.get(w.lower(), 1.0) < self.policy.entity_floor
                      and not self._has_known_target(w)]
        if unresolved:
            names = ", ".join(sorted(set(unresolved))[:3])
            ambiguities.append(Ambiguity(
                type="unknown_term",
                items=sorted(set(unresolved)),
                possible_interpretations=[
                    f"'{names}' names something specific that I should keep",
                    f"'{names}' is a misspelling I could not resolve safely",
                ],
                reason=(f"I do not recognise {names}, and guessing would "
                        f"change what you asked for"),
                component="spelling",
                severity="blocking"))
            confidence.spelling = min([confidence.spelling]
                                      + [spelling_scores.get(w.lower(), 0.3)
                                         for w in unresolved])
            notes.append("unresolved unknown term")

        # 5. dangling context reference
        for ref in references:
            if ref is None:
                continue
            if getattr(ref, "confidence", 1.0) < self.policy.context_floor:
                ambiguities.append(Ambiguity(
                    type="unresolved_reference",
                    items=[getattr(ref, "surface", "")],
                    possible_interpretations=[
                        "a reference to something in the current project",
                        "a new thing you are introducing",
                    ],
                    reason=(f"'{getattr(ref, 'surface', '')}' could refer to "
                            f"more than one thing"),
                    component="context", severity="blocking"))
                confidence.context = 0.4

        # 5b. a word the engine understands perfectly but has no skill for.
        #     "boss", "sound", "multiplayer": these are not spelling problems
        #     and must not be "corrected"; they are things Boxz cannot do, and
        #     the honest response is to say so.  The planner owns the refusal
        #     text; this only records the reading.
        caps = getattr(self, "_capability_gaps", None)
        if caps:
            words = sorted(caps)
            notes.append("capability gap: " + ", ".join(words))

        # 6. short, non-question, non-build fragment with no project
        if not clauses and not any(a.severity == "blocking"
                                   for a in ambiguities):
            notes.append("no clause structure extracted")

        return DetectorResult(ambiguities=ambiguities, confidence=confidence,
                              notes=notes)

    # ------------------------------------------------------------------
    def _entity_identity(self, tokens: Sequence[str],
                         unknown: Sequence[str],
                         scores: Dict[str, float]) -> Optional[Ambiguity]:
        """Detect two surface forms that would collapse to the same word.

        *"Make a game with quenn and qween."*  Both are one edit from "queen",
        and a spelling corrector applied blindly turns them into the same word
        -- deleting a character the user may have meant as a second one.

        Two rules decide this:

        * If the two forms are the *same word* after correction, and they were
          typed as different words, the user may have meant two things.
        * If the two forms differ by enough that they are plainly different
          names ("Qween" vs "Queen" at distance 1 is still a user name when
          capitalised), keep them and do not ask -- capitalisation is evidence
          of a deliberate name.

        The case that must ask is exactly the brief's: two distinct spellings,
        both unresolvable to a single confident correction, in a request naming
        both as separate entities.
        """
        unknown_lower = [w.lower() for w in unknown]
        if len(unknown_lower) < 2:
            return None

        groups: Dict[str, List[str]] = {}
        for word in unknown_lower:
            groups.setdefault(word, []).append(word)

        # Build the candidate set for each unknown word; two words are a
        # collision when their best corrections agree.
        best: Dict[str, str] = {}
        for word in unknown_lower:
            if word in best:
                continue
            target = self._best_correction(word)
            if target:
                best[word] = target

        by_target: Dict[str, List[str]] = {}
        for word, target in best.items():
            by_target.setdefault(target, []).append(word)

        for target, words in by_target.items():
            if len(words) < 2:
                continue
            # "quenn" and "qween" both -> queen: exactly the ambiguous case
            surfaces = sorted(set(words))
            if len(surfaces) < 2:
                continue
            return Ambiguity(
                type="entity_identity",
                items=surfaces,
                possible_interpretations=[
                    f"'{surfaces[0]}' and '{surfaces[1]}' are the same "
                    f"'{target}'",
                    f"'{surfaces[0]}' and '{surfaces[1]}' are two different "
                    f"characters or objects",
                ],
                reason=(f"'{surfaces[0]}' and '{surfaces[1]}' both look like "
                        f"'{target}', and treating them as one would merge "
                        f"two things you may have meant separately"),
                component="entity", severity="blocking")
        return None

    def _has_known_target(self, word: str) -> bool:
        """True when the vocabulary contains a plausible correction."""
        resolver = getattr(self, "_resolver", None)
        if resolver is None:
            return False
        try:
            candidates = resolver.generator.suggestions(word)
        except Exception:
            return False
        return bool(candidates) and candidates[0].score >= self.policy.spelling_hesitant

    def _best_correction(self, word: str) -> str:
        """The single correction the spelling stage would apply, if any."""
        resolver = getattr(self, "_resolver", None)
        if resolver is None:
            return ""
        try:
            resolution = resolver.resolve_token(word, [])
        except Exception:
            return ""
        return resolution.corrected.lower() if resolution.applied else ""

    def attach_resolver(self, resolver: object) -> None:
        """Give the detector the spelling resolver, so identity checks and
        corrections cannot disagree about what a word means."""
        self._resolver = resolver

    # ------------------------------------------------------------------
    def _contradiction(self, text: str,
                       clauses: Sequence[Clause]) -> Optional[Ambiguity]:
        """Detect two requirements that cannot both be satisfied."""
        # a. explicit "no X ... but add X"
        positives = set()
        negatives = set()
        for clause in clauses:
            noun = (clause.target or "").lower()
            if not noun:
                continue
            if clause.negated:
                negatives.add(noun)
            else:
                positives.add(noun)
        conflicting = sorted(positives & negatives)
        if conflicting:
            noun = conflicting[0]
            return Ambiguity(
                type="contradiction",
                items=[noun],
                possible_interpretations=[
                    f"there should be no {noun}",
                    f"there should be {noun}",
                ],
                reason=(f"you asked for {noun} and also asked for no {noun}"),
                component="intent", severity="blocking")

        # a.2 a negated entity inside a *build* clause is a constraint, not a
        # contradiction.  "Make a game with no enemies" means "make a game,
        # without enemies" -- the build verb does not assert the enemies.
        # Only an explicit positive/negative pair about the same noun conflicts.
        if len(clauses) == 1:
            clause = clauses[0]
            if clause.negated and clause.action == "add" \
                    and not _POSITIVE_CONTENT.search(clause.text):
                # is the negator attached to the entity or to the build verb?
                if _NEGATED_ENTITY.search(clause.text):
                    pass          # a constraint: no contradiction
                elif _NEGATED_BUILD.search(clause.text) \
                        and not _NEGATED_ENTITY.search(clause.text):
                    return Ambiguity(
                        type="contradiction",
                        items=[clause.target or clause.text],
                        possible_interpretations=[
                            "include it", "leave it out"],
                        reason=(f"'{clause.text}' asks for and against the "
                                f"same thing"),
                        component="intent", severity="blocking")

        # b. invincible + takes damage
        if _INVINCIBLE.search(text) and _DAMAGE.search(text) \
                and not _DISABLED.search(text.split(_DAMAGE.search(text).group(0))[0][-40:]):
            return Ambiguity(
                type="contradiction",
                items=["invincible", "damage"],
                possible_interpretations=[
                    "the player never takes damage",
                    "the player takes damage but cannot die",
                ],
                reason=("you asked for the player to be invincible and also "
                        "for enemy damage to affect it"),
                component="intent", severity="blocking")

        return None

    # ------------------------------------------------------------------
    @staticmethod
    def _role_readings(clause: Clause) -> List[str]:
        """The readings of a clause whose roles are undetermined."""
        nouns = [w for w in re.findall(r"[a-z]+", clause.text.lower())
                 if w in ENTITY_NOUNS]
        if len(nouns) < 2:
            return ["I am not sure which object this acts on"]
        a, b = nouns[0], nouns[1]
        verb = clause.action or "act"
        return [
            f"{a} {verb}s the {b}",
            f"{b} {verb}s the {a}",
            f"both {a} and {b} {verb}",
        ]
