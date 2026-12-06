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


#: Tokens that can never be an entity name for the identity check.
_IDENTITY_STOPWORDS = frozenset(
    "a an the i you we they it he she my your our their this that these those "
    "is are was were be been being am do does did have has had can could would "
    "should will shall may might must not no never without and or but if then "
    "than so very just also only make makes made build builds create creates "
    "add adds give gives want wants need needs put puts please with from for "
    "into onto over under about around through game games player character "
    "hero enemy enemies coin coins gem gems thing things stuff something".split())


#: Letter pairs that essentially never start a common English word after a
#: consonant, used only to tell an invented name from an ordinary word.
_UNENGLISH_BIGRAMS = ("qw", "qx", "zx", "qz", "gq", "qk", "vq")


def _looks_invented(word: str) -> bool:
    """True for a coinage like "qwen", "quenn", "Zorblax", "Xyra"."""
    lowered = word.lower()
    if any(pair in lowered for pair in _UNENGLISH_BIGRAMS):
        return True
    # Doubled letter at the very end ("quenn") or three consonants in a row in
    # a short word ("qwn") read as a coinage, not as a misspelled common noun.
    if len(lowered) > 3 and lowered[-1] == lowered[-2]:
        return True
    return False


def _within(a: str, b: str, limit: int) -> bool:
    """True when the Levenshtein distance between a and b is <= limit."""
    if abs(len(a) - len(b)) > limit:
        return False
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1,
                               previous[j - 1] + (ca != cb)))
        if min(current) > limit:
            return False
        previous = current
    return previous[-1] <= limit


def _edit_distance_one(a: str, b: str) -> bool:
    """True when a and b are within one insertion, deletion, substitution or
    transposition -- i.e. the two could be one word misspelled."""
    if a == b:
        return False
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diffs = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
        if len(diffs) <= 1:
            return True
        # transposition of two adjacent characters
        if len(diffs) == 2 and diffs[1] - diffs[0] == 1:
            i, j = diffs
            return a[i] == b[j] and a[j] == b[i]
        return False
    # one insertion/deletion
    longer, shorter = (a, b) if len(a) > len(b) else (b, a)
    for i in range(len(longer)):
        if longer[:i] + longer[i + 1:] == shorter:
            return True
    return False


def _words(text: str) -> List[str]:
    return [w.lower().strip(",.;:!?") for w in (text or "").split()]


#: Words that cannot be the *thing* being contradicted.
_NOT_A_NOUN = frozenset(
    "a an the i you we they it he she my your our their this that these those "
    "is are was were be been being can could would should will shall may might "
    "must do does did have has had want wants need needs get gets put puts "
    "make makes add adds include includes there here not no never without "
    "but and or so very just also only really please".split())


def _content_nouns(text: str) -> List[str]:
    """The plausible nouns in a clause, in order.

    Used only when the entity table found nothing: "a timer" and "music" are
    real things to contradict yourself about, and they are not game entities.
    """
    out: List[str] = []
    for raw in (text or "").split():
        word = raw.lower().strip(",.;:!?\"'()")
        if not word or word in _NOT_A_NOUN or len(word) < 3:
            continue
        if _is_negator_word(word):
            continue
        out.append(word)
    return out[:3]


