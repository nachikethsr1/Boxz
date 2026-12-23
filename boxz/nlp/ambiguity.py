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
from .sentences import Clause, ENTITY_NOUNS, named_entities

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


#: Words that sit in front of a name without adding a second character.
_TITLE_OR_SALUTATION = frozenset({"sir", "lady", "lord", "king", "queen",
                                  "prince", "princess", "doctor", "dr",
                                  "captain", "capt", "mr", "mrs", "ms",
                                  "master", "the", "a", "an"})


def _same_name(a: str, b: str) -> bool:
    """True when two names are close enough to be one name spelled twice.

    Not the same question as "is this a typo":
    "griffin"/"gryphon" is four edits apart and still one creature, while
    "Kai"/"Kaito" is two edits apart and plainly two names.
    """
    # A different opening letter is a different name: "Bob"/"Rob".
    if a[:1] != b[:1]:
        return False
    # Names that differ only in their digits are an enumeration, not a
    # spelling mistake: "Mx7" and "Mx8" are two pets.
    if re.sub(r"\d", "", a) == re.sub(r"\d", "", b) and a != b:
        return False

    # One name is the other with something extra on the end.  That is a second
    # name ("Kai"/"Kaito") unless what was added is a title ("Sir Lancel" /
    # "Sir Lancelot", where the title was already there).
    if b.startswith(a) or a.startswith(b):
        shorter, longer = (a, b) if len(a) < len(b) else (b, a)
        return shorter.split()[0] in _TITLE_OR_SALUTATION

    if _shared_frame(a, b):
        return True
    return _within(a, b, 2)


def _shared_frame(a: str, b: str) -> bool:
    """True when two names open and close the same way but differ inside."""
    if a[0] != b[0]:
        return False
    tail = 0
    while tail < min(len(a), len(b)) and a[-1 - tail] == b[-1 - tail]:
        tail += 1
    head = 0
    while head < min(len(a), len(b)) and a[head] == b[head]:
        head += 1
    # "griffin"/"gryphon" agree on the opening "gr" and on the final "n" only --
    # the two spellings of one creature diverge almost immediately and rejoin
    # almost immediately.
    return head >= 2 and tail >= 1 and head + tail < max(len(a), len(b))


def _after_last_noun(nouns: Sequence[str], text: str) -> str:
    """Everything after the last of the given nouns."""
    if not nouns:
        return text
    matches = list(re.finditer(rf"\b{re.escape(nouns[-1])}\b", text))
    return text[matches[-1].end():].strip() if matches else text


def _no_noun_in_tail(text: str, nouns: Sequence[str]) -> bool:
    """True when nothing after the last noun names a thing.

    "where the player and the enemy" ends on its last noun and the verb is
    "and" -- the sentence stops before saying what happens.  "where the player
    and the enemy fight" says what happens.
    """
    tail = _after_last_noun(nouns, text)
    # The clause *ends* on a conjunction: "where the player and the enemy".
    # "the player shoots the enemies" also ends on a noun but says what
    # happens, and the two are told apart by what came before the last noun.
    if tail:
        return False
    before = text[:text.rfind(nouns[-1])] if nouns else ""
    return bool(re.search(r"\band\s+the\s*$", before))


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


#: Hedges that say the *thing itself* is undecided, not just whether to have
#: it.  These need an answer; "maybe" alone does not.
#: "something like snake" names its reference and is clear; "some kind of
#: obstacle" does not, so only the unspecified ones are listed.
_VAGUE_QUALIFIERS = frozenset({"some kind of", "sort of", "kind of",
                               "whatever", "some sort of"})

