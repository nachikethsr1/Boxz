"""Modules C and D -- spelling candidates and their contextual resolution.

Two separate jobs, kept in separate classes because conflating them is how
spell-correctors destroy meaning:

*Generator*  Given an unknown word, produce plausible corrections with an
edit-distance score.  It is generous: it would rather offer five candidates
than miss the right one.

*Resolver*   Decide whether to apply one, using the sentence, the vocabulary,
the user's own names, and -- crucially -- whether the change would merge two
entities the user typed separately.

The "quenn and qween" rule
--------------------------
A word-level correction can be completely safe ("jum" -> "jump", one obvious
candidate) and still be unsafe at the meaning level, because two different
surface forms in one sentence may be two things the user meant to be different.
The resolver therefore returns *word-level* verdicts, and the engine checks
identity collisions across the sentence afterwards.  A corrector that merges
"quenn" and "qween" into one queen has silently deleted a character.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from .lexicon import Vocabulary, tokenize

__all__ = ["Suggestion", "SpellingCandidateGenerator", "ContextualSpellingResolver",
           "Resolution"]

#: Keyboard adjacency, used because "qween" is one key from "queen" and an
#: edit-distance model alone cannot tell that from a random substitution.
_KEYBOARD_ROWS = ("qwertyuiop", "asdfghjkl", "zxcvbnm")
_ADJACENT: Dict[str, Set[str]] = {}
for _row_index, _row in enumerate(_KEYBOARD_ROWS):
    for _i, _ch in enumerate(_row):
        neighbours = set()
        if _i > 0:
            neighbours.add(_row[_i - 1])
        if _i + 1 < len(_row):
            neighbours.add(_row[_i + 1])
        if _row_index > 0:
            above = _KEYBOARD_ROWS[_row_index - 1]
            if _i < len(above):
                neighbours.add(above[_i])
            if _i > 0 and _i - 1 < len(above):
                neighbours.add(above[_i - 1])
        if _row_index + 1 < len(_KEYBOARD_ROWS):
            below = _KEYBOARD_ROWS[_row_index + 1]
            if _i < len(below):
                neighbours.add(below[_i])
        _ADJACENT[_ch] = neighbours


@dataclass
class Suggestion:
    word: str
    score: float
    distance: int
    reason: str = ""

    def to_dict(self) -> dict:
        return {"word": self.word, "score": round(self.score, 3),
                "distance": self.distance, "reason": self.reason}


@dataclass
class Resolution:
    """What the resolver decided for one token."""

    original: str
    corrected: str
    confidence: float
    applied: bool
    reason: str
    alternatives: List[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return self.applied and self.original.lower() != self.corrected.lower()

    def to_dict(self) -> dict:
        return {"original": self.original, "corrected": self.corrected,
                "confidence": round(self.confidence, 3),
                "applied": self.applied, "reason": self.reason,
                "alternatives": list(self.alternatives)}


def damerau_levenshtein(a: str, b: str, max_distance: int = 3) -> int:
    """Edit distance with transpositions, bounded for speed.

    Bounded because the vocabulary is ~300k words: an unbounded scan of every
    word is 300k full DP tables per token.  The bound lets the caller skip a
    word as soon as the length difference exceeds it.
    """
    if a == b:
        return 0
    if abs(len(a) - len(b)) > max_distance:
        return max_distance + 1
    previous_previous: List[int] = []
    previous = list(range(len(b) + 1))
    for i, char_a in enumerate(a, 1):
        current = [i]
        best = i
        for j, char_b in enumerate(b, 1):
            cost = 0 if char_a == char_b else 1
            value = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + cost)
            if (i > 1 and j > 1 and char_a == b[j - 2]
                    and a[i - 2] == char_b):
                value = min(value, previous_previous[j - 2] + 1)
            current.append(value)
            best = min(best, value)
        if best > max_distance:
            return max_distance + 1
        previous_previous, previous = previous, current
    return previous[-1]


class SpellingCandidateGenerator:
    """Suggest corrections for unknown words from the merged vocabulary."""

    def __init__(self, vocab: Vocabulary, max_distance: int = 2,
                 limit: int = 6) -> None:
        self.vocab = vocab
        self.max_distance = max_distance
        self.limit = limit
        self._by_length: Optional[Dict[int, List[str]]] = None
        #: Deleting one character from a word gives a key that survives an
        #: insertion, a substitution or a transposition elsewhere in the word.
        #: An unknown token is matched against the index by its own deletions,
        #: so a lookup costs O(len) probes instead of a scan over every word of
        #: a similar length.  This is the SymSpell idea, applied at distance 1
        #: with a distance-2 verification pass -- it turned a 266 ms request
        #: into a sub-millisecond one, and the corpus vocabulary is 20k words.
        self._deletes: Optional[Dict[str, List[str]]] = None
        #: Words bucketed by their first two characters.  The deletion index
        #: covers one-edit typos and insertions, but two *substitutions* share
        #: no deletion key -- "enemys"/"enemies" differ at two positions and were
        #: simply not in the pool, so the plural never got considered.  A typo
        #: almost never touches both of the first two letters, so the bucket is
        #: a cheap and safe widening.
        self._prefix: Optional[Dict[str, List[str]]] = None
        #: Memoised per-token results.  Requests repeat words constantly ("a",
        #: "the", "player"), and the answer cannot change during one request.
        self._cache: Dict[str, List[Suggestion]] = {}

    def _index(self) -> Dict[int, List[str]]:
        if self._by_length is None:
            self._by_length = self.vocab.similar_length()
        return self._by_length

    def _prefix_index(self) -> Dict[str, List[str]]:
        if self._prefix is None:
            index: Dict[str, List[str]] = {}
            for word in self.vocab.frequencies():
                index.setdefault(word[:2], []).append(word)
            self._prefix = index
        return self._prefix

    def _delete_index(self) -> Dict[str, List[str]]:
        if self._deletes is None:
            index: Dict[str, List[str]] = {}
            for word in self.vocab.frequencies():
                if len(word) < 2:
                    continue
                index.setdefault(word, []).append(word)
                for position in range(len(word)):
                    index.setdefault(word[:position] + word[position + 1:],
                                     []).append(word)
            self._deletes = index
        return self._deletes

    @staticmethod
    def _deletions(word: str) -> Set[str]:
        out = {word}
        for position in range(len(word)):
            out.add(word[:position] + word[position + 1:])
        return out

    def suggestions(self, word: str) -> List[Suggestion]:
        """Rank candidates by distance, frequency, and keyboard likelihood."""
        lower = word.lower()
        if len(lower) < Vocabulary.MIN_CORRECT_LEN:
            return []
        if self.vocab.is_protected(lower):
            return []
        cached = self._cache.get(lower)
        if cached is not None:
            return cached

        delete_index = self._delete_index()
        # Candidates are every word sharing a deletion with the token (distance
        # 1 reachable via one edit) plus every word whose deletion matches the
        # token (the token has one extra character).  Distance-2 pairs are
        # recovered because a single deletion from either side lands on the
        # same key.
        pool: Set[str] = set()
        for key in self._deletions(lower):
            pool.update(delete_index.get(key, ()))
        # widen with the prefix bucket, filtered to plausible lengths so a
        # three-letter word no longer scans every word starting with the same
        # two letters
        low, high = len(lower) - self.max_distance, len(lower) + self.max_distance
        for candidate in self._prefix_index().get(lower[:2], ()):
            if low <= len(candidate) <= high:
                pool.add(candidate)
        found: List[Suggestion] = []
        for candidate in pool:
            if candidate == lower:
                continue
            distance = damerau_levenshtein(lower, candidate, self.max_distance)
            if distance > self.max_distance:
                continue
            found.append(Suggestion(candidate, 0.0, distance))
        if not found:
            return []

        for suggestion in found:
            suggestion.score = self._score(lower, suggestion)

        # Collapse duplicates ("color"/"color" from two sources).
        best: Dict[str, Suggestion] = {}
        for suggestion in found:
            current = best.get(suggestion.word)
            if current is None or suggestion.score > current.score:
                best[suggestion.word] = suggestion
        ranked = sorted(best.values(), key=lambda s: (-s.score, s.word))
        result = ranked[:self.limit]
        self._cache[lower] = result
        return result

    def _score(self, original: str, suggestion: Suggestion) -> float:
        """A heuristic score in 0..1, combining four independent signals."""
        # 1. Edit distance, refined by where the edits fall.  A dropped vowel
        #    in the middle of a word ("platfomer") is the common typo; a
        #    changed leading character is a different word.  Counting both as
        #    "one edit" is what made "collet" prefer "bullet" over "collect".
        similarity = 1.0 - (suggestion.distance / max(len(original), 1))
        similarity = 0.5 * similarity + 0.5 * self._pattern_similarity(
            original, suggestion.word)

        # 2. Frequency: a common word is a likelier target than an obscure one.
        #    log-scaled so one very common word does not swamp distance.
        freq = self.vocab.rank(suggestion.word)
        frequency = min(1.0, math.log1p(freq) / math.log1p(1000))

        # 3. Keyboard adjacency: a substitution that is one key away is far
        #    more likely than one across the keyboard.
        keyboard = self._keyboard_similarity(original, suggestion.word)

        # 4. Length sanity: a correction must not drop most of the word.
        if len(suggestion.word) < max(2, len(original) - 2):
            return 0.0

        # 5. Domain: in a request about a game, game terminology wins.  This is
        #    what makes "qween" -> "queen" rather than "tween", and it is a
        #    fact about the request, not about English.
        domain = 1.0 if self.vocab.is_domain(suggestion.word) else 0.0

        # 6. Morphology: an inflection of a real word counts as a real word.
        #    "enemys" is not in any dictionary, but it is obviously the plural
        #    of "enemy"; "enemies" is close enough to win only if base forms
        #    are considered, because plain edit distance prefers "enemy".
        morph = self._morphology_bonus(original, suggestion.word)

        score = (0.42 * similarity + 0.20 * frequency
                 + 0.18 * domain + 0.12 * keyboard
                 + 0.05 * (suggestion.distance <= 1) + morph)
        suggestion.reason = (
            f"distance={suggestion.distance} freq={freq} "
            f"domain={domain:.0f} keyboard={keyboard:.2f} morph={morph:.2f}")
        return round(score, 4)

    @staticmethod
    def _pattern_similarity(original: str, candidate: str) -> float:
        """How much of the original survives *in place*.

        Uses the longest common subsequence, normalised.  A dropped letter or a
        transposition keeps almost all of the original in order; a substituted
        first letter does not.  This is the signal plain edit distance loses.
        """
        a, b = original, candidate
        if not a or not b:
            return 0.0
        # LCS via rolling rows -- O(len(a)*len(b)), both short.
        previous = [0] * (len(b) + 1)
        for char_a in a:
            current = [0]
            for j, char_b in enumerate(b, 1):
                current.append(previous[j - 1] + 1 if char_a == char_b
                               else max(previous[j], current[j - 1]))
            previous = current
        lcs = previous[-1]
        return lcs / max(len(a), len(b))

    @staticmethod
    def _morphology_bonus(original: str, candidate: str) -> float:
        """Reward a candidate that is the correct inflection of a real word.

        Only the plural rule is implemented, because it is the one that matters
        here: "enemys"/"coins"/"bugs" are the common misspellings, and the
        regular English plural is -ies after a consonant+y and -s otherwise.
        """
        # "enemys" -> "enemies": the original wrote a regular -s where English
        # wants -ies.  Reward the candidate that supplies the correct ending.
        if candidate.endswith("ies") and original.endswith("ys") \
                and len(original) > 3:
            if original[:-2] == candidate[:-3]:
                return 0.30
        if candidate.endswith("es") and original.endswith("s") \
                and not candidate.endswith("ies"):
            if original[:-1] == candidate[:-2]:
                return 0.06
        if candidate.endswith("s") and original.endswith("s"):
            return 0.03
        # a bare verb that is missing its final consonant cluster ("jum")
        if candidate.startswith(original) and 0 < len(candidate) - len(original) <= 2:
            return 0.05
        return 0.0

    @staticmethod
    def _keyboard_similarity(original: str, candidate: str) -> float:
        """Fraction of differing positions that are keyboard-adjacent."""
        if len(original) != len(candidate) or not original:
            return 0.0
        differing = 0
        adjacent = 0
        for a, b in zip(original, candidate):
            if a != b:
                differing += 1
                if b in _ADJACENT.get(a, set()):
                    adjacent += 1
        if differing == 0:
            return 1.0
        return adjacent / differing


#: Function words that are common *and* short: a rare rank here is noise in
#: the corpus, not evidence of a typo.  "the" must never be "corrected".
_COMMON_FUNCTION_WORDS = frozenset((
    "the", "a", "an", "and", "or", "but", "if", "of", "to", "in", "on", "at",
    "by", "for", "from", "with", "as", "is", "are", "was", "were", "be", "been",
    "it", "its", "this", "that", "these", "those", "i", "you", "we", "they",
    "he", "she", "him", "her", "them", "my", "your", "our", "their", "me",
    "do", "does", "did", "can", "will", "would", "should", "not", "no",
    "so", "than", "then", "there", "here", "when", "where", "what", "which",
    "who", "how", "why", "all", "any", "some", "one", "two", "up", "down",
    "out", "off", "over", "under", "into", "onto", "about", "like", "just"))


#: Short everyday words whose corpus rank is low for the wrong reason (they
#: are rare in public-domain prose) but which are never typos.
_COMMON_CONTENT_WORDS = frozenset(
    "four five six seven eight nine ten three two one zero hundred thousand "
    "million first second third last next each every both few many much more "
    "most less least half whole big small large long short high low fast slow "
    "new old good bad dark light hard easy red blue green black white gold "
    "left right top bottom plus minus times".split())


def _is_plural_form(word: str) -> bool:
    """True when the token looks plural as typed, including a mistyped "z"."""
    return word.endswith(("s", "z"))


def _stem(word: str) -> str:
    """A crude English stem: enough to compare a word with its plural.

    "enemies" -> "enemy", "boxes" -> "box", "collectibles" -> "collectible".
    """
    # A final "z" is an "s" typed one key over, which is the commonest plural
    # typo: "coinz" is "coins".
    if word.endswith("z") and len(word) > 3:
        word = word[:-1] + "s"
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("s") and len(word) > 3:
        without_s = word[:-1]
        if (word.endswith("es")
                and without_s[:-1].endswith(("s", "x", "z", "ch", "sh", "o"))):
            return word[:-2]
        return without_s
    return word


def _first_edit_is_insertion_or_deletion(a: str, b: str) -> bool:
    """True when the first difference between a and b is a missing letter.

    "plformer"/"platformer": the mismatch is an absent "at".  "zorble"/
    "zombie": the mismatch is "r" where "m" should be, which is a different
    word rather than a typo of the same one.
    """
    a, b = a.lower(), b.lower()
    if len(b) <= len(a):
        return False
    index = _shared_prefix(a, b)
    # the extra characters in b, rest of the word continuing after them
    for skipped in range(1, len(b) - len(a) + 1):
        if b[index + skipped:] == a[index:]:
            return True
    return False


def _shared_prefix(a: str, b: str) -> int:
    count = 0
    for x, y in zip(a.lower(), b.lower()):
        if x != y:
            break
        count += 1
    return count


def _is_subsequence(needle: str, haystack: str) -> bool:
    """True when every letter of needle appears in haystack, in order."""
    it = iter(haystack)
    return all(char in it for char in needle)


class ContextualSpellingResolver:
    """Apply a candidate only when the sentence supports it.

    The thresholds are heuristics, and are named here rather than inlined so
    they can be tuned from the evaluation suite instead of guessed at in code.
    """

    #: Above this, apply silently.
    APPLY = 0.72
    #: Above this, apply but record the change as uncertain.
    HESITANT = 0.55
    #: Below this, leave the word alone and let ambiguity detection decide
    #: whether it matters.
    FLOOR = 0.40

    #: Words whose presence next to an unknown token is evidence for a
    #: particular correction.  This is what turns "the player jum over enemies"
    #: into jump: the sentence is about motion and verticality.
    _CONTEXT_HINTS: Dict[str, Set[str]] = {
        "jump": {"player", "over", "platform", "platformer", "high", "up",
                 "gap", "obstacle", "leap"},
        "enemies": {"player", "attack", "avoid", "red", "kill", "fight",
                    "patrol", "monster", "shoot"},
        "coins": {"collect", "score", "pick", "grab", "counter", "hud"},
        "queen": {"king", "character", "boss", "palace", "end", "goal"},
        "platformer": {"game", "make", "level", "jump", "genre"},
        "collect": {"coins", "items", "gems", "score"},
        "invincible": {"damage", "health", "god", "hit"},
        "gravity": {"fall", "jump", "physics", "float"},
        "collision": {"hit", "wall", "platform", "solid"},
    }

    def __init__(self, generator: SpellingCandidateGenerator,
                 vocab: Vocabulary) -> None:
        self.generator = generator
        self.vocab = vocab

    @staticmethod
    def _same_lemma(a: str, b: str) -> bool:
        """True when two words are forms of one word, not two meanings.

        "player"/"play" and "hearts"/"hurts" are not: a suffix that changes the
        part of speech is a different word.  "coin"/"coins" and
        "collectible"/"collectibles" are, and a tie between them is a grammar
        question -- so the closer form is taken instead of asking the user.
        """
        sa, sb = _stem(a), _stem(b)
        if sa == sb:
            return True
        for suffix in ("er", "ers", "ing", "ed", "ly", "ness", "ment", "ion"):
            if sa == sb + suffix or sb == sa + suffix:
                return False
        return False

    def _inflection_fallback(self, token: str) -> Optional[Resolution]:
        """Correct a misspelled *form* of a known word.

        "colectable" is not close enough to "collectible" to clear the apply
        floor, but "collect" is a known word and "-able" is a suffix the user
        clearly meant.  Matching a known stem plus a real suffix is far less
        risky than raising the floor, which would make the corrector rewrite
        things it should leave alone.
        """
        lowered = token.lower()
        for suffix in ("able", "ible", "tion", "sion", "ness", "ment",
                       "ing", "ily"):
            if not lowered.endswith(suffix) or len(lowered) <= len(suffix) + 2:
                continue
            stem = lowered[:-len(suffix)]
            # The stem itself may be misspelled ("colect" for "collect"), so
            # ask the candidate generator about it as well as exact forms --
            # the suffix is what tells us these letters are a stem at all.
            near = [c.word for c in self.generator.suggestions(stem)
                    if self.vocab.known(c.word)]
            # A game word beats a plain one of the same stem: "colectable"
            # means the game's collectible, not the adjective "collectable".
            near.sort(key=lambda w: not self.vocab.is_domain(w))
            for candidate in near + [stem, stem + "e",
                                     stem[:-1] if stem.endswith("e") else stem]:
                if self.vocab.known(candidate) and len(candidate) >= 4:
                    corrected = candidate + suffix
                    # The -ible/-able ending is what changes, so compare the
                    # words up to it rather than as subsequences.
                    body = corrected.rstrip("ableible")
                    for word in self.generator.suggestions(corrected):
                        if (self.vocab.is_domain(word.word)
                                and word.word.endswith(("ible", "able"))
                                and word.word.rstrip("ibleable") == body):
                            corrected = word.word
                            break
                    return Resolution(token, corrected, 0.7, True,
                                      f"corrected to {corrected} (known stem "
                                      f"'{candidate}' + suffix '{suffix}')")
        return None

    def resolve_token(self, token: str,
                      context_words: Sequence[str]) -> Resolution:
        """Decide one token in the light of its sentence."""
        lower = token.lower()

        # A misspelled form of a game word is corrected even though the typo
        # itself is "known" to the lexicon: "colectable" is in the corpus, but
        # no game request means it -- it means "collectible".  Restricted to
        # domain words so ordinary vocabulary is still never rewritten.
        if self.vocab.known(lower) and not self._inflection_fallback(lower) is None \
                and self.vocab.rank(lower) < 400:
            fallback = self._inflection_fallback(lower)
            if fallback is not None and self.vocab.is_domain(fallback.corrected):
                return fallback

        # A word the corpus almost never uses, one edit from a word that is far
        # more common, is a typo: "whit" for "with".  The rank is corpus
        # evidence, and the gap has to be large -- a frequently used word is
        # not corrected however close another spelling stands, which is what
        # keeps "four" from becoming "for" and "were" from becoming "where".
        if (self.vocab.known(lower) and self.vocab.rank(lower) < 100
                and lower not in _COMMON_FUNCTION_WORDS
                and lower not in _COMMON_CONTENT_WORDS):
            for suggestion in self.generator.suggestions(lower):
                # One edit, or the same letters in a different order: "whit"
                # for "with" only moves a letter, and it is still two edits.
                transposed = (sorted(suggestion.word) == sorted(lower)
                              and suggestion.word[:1] == lower[:1])
                if (suggestion.distance <= 1 or transposed) \
                        and suggestion.word not in _COMMON_CONTENT_WORDS \
                        and self.vocab.rank(suggestion.word) >= 1000:
                    return Resolution(
                        token, suggestion.word, 0.7, True,
                        f"corrected to {suggestion.word} ('{lower}' is rare in "
                        f"the corpus and one edit away)")

        # A word we know is left exactly as the user typed it.  Correcting known
        # words is how a corrector "fixes" a legitimate informal spelling -- and
        # "my rom" would become "my from", which is worse than the typo.
        if self.vocab.known(lower):
            return Resolution(token, token, 1.0, False, "known word")
        if self.vocab.is_protected(lower):
            return Resolution(token, token, 1.0, False, "user-defined term")
        if len(lower) < Vocabulary.MIN_CORRECT_LEN:
            return Resolution(token, token, 1.0, False, "too short to correct")

        # A capitalised word that is a known word in lower case is the same
        # word: "Make" is "make".  Without this, every sentence-initial capital
        # was an unknown token and could be "corrected" ("Make" -> "makes"),
        # which is both wrong and the kind of change that alters a sentence's
        # meaning.
        if token[:1].isupper() and self.vocab.known(lower):
            return Resolution(token, token, 1.0, False, "known word (capitalised)")
        # A sentence-initial capital of a word the engine does not list is still
        # probably that word; do not rewrite casing and do not correct it unless
        # it is clearly a typo.  "Add" must stay "Add", not become "adds".
        if token[:1].isupper() and self.vocab.known(lower + "s"):
            return Resolution(token, token, 0.9, False,
                              "capitalised form of a known word")

        candidates = self.generator.suggestions(lower)
        if not candidates:
            return Resolution(token, token, 0.0, False,
                              "no candidate in vocabulary")

        # Context re-ranking: a candidate that appears alongside words the
        # sentence actually contains gets a boost.  This is what separates
        # "jum" -> "jump" (sentence says player/over/enemies) from "jum" -> "rum".
        context = {w.lower() for w in context_words}
        re_ranked = []
        for candidate in candidates:
            hints = self._CONTEXT_HINTS.get(candidate.word, set())
            overlap = len(hints & context)
            boost = min(0.18, 0.06 * overlap)
            re_ranked.append((candidate.score + boost, candidate, overlap))
        re_ranked.sort(key=lambda item: (-item[0], item[1].word))

        top_score, top, overlap = re_ranked[0]
        runner = re_ranked[1] if len(re_ranked) > 1 else None

        # Two candidates that are equally good and *different words* is not a
        # spelling problem, it is an ambiguity.  Do not pick between them --
        # unless one is game terminology and the other is not, because a
        # request about a game is not ambiguous between the two.
        if runner is not None and runner[1].word != top.word:
            gap = top_score - runner[0]
            top_domain = self.vocab.is_domain(top.word)
            runner_domain = self.vocab.is_domain(runner[1].word)
            # "enemy" and "enemies" are the same thing singular and plural; a
            # tie between them is a grammar question, not a meaning question,
            # and asking the user about it would be the unnecessary
            # clarification this engine is supposed to avoid.
            same_lemma = self._same_lemma(top.word, runner[1].word)
            stem = _stem(token.lower())
            same_stem = [c for c in (top, runner[1])
                         if _stem(c.word.lower()) == stem]
            # ...if the two candidates share a stem that survives the typo.
            # "enemys" stems to "enemy" like "enemies" does; "coinz" stems to
            # "coinz" while "coins" stems to "coin" -- the z/s slip is common
            # but not a rule the stemmer can assume.
            if same_stem and same_stem[0].word.lower().endswith(
                    "s") == token.lower().endswith(("s", "z")):
                # A typo is a *form* of one word; the form the user typed tells
                # which: "enemys" ends in -s, so it is the plural "enemies",
                # while "coinz" does not and is the singular "coins" is not.
                typed_plural = _is_plural_form(token.lower())
                chosen = min(same_stem, key=lambda c: (
                    c.word.lower().endswith("s") != typed_plural,
                    c.distance, -len(c.word)))
                return Resolution(token, chosen.word, round(top_score, 3), True,
                                  f"corrected to {chosen.word} (score "
                                  f"{top_score:.2f}, same stem and number as "
                                  f"typed)",
                                  alternatives=[c.word for c in same_stem
                                                if c is not chosen])
            if same_lemma:
                # Two forms of one word are a grammar question, not a meaning
                # question: take the closer one instead of refusing.  "playr"
                # is "player", not "play"; "coinz" is "coins", not "coin".
                # Prefer the form whose number the user typed: "enemys" is a
                # plural, so "enemies" is right and "enemy" is not.
                typed_plural = _is_plural_form(token.lower())

                def rank(candidate):
                    is_plural = candidate.word.lower().endswith("s")
                    return (candidate.distance,
                            is_plural != typed_plural,
                            -len(candidate.word))

                closer = min((top, runner[1]), key=rank)
                return Resolution(token, closer.word, round(top_score, 3), True,
                                  f"corrected to {closer.word} "
                                  f"(score {top_score:.2f}, same word as "
                                  f"{runner[1].word})",
                                  alternatives=[runner[1].word])
            if gap < 0.06 and top_domain == runner_domain:
                # A dropped letter is the commonest typo, so when exactly one
                # candidate contains the original in order, it is the one the
                # user meant: "playr" is "player", not "play"; "harts" is
                # "hearts", not "hurts".
                # Compare with the suffix position removed, so "enemys" and
                # "coinz" are about "enem"/"coin" rather than about the letters
                # an inserted "i" happens to align with.
                # Same stem plus the same number is the form the user typed:
                # "enemys" is "enemies" (stem "enemy") and "coinz" is "coins".
                # A plain subsequence test cannot see this -- "enemy" is not a
                # subsequence of "enemies", because -y becomes -ies.
                stem = _stem(token.lower())
                same_stem = [c for c in (top, runner[1])
                             if _stem(c.word.lower()) == stem]
                if len(same_stem) == 1:
                    chosen = same_stem[0]
                    return Resolution(token, chosen.word, round(top_score, 3),
                                      True,
                                      f"corrected to {chosen.word} (score "
                                      f"{top_score:.2f}, same stem as typed)",
                                      alternatives=[runner[1].word])
                body = token.lower().rstrip("s") if token.lower().endswith("s") \
                    else token.lower().rstrip("z")
                contains = [c for c in (top, runner[1])
                            if _is_subsequence(body, c.word.lower())]
                if len(contains) == 1:
                    chosen = contains[0]
                    return Resolution(token, chosen.word, round(top_score, 3),
                                      True,
                                      f"corrected to {chosen.word} (score "
                                      f"{top_score:.2f}, contains the typed "
                                      f"letters in order)",
                                      alternatives=[runner[1].word])
                return Resolution(
                    token, token, round(top_score, 3), False,
                    f"ambiguous spelling: {top.word} vs {runner[1].word} both fit",
                    alternatives=[top.word, runner[1].word])

        fallback = self._inflection_fallback(token)
        if fallback is not None:
            return fallback
        if top_score < self.FLOOR:
            return Resolution(token, token, round(top_score, 3), False,
                              f"no confident correction (best {top.word} "
                              f"{top_score:.2f})",
                              alternatives=[c.word for _, c, _ in re_ranked[:3]])

        apply = top_score >= self.APPLY or (
            # A game word two edits away is still the game word: "plformer" is
            # "platformer".  The corpus-free vocabulary has a smaller candidate
            # pool, so these score lower than they should.
            # The shared prefix is what separates a typo of a game word from an
            # invented name: "plformer" starts like "platformer", "zorble" does
            # not start like "zombie".
            self.vocab.is_domain(top.word) and top_score >= 0.65
            and top.distance <= 2 and len(token) >= 6
            and (_shared_prefix(token, top.word) >= 3
                 # a missed letter right after a shared opening is the same
                 # case: "plformer" for "platformer".  "zorble" for "zombie"
                 # is not -- that is substitution, not a dropped letter.
                 or (_shared_prefix(token, top.word) >= 2
                     and _first_edit_is_insertion_or_deletion(
                         token, top.word))))
        reason = (f"{top.word} (score {top_score:.2f}"
                  + (f", {overlap} context word(s)" if overlap else "") + ")")
        return Resolution(token, top.word, round(top_score, 3), apply,
                          ("corrected to " if apply else "candidate, not applied: ")
                          + reason,
                          alternatives=[c.word for _, c, _ in re_ranked[1:3]])