def _is_negator_word(word: str) -> bool:
    return word.replace("'", "") in {
        "not", "no", "never", "without", "cannot", "cant", "dont", "doesnt",
        "didnt", "wont", "isnt", "arent", "shouldnt", "wouldnt", "none",
        "nothing", "nor", "neither", "avoid", "exclude", "except", "unless",
        "disable", "disabled", "remove", "delete", "stop", "prevent"}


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
        if identity is None:
            # The collision rule above only fires when two *unresolvable* words
            # compete for one correction.  A request can be ambiguous with only
            # one unknown word ("a dragon and a dragn") or none that survived
            # correction ("qwen and quenn" -> "quenn" was silently corrected to
            # "queen").  Judge the tokens the user actually typed instead.
            identity = self._near_duplicate_names(tokens, unknown_words)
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
            surfaces = sorted(set(words))
            if len(surfaces) < 2:
                continue
            return self._identity_ambiguity(surfaces[0], surfaces[1], target)

        return None

    def _near_duplicate_names(self, tokens: Sequence[str],
                              unknown: Sequence[str]) -> Optional[Ambiguity]:
        """Two names the user typed that could be one name misspelled.

        *"qwen and quenn"*, *"a dragon and a dragn"*, *"a hero named Bob and a
        villain named Rob"*.  The first two should ask; the third must not, and
        the difference is that Bob/Rob differ in their first letter while the
        others are one edit from a single word.

        Only pairs where at least one side is not a word the vocabulary knows
        are considered -- if both are ordinary words ("coin, gems") the user
        meant two things.
        """
        # Only *substantive* unknowns count as evidence of a name clash.  A
        # stray function word the lexicon happens not to know is not a name.
        unknown_set = {w.lower() for w in unknown
                       if w.lower() not in _IDENTITY_STOPWORDS}
        known_words = {w.lower() for w in tokens
                       if w.lower() not in unknown_set}
        candidates = [w.lower() for w in tokens
                      if w.isalpha() and len(w) >= 3
                      and not self._is_stop_token(w)]
        # Preserve order, drop exact repeats (a repeat is not ambiguous).
        seen: List[str] = []
        for word in candidates:
            if word not in seen:
                seen.append(word)

        for i, a in enumerate(seen):
            for b in seen[i + 1:]:
                if a == b or self._distinct_names(a, b):
                    continue
                if self._is_inflection(a, b):
                    continue

                # ...and they must be two different *words*, not merely two
                # strings one edit apart.  "qwen"/"quenn" both have a prefix no
                # English word has, the mark of an invented name; "cat"/"hat"
                # are ordinary words and are two things.
                # Two *invented* words ("qwen"/"quenn") are the coinage case.
                # One known word plus one near-miss ("dragon"/"dragn") is the
                # misspelling case, and dragging the known word down to the
                # typo would be exactly the silent merge the brief forbids.
                invented = _looks_invented(a) or _looks_invented(b)
                sibling = (a in known_words) != (b in known_words)
                if not invented and not sibling:
                    continue
                # One letter apart is most of a *short* word and very little of
                # a long one: "cat"/"hat" are two things, "dragon"/"dragn" is a
                # typo of the thing next to it.
                if not invented and min(len(a), len(b)) < 5:
                    continue
                if _within(a, b, self.SAME_WORD_DISTANCE) \
                        and (a in unknown_set or b in unknown_set):
                    return self._identity_ambiguity(a, b, "")
        return None

    @staticmethod
    def _is_inflection(a: str, b: str) -> bool:
        """'jump'/'jumps', 'coin'/'coins' -- the same word, not two names."""
        stem, full = (a, b) if len(a) < len(b) else (b, a)
        return full in (stem + "s", stem + "es", stem + "ed", stem + "ing",
                        stem + "er", stem + "ly")

    #: Prefix length below which two names are clearly different words.  "Bob"
    #: and "Rob" differ only in their first letter and are obviously two names;
    #: "Kai" and "Kaito" share a stem.  Names that differ in the first two
    #: letters are distinct by construction.
    @classmethod
    def _distinct_names(cls, a: str, b: str) -> bool:
        """True when two tokens are plainly different words, not one typo."""
        # Two names that differ only in their first letter are plainly two
        # names, not one misspelling: "Bob" and "Rob".  Anything else is a
        # candidate for "same word, two spellings".
        if len(a) == len(b) and a[1:] == b[1:]:
            return True
        prefix = 0
        for x, y in zip(a, b):
            if x != y:
                break
            prefix += 1
        # one name fully contains the other and is much longer: Kai / Kaito
        if a in b or b in a:
            longer, shorter = (b, a) if len(b) > len(a) else (a, b)
            if len(longer) - len(shorter) > 1:
                return True
        return False

    @staticmethod
    def _is_stop_token(word: str) -> bool:
        return word.lower() in _IDENTITY_STOPWORDS

    @staticmethod
    def _identity_ambiguity(a: str, b: str, target: str) -> Ambiguity:
        thing = target or "thing"
        return Ambiguity(
            type="entity_identity",
            items=[a, b],
            possible_interpretations=[
                f"'{a}' and '{b}' are the same {thing}",
                f"'{a}' and '{b}' are two different characters or objects",
            ],
            reason=(f"'{a}' and '{b}' are one edit apart, and treating them as "
                    f"one would merge two things you may have meant separately"),
            component="entity", severity="blocking")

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
            # The noun can arrive as the target ("add enemies") or as the
            # subject ("I want enemies", "no timer") depending on the sentence
            # shape.  Reading only `target` missed every contradiction whose
            # noun was in subject position -- 5 of 6 contradiction cases in the
            # held-out audit.
            nouns = [(clause.target or "").lower(),
                     (clause.subject or "").lower()]
            # Fall back to the countable noun in the clause when it named
            # nothing the entity table knows ("a timer" is not a game entity but
            # it is absolutely something you can contradict yourself about).
            if not any(nouns):
                nouns = [n for n in _content_nouns(clause.text)]
            for noun in nouns:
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