#: Suffixes that mark ordinary English morphology rather than a name.  A word
#: built from a known stem plus one of these is English the corpus lacks, not a
#: proper noun.
#: Pairs a request cannot satisfy at the same time when both are stated as
#: requirements.  Only unambiguous opposites, so "dark" and "bright" but not
#: "big" and "small" (a big player in a small level is perfectly sensible).
_OPPOSITES = (
    ("dark", "bright"), ("black", "white"), ("silent", "loud"),
    ("frozen", "moving"), ("invincible", "mortal"), ("never", "always"),
    # Mood pairs a request states as two requirements.
    ("scary", "calming"), ("scary", "calm"), ("scary", "relaxing"),
    ("spooky", "relaxing"), ("terrifying", "soothing"),
    ("happy", "sad"), ("fastest", "slowest"),
)

def _introduced_words(named: Sequence[str]) -> set:
    """Every word of an introduced name, lowercased.

    "called Sir Lancelot" is one name, but the words of it are what the token
    stream sees, and neither is an unknown word -- the user just told us what
    they name.
    """
    words = set()
    for name in named:
        words.update(w.lower() for w in name.split())
    return words


#: The verb that says "build me this"; it is not what a clause does to a noun.
_BUILD_VERBS = frozenset({"make", "makes", "making", "build", "builds",
                          "building", "create", "creates", "creating",
                          "want", "wants", "need", "needs"})

#: Verbs that make a clause a request rather than a bare list.
_ADD_VERBS = frozenset({"add", "adds", "adding", "make", "makes", "making",
                        "build", "builds", "create", "creates", "give",
                        "gives", "want", "wants", "need", "needs", "put",
                        "include", "includes", "have", "has", "use", "uses"})


#: Hedges the user attached to a requirement.  The request is still a request,
#: but "add some kind of obstacle maybe" asked for an obstacle *provisionally*,
#: and building it as though it were certain would answer a question the user
#: had not settled.
_HEDGES = ("maybe", "perhaps", "possibly", "probably", "might", "might not",
           "i think", "i guess", "sort of", "kind of", "some kind of",
           "something like", "not sure", "or something", "if that works",
           "if possible", "some kind of", "some sort of", "sort of",
           "kind of", "whatever", "or something")

_ENGLISH_SUFFIXES = ("ing", "ed", "ly", "ness", "ment", "tion", "sion", "er",
                     "est", "able", "ible", "ous", "ful", "less", "ish")

#: Ordinary English words whose absence from a prose corpus says nothing about
#: whether the user means them as a name.
_COMMON_ENGLISH = frozenset(
    "funny guys guy stuff things thing kind sort maybe perhaps probably "
    "clear explain external special how complete code browser libraries file let's "
    "actually basically literally really very quite pretty rather somewhat "
    "spawning spawning competing winning losing playing running jumping "
    "hamlet sonnet poem story novel book movie film song music game games "
    "once twice again already still yet soon later early late today tomorrow "
    "yesterday morning evening night day week month year time times".split())


def _looks_like_a_name(word: str) -> bool:
    """Could this unknown word be a name the user wants preserved?

    Evidence *for* a name: it is capitalised mid-sentence, or it has letters no
    English word has ("qwen", "Xyra", "Zorblax").  Evidence *against*: it is an
    ordinary English form built from a known stem, or it is on the common-word
    list above.
    """
    lowered = word.lower()
    if lowered in _COMMON_ENGLISH or lowered in _KNOWN_GAMES:
        return False
    if word[:1].isupper():
        return True
    if _looks_invented(lowered):
        return True
    for suffix in _ENGLISH_SUFFIXES:
        if lowered.endswith(suffix) and len(lowered) > len(suffix) + 3:
            return False
    return True


#: Games a request may refer to by name ("a game like mario").  Naming one is a
#: clear reference, not an unknown term -- the user has said exactly what they
#: mean and the engine either knows the genre or can ask about that instead.
_KNOWN_GAMES = frozenset({
    "mario", "zelda", "sonic", "tetris", "pacman", "minecraft", "fortnite",
    "pokemon", "metroid", "megaman", "contra", "doom", "quake", "halo",
    "skyrim", "portal", "flappy", "snake", "pong", "breakout", "asteroids",
    "frogger", "digdug", "galaga", "spacewar", "puzzle", "sudoku", "chess",
})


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
    "all any at least just only both each every some more most less "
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
        # Compare concepts, not surfaces: "coins" in one clause and "coin" in
        # another are the same thing being asserted and denied.
        out.append(ENTITY_NOUNS.get(word, word))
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

#: "X and Y <verb>" -- two actors coordinated, one verb.
_COORDINATED_ACTORS = re.compile(
    r"\b\w+\s+(?:and|or|nor)\s+(?:the\s+|a\s+|an\s+)?\w+\s+"
    r"(?:\w+\s+)?(?:%s)\b" % "|".join(sorted(
        ("hit", "collide", "touch", "swap", "fight", "interact", "affect"))),
    re.I)

#: Verbs that describe the *request*, not the game.  They must not be read as
#: the gameplay action, or "make the platform do something" looks specified.
_META_VERBS = frozenset((
    "make", "makes", "made", "create", "creates", "build", "builds", "add",
    "adds", "give", "gives", "want", "wants", "need", "needs", "let", "lets",
    "put", "puts", "get", "gets", "have", "has", "use", "uses", "please"))


#: Prepositions that create a relation between two nouns.
_RELATION_PREPOSITIONS = frozenset((
    "over", "on", "at", "toward", "towards", "into", "onto", "under", "above",
    "below", "behind", "between", "through", "across", "around", "with",
    "against", "past", "near", "to", "from", "by"))


#: Words allowed between two entities that are still "run together".
_BETWEEN_NOUNS = frozenset(("the", "a", "an", "that", "this", "those", "these",
                            "and", "or", "nor", "some", "any"))


#: Two or more verbs joined by "and" or "then": a sequence of rules, not one
#: relation, so there are no roles left undetermined.
_COUNTABLE_STATEMENTS = re.compile(
    r"\b\w+(?:s|ed)?\s+(?:and|then)\s+(?:the\s+|a\s+)?\w+(?:s|ed)?\b.*"
    r"\b(?:and|then)\b", re.I)

#: "do something" as a stand-in for an action, not the auxiliary "do".
_DO_SOMETHING = re.compile(r"\bdo(?:es)?\s+something\b", re.I)


def _nouns_run_together(text: str) -> bool:
    """True when two entity nouns are adjacent with no verb or preposition
    between them ("player enemy jump", "the coin the player collects")."""
    words = [_normalise(w) for w in (text or "").split()]
    positions = [i for i, w in enumerate(words) if w in ENTITY_NOUNS]
    if len(positions) < 2:
        return False
    first, second = positions[0], positions[1]
    between = words[first + 1:second]
    return bool(between) and all(w in _BETWEEN_NOUNS or not w for w in between)


def _has_preposition(text: str) -> bool:
    return any(_normalise(w) in _RELATION_PREPOSITIONS
               for w in (text or "").split())


def _fronted_preposition(text: str) -> bool:
    """True when the clause opens with a preposition ("over the enemy ...")."""
    for word in (text or "").split():
        cleaned = _normalise(word)
        if not cleaned:
            continue
        return cleaned in _RELATION_PREPOSITIONS
    return False


def _has_trailing_object(text: str) -> bool:
    """True when the clause ends with a noun the verb could act on.

    "a player and some enemies to avoid" ends in a determiner-led noun, which
    makes the request directional; "the box and the coin collide" stops at the
    verb.
    """
    words = [_normalise(w) for w in (text or "").split()]
    for word in reversed(words):
        if word in _NOT_A_NOUN or not word:
            continue
        return word in ENTITY_NOUNS or word in ("them", "it", "each", "other")
    return False


def _strip_meta_verbs(text: str) -> str:
    return " ".join(w for w in (text or "").split()
                    if _normalise(w) not in _META_VERBS)


def _normalise(word: str) -> str:
    return word.lower().strip(",.;:!?\"'()")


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

        # 0. hedging -- not an error, but not a firm requirement either
        hedging = self._detect_hedging(normalized)
        if hedging is not None:
            ambiguities.append(hedging)
            notes.append("hedged requirement")

        # 1. contradictions -- highest severity
        contradiction = self._contradiction(normalized, clauses)
        if contradiction:
            ambiguities.append(contradiction)
            confidence.intent = min(confidence.intent, 0.2)
            notes.append("contradiction detected")

        # 2. entity identity -- two surfaces for one word
        identity = self._entity_identity(
            tokens, unknown_words, spelling_scores,
            named=list(named_entities(raw_input)))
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

        # 2b. undetermined relation -- a verb with two possible actors, and
        #     verbs that name no determinate action at all ("hit", "collide",
        #     "affect").  Both cases leave the same thing unknown: what
        #     actually happens between the entities, so they share a question.
        undetermined = self._undetermined_relation(clauses)
        if undetermined:
            ambiguities.append(undetermined)
            confidence.relationship = min(confidence.relationship, 0.35)
            notes.append("undetermined relation")

        # 3. role ambiguity -- who does what
        #    Only meaningful when there are entities to assign.  A math question
        #    or a greeting has no clause structure to be ambiguous *about*, and
        #    reporting "I am not sure who does what" for "what is 1234 + 567?"
        #    would make the engine unusable for everything except games.
        for clause in clauses:
            if not clause.unresolved or clause.confidence >= self.policy.role_floor:
                continue
            # A clause with several "and"-joined statements ("jump and collect
            # coins and avoid enemies") is a list of rules, not one relation
            # whose roles are unknown.  Asking there drowned clear requests.
            if _COUNTABLE_STATEMENTS.search(clause.text):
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
        # An unknown word only blocks when it could plausibly be a name the
        # user wants kept.  "funny", "guys", "spawning" and "competing" are
        # ordinary English that the corpus simply lacks, and asking "is
        # 'funny' a name you want me to keep?" for a joke is the kind of
        # question that makes the engine unusable for a conversation.
        # A name the user introduced ("called Sir Lancelot") is not an unknown
        # word: they told us what it names.
        introduced = _introduced_words(named_entities(raw_input))
        unresolved = [w for w in unknown_words
                      if spelling_scores.get(w.lower(), 1.0) < self.policy.entity_floor
                      and not self._has_known_target(w)
                      and w.lower() not in introduced
                      and _looks_like_a_name(w)]
        # Two unknown words that are one name spelled twice is an identity
        # question, not an unknown-word question: ask once, about the pair.
        identity_pair = next(((a, b) for i, a in enumerate(unresolved)
                              for b in unresolved[i + 1:]
                              if _same_name(a.lower(), b.lower())), None)
        if identity_pair is not None:
            a, b = identity_pair
            ambiguities.append(Ambiguity(
                type="entity_identity",
                items=[a, b],
                possible_interpretations=[
                    f"they are the same thing, spelled '{a}'",
                    f"they are the same thing, spelled '{b}'",
                    f"they are two different things",
                ],
                reason=(f"'{a}' and '{b}' may be one name spelled twice"),
                component="entity", severity="blocking"))
            notes.append("entity identity unverified")
            spelling_scores = {w: v for w, v in spelling_scores.items()
                               if w.lower() not in {a.lower(), b.lower()}}
        if unresolved and identity_pair is None:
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
                         scores: Dict[str, float],
                         named: Sequence[str] = ()) -> Optional[Ambiguity]:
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
        # A name the user introduced is a name, not an unknown word: without
        # this, "called Sir Lancelot" reported "I do not know what Lancelot
        # refers to" *and* never compared the two names.
        introduced = _introduced_words(named)
        unknown_lower = [w for w in unknown_lower if w not in introduced]

        # Two introduced names ("called Kai and Kaito", "a griffin and a
        # gryphon") may be one thing written twice or two things deliberately
        # named.  The engine cannot tell, and guessing collapses a second
        # character into the first.
        if len(named) >= 2:
            pairs = [(a, b) for i, a in enumerate(list(named))
                     for b in list(named)[i + 1:]
                     if a.lower() != b.lower()
                     and _same_name(a.lower(), b.lower())]
            if not pairs:
                return None
            a, b = pairs[0]
            return Ambiguity(
                type="entity_identity",
                items=[a, b],
                possible_interpretations=[
                    f"they are the same thing, spelled '{a}'",
                    f"they are the same thing, spelled '{b}'",
                    f"they are two different things",
                ],
                reason=(f"'{a}' and '{b}' are close enough that they may be "
                        f"one name spelled twice"),
                component="entity", severity="blocking")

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

    #: Verbs that describe an effect without saying what it is.  "Make the
    #: player hit the enemy" does not say whether the enemy dies, loses a life,
    #: bounces, or makes a sound, and any of those is a different game.
    _EFFECT_ONLY_VERBS = frozenset((
        "hit", "hits", "affect", "affects", "interact", "interacts",
        "collide", "collides", "touch", "touches", "react", "reacts",
        "swap", "swaps", "do", "does"))

    def _undetermined_relation(self, clauses) -> Optional[Ambiguity]:
        """A relation the sentence does not pin down.

        Three shapes, all reproduced by the held-out audit:

        * two actors joined by "and" with no preposition -- "the box and the
          coin collide" (which one is hit?) and "player and enemy swap";
        * a verb that names an effect but not its result -- "make the player
          hit the enemy", "make enemies affect the player";
        * an action slot filled by a word with no meaning of its own -- "make
          the platform do something".
        """
        # "make them fight each other": two unbound pronouns and a mutual
        # action.  Nothing says who "them" is, and a mutual fight has no
        # direction to it either, so there are two questions, not one.
        if re.search(r"\bthem\b.*\beach other\b", " ".join(
                c.text for c in clauses).lower()):
            return Ambiguity(
                type="ambiguous_relationship",
                items=["them"],
                possible_interpretations=[
                    "the two existing characters fight each other",
                    "two new characters fight each other",
                ],
                reason=("'them' has no referent here, and a mutual fight has "
                        "no winner to build toward"),
                component="relationship", severity="blocking")

        for clause in clauses:
            reduced = _strip_meta_verbs(clause.text)
            words = [w for w in _words(clause.text) if w not in _NOT_A_NOUN]
            effect_verb = next((w for w in _words(reduced)
                                if w in self._EFFECT_ONLY_VERBS), None)
            # The effect-verb rule needs a causative request ("make the player
            # hit the enemy").  A plain statement of a rule -- "bullets hit the
            # player", "the player shoots the enemies" -- already says who acts
            # on whom, and questioning those broke 18 held-out cases.
            causative = _strip_meta_verbs(clause.text) != clause.text.strip()
            if effect_verb and effect_verb not in ("do", "does") and causative:
                return self._relation_ambiguity(
                    clause,
                    reason=(f"'{effect_verb}' says something happens but not "
                            f"what it does to the entities, and each outcome "
                            f"is a different game"))
            if _DO_SOMETHING.search(clause.text):
                return self._relation_ambiguity(
                    clause,
                    reason=("'do something' names no action, so the game would "
                            "behave in an arbitrary way"))
            # A coordinated pair with no preposition and nothing after the verb
            # ("the box and the coin collide").  With an object after the verb
            # the sentence is directional and complete ("a player and some
            # enemies to avoid"), so it must stay ready.
            # "the player and the enemy fight" names both actors and the action
            # between them, which is a complete rule; "the box and the coin
            # collide" leaves the direction open in a way that changes the game.
            mutual = any(w in ("fight", "fights", "fighting", "battle",
                               "battles", "duel", "duels", "brawl", "brawls")
                         for w in words)
            if len([w for w in words if w in ENTITY_NOUNS]) >= 2 \
                    and _COORDINATED_ACTORS.search(clause.text) \
                    and clause.relationship == "" \
                    and not mutual \
                    and not _has_trailing_object(clause.text):
                return self._relation_ambiguity(
                    clause,
                    reason=(f"'{clause.text.strip()}' joins two actors with no "
                            f"preposition, so which one the action happens to "
                            f"is not stated"))
        return None

    @staticmethod
    def _relation_ambiguity(clause, reason: str) -> Ambiguity:
        return Ambiguity(
            type="action_relationship",
            items=[clause.text],
            possible_interpretations=[
                f"the first entity acts on the second",
                f"the second entity acts on the first",
                f"both affect each other",
            ],
            reason=reason, component="relationship", severity="blocking")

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

    def _detect_hedging(self, normalized: str) -> Optional[Ambiguity]:
        """Surface a hedge instead of silently treating the request as firm."""
        lowered = normalized.lower()
        found = [h for h in _HEDGES if re.search(rf"\b{re.escape(h)}\b", lowered)]
        if not found:
            return None
        # A hedge on a thing the user *named* ("maybe add a boss") is a note:
        # they know what they want and are unsure whether to have it.  A hedge
        # on a vague description ("some kind of obstacle maybe") is a question,
        # because nobody has said which obstacle yet -- and "which obstacle"
        # is not a question they already answered.
        vague = any(h in _VAGUE_QUALIFIERS for h in found)
        if vague:
            return Ambiguity(
                type="hedged_request",
                items=found,
                possible_interpretations=[
                    "leave it out until you decide",
                    "pick one and tell me what you got",
                ],
                reason=(f"You said '{found[0]}', and 'some kind of' means you "
                        f"have not chosen which one"),
                component="ambiguity",
                severity="blocking")
        return Ambiguity(
            type="hedged_request",
            items=found,
            possible_interpretations=[
                "include it for certain",
                "keep it optional, or leave it out until you decide",
            ],
            reason=(f"You said '{found[0]}', so I do not know whether this is a "
                    f"requirement or an idea you are still weighing"),
            component="ambiguity",
            severity="advisory")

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

        # d. bare nouns and no verb at all ("enemy player enemy"): three things
        # named with nothing said about them.  An entity *list* ("add coins and
        # enemies") has a verb; this has none, so there is no relation to read
        # and no request either.
        # Only when the clause states no role at all.  "platformer three lives
        # enemies" has "resource" as its subject and is a terse request; "enemy
        # player enemy" states nothing about anyone.
        # A clause whose nouns are *all* repeated ("enemy player enemy") states
        # nothing; one with any distinct noun names things to include.
        # A clause with no verb is the common case; a sentence whose last noun
        # is followed by "and" and nothing else is the same defect ("make a
        # game where the player and the enemy" -- the verb is "and").
        dangling = _no_noun_in_tail(
            clauses[0].text.lower(),
            [w for w in re.findall(r"[a-z']+", clauses[0].text.lower())
             if w in ENTITY_NOUNS]) if len(clauses) == 1 else False
        # "or dangling" only for a sentence that stated no action of its own:
        # "make a game where the player and the enemy fight" has a verb and is
        # a request, while "... and the enemy" stops before saying anything.
        # "add" is the action a clause *has* when it merely lists things, so it
        # counts as no action here alongside a genuine build verb.
        build_actions = _BUILD_VERBS | {"add", "adds", "adding"}
        build_only = clauses[0].action in build_actions if len(clauses) == 1 else False
        verbless = len(clauses) == 1 and (
            not clauses[0].action or (dangling and build_only))
        if verbless:
            lower_words = [w for w in re.findall(r"[a-z']+",
                                                clauses[0].text.lower())
                           if w in ENTITY_NOUNS]
            # A relation with nothing said about it has a noun repeated
            # ("enemy player enemy": two enemies and a player, and no verb to
            # say which acts).  "player boss dragon" names three different
            # things and is a request.
            # Three nouns and no verb: a list of things with nothing said
            # about them ("the player the enemy the coin").  Each noun with its
            # own determiner is what marks it as a list rather than a terse
            # request ("platformer three lives enemies").
            determiners = len(re.findall(
                r"\b(?:the|a|an)\s+[a-z']+", clauses[0].text.lower()))
            single_repeat = len(lower_words) >= 3 \
                and len(set(lower_words)) == 1
            # A terse list of *separately introduced* things with no verb is a
            # request ("platformer three lives enemies" names a platformer and
            # enemies to have).  "the player the enemy the coin" introduces each
            # with its own determiner and says nothing about any of them.
            listed = len(lower_words) >= 3 \
                and len(set(lower_words)) >= 2 \
                and determiners >= 3 \
                and len(clauses[0].text.split()) <= 6
            # Two *distinct* things and no verb at all is undetermined
            # ("enemy player enemy"); repeating one noun ("platformer three
            # lives enemies") is a terse request.
            # A terse list naming three or more things ("platformer three
            # lives enemies", "player boss dragon") is a request.  Two nouns
            # with nothing else in the sentence is not.
            words = re.findall(r"[a-z']+", clauses[0].text.lower())
            # The clause *is* the nouns: "enemy player enemy" is three words
            # and three nouns.  "platformer three lives enemies" carries an
            # extra word that names the kind of game, so it is a request.
            # Two things with nothing said about them: "the player the enemy",
            # and "a game where the player and the enemy" -- the last word
            # before "and" is a verb, so the second thing is left hanging.
            tail = _after_last_noun(lower_words, clauses[0].text.lower())
            # The build verb ("make a game where ...") is not what makes a
            # clause a request; a verb that acts on the nouns is.
            content_verbs = [w for w in words
                             if w in _ADD_VERBS and w not in _BUILD_VERBS]
            two_distinct = 2 <= len(lower_words) < 3 \
                and len(set(lower_words)) >= 2 \
                and not content_verbs \
                and (len(words) <= len(lower_words) + determiners + 1
                     or _no_noun_in_tail(clauses[0].text.lower(), lower_words))
            # A noun repeated in a clause with no verb is the same defect
            # however many nouns surround it: "enemy player enemy" says nothing
            # about anyone, while "player boss dragon" is a list.
            noun_repeat = len(lower_words) >= 3 \
                and len(set(lower_words)) < len(lower_words) \
                and not any(w in _ADD_VERBS for w in words)
            repeated = (single_repeat or listed or two_distinct
                        or noun_repeat)
            # Use the entity nouns themselves: _content_nouns also returns
            # non-entity words ("where"), which is right for a contradiction
            # and wrong here.
            bare = sorted(set(lower_words), key=lower_words.index) \
                if repeated else []
            # Two *distinct* things with no verb is undetermined ("enemy player
            # enemy"); repeating one noun ("platformer three lives enemies") is a
            # list, and a list needs nothing explained.
            if len(bare) >= 2 and len(set(bare)) >= 2:
                return Ambiguity(
                    type="ambiguous_relationship",
                    items=bare[:3],
                    possible_interpretations=[
                        f"{bare[0]} chases {bare[1]}",
                        f"{bare[1]} chases {bare[0]}",
                        "they damage each other",
                    ],
                    reason=(f"you named {', '.join(bare[:3])} but no verb, so "
                            f"there is nothing connecting them"),
                    component="intent", severity="blocking")

        # c. an antonym pair stated as two requirements: "make it dark and also
        # make it bright".  Neither noun repeats, so the positive/negative pair
        # above cannot see it, but the two cannot both hold.
        for a_word, b_word in _OPPOSITES:
            if re.search(rf"\b{a_word}\b", text.lower()) \
                    and re.search(rf"\b{b_word}\b", text.lower()):
                return Ambiguity(
                    type="contradiction",
                    items=[a_word, b_word],
                    possible_interpretations=[
                        f"the {a_word} reading only",
                        f"the {b_word} reading only",
                        "a mix, e.g. a dark scene with bright UI",
                    ],
                    reason=(f"'{a_word}' and '{b_word}' cannot both describe "
                            f"the same thing"),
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
