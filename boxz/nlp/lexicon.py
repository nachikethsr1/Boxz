"""Vocabulary for the Language Understanding Engine.

Four sources, deliberately separated because they answer different questions:

*frequency*      a word is real and common -- from the corpus already in this
                 repository (``data/processed/live_corpus.txt``).  Built once,
                 cached, and merged with a small builtin list so the engine
                 still works if the corpus is absent.
*domain*         game-development and Boxz terminology that a general corpus
                 does not contain often enough (``platformer``, ``hitbox``,
                 ``respawn``).  Hand-curated, ~200 words, no dependency.
*skill*          the identifiers and vocabulary of the actual skill registry,
                 read from ``data/skills`` at load time.  This is what makes
                 "make the player dash" resolvable to a real capability.
*user*           words the user introduced.  Once someone names a character
                 "Qween", every later turn must leave that spelling alone.

The critical behaviour is the last one.  A spelling corrector that keeps
"fixing" a user's invented name is worse than no corrector, because it silently
rewrites the user's world.  ``learn()`` makes a word immune to correction, and
``is_protected()`` is checked before any candidate is applied.

No large dictionary is shipped.  The corpus vocabulary is ~700k words of text
that this repository already had; building the frequency table takes about
0.4 s and is cached to disk.
"""
from __future__ import annotations

import collections
import json
import os
import pathlib
import re
import time
from typing import Dict, Iterable, List, Optional, Set

__all__ = ["Vocabulary", "DEFAULT_CORPUS", "DOMAIN_WORDS",
           "CORE_WORDS"]

DEFAULT_CORPUS = pathlib.Path("data/processed/live_corpus.txt")
CACHE_PATH = pathlib.Path("data/nlp/lexicon.json")

#: Core English the engine needs whether or not the corpus is present.  Kept
#: separate from DOMAIN_WORDS because these are *not* game terminology: marking
#: "the" as domain vocabulary would let it outrank real candidates when ranking
#: corrections.
CORE_WORDS: Dict[str, int] = {
    # Things a game request names that the corpus lacks.  These are ordinary
    # nouns, not names: reporting "I do not recognise lasers" tells the user
    # nothing they did not already know.
    "laser": 600, "lasers": 600, "asteroid": 600, "asteroids": 600,
    "floor": 600, "floors": 600, "wall": 600, "walls": 600,
    "plum": 600, "plums": 600, "traffic": 600, "block": 600, "blocks": 600,
    "puzzle": 600, "puzzles": 600, "race": 600, "racing": 600,
    "tower": 600, "towers": 600, "maze": 600, "mazes": 600,
    "boss": 600, "bosses": 600, "lava": 600, "ice": 600, "sand": 600,
    "disappear": 600, "disappears": 600, "vanish": 600, "vanishes": 600,
    "rotate": 600, "rotates": 600, "slide": 600, "slides": 600,
    # "double jump", "double the coins" -- an ordinary modifier the corpus
    # happens not to contain.
    # Everyday words whose absence made the no-corpus vocabulary rewrite them:
    # "some kind of" became "some king of", which changes the sentence.
    # Ordinary nouns and verbs a game request uses.  The corpus is public-domain
    # prose, so it lacks most of the vocabulary of games and of ordinary life;
    # treating each of these as a possible name asked a question nobody could
    # answer.
    "turret": 600, "turrets": 600, "tower": 600, "towers": 600,
    "cat": 700, "cats": 700, "dog": 700, "dogs": 700, "fish": 700,
    "bird": 600, "birds": 600, "horse": 600, "robot": 600, "robots": 600,
    "quiz": 600, "question": 600, "questions": 700, "answer": 600,
    "answers": 600, "rhythm": 600, "music": 700, "song": 600, "songs": 600,
    "shop": 700, "shops": 700, "buy": 700, "buys": 700, "buying": 700,
    "bought": 600, "sell": 600, "sells": 600, "upgrade": 600, "upgrades": 600,
    "grapple": 600, "grappling": 600, "hook": 600, "hooks": 600,
    "prison": 600, "escape": 600, "escapes": 600, "escaping": 600,
    "friend": 700, "friends": 700, "ghost": 600, "ghosts": 600,
    "rock": 600, "rocks": 600, "falling": 600, "trap": 600, "traps": 600,
    "camera": 600, "shop": 600, "upgrade": 600, "place": 700, "places": 700,
    # Mood and difficulty words a game request uses.  "calming" was being
    # corrected to "canting", which changes what the user asked for.
    # Spellings the corpus uses in one form only, or not at all.  Each of these
    # was being treated as a possible name by the no-corpus vocabulary.
    "pet": 700, "pets": 700, "2d": 600, "3d": 600, "fighting": 700,
    "fight": 700, "fights": 700, "cook": 600, "cooking": 600, "fish": 700, "fishing": 600, "dinosaur": 600,
    "dinosaurs": 600, "city": 700, "cities": 700, "build": 800,
    "building": 700, "multiplayer": 600, "people": 700, "person": 700,
    "pretty": 700, "graphics": 600, "sword": 600, "swords": 600,
    "weather": 600, "plane": 600, "car": 700, "train": 600, "boat": 600,
    "teach": 600, "teaches": 600, "maths": 600, "math": 600, "defence": 600, "defense": 600, "defending": 600, "attack": 700,
    "attacks": 700, "attackers": 600, "enemies": 700, "enemy": 700,
    "lives": 700, "points": 700, "score": 800, "scores": 700,
    "levels": 700, "stages": 600, "rounds": 600, "waves": 600,
    "calm": 700, "calming": 700, "scary": 600, "relaxing": 600, "soothing": 600,
    "spooky": 600, "terrifying": 600, "cheerful": 600, "happy": 700,
    "sad": 700, "cute": 600, "cosy": 600, "cozy": 600, "gentle": 600,
    "hard": 700, "easy": 700, "difficult": 700, "simple": 800,
    "kind": 800, "kinds": 700, "sort": 800, "sorts": 700,
    "type": 700, "types": 700, "something": 900, "anything": 800,
    "everything": 700, "nothing": 800, "someone": 800, "anyone": 700,
    "double": 700,
    "triple": 600,
    "half": 600,
    # Introducing a name ("a bot named R2D2").  "named" itself is not a name,
    # and without it in the vocabulary the engine asks whether "named" is a
    # name the user wants kept.
    "named": 800,
    "called": 800,
    "written": 600,
    "titled": 600,
    "make": 1000,
    "makes": 900,
    "made": 900,
    "making": 900,
    "build": 900,
    "builds": 800,
    "create": 1000,
    "creates": 800,
    "created": 700,
    "give": 900,
    "gives": 800,
    "want": 1000,
    "wants": 900,
    "need": 1000,
    "needs": 900,
    "use": 1000,
    "uses": 900,
    "put": 900,
    "make it": 800,
    # function words: a request is unreadable without them, and they are the
    # words most likely to be flagged "unknown" when the corpus is absent
    "using": 1000, "via": 900, "before": 1000, "during": 900, "across": 900,
    "between": 1000, "among": 900, "within": 900, "along": 900,
    "toward": 900, "because": 1000, "since": 900, "until": 900,
    "unless": 900, "though": 900, "although": 900, "whether": 900,
    "either": 900, "neither": 900, "both": 1000, "such": 900, "own": 900,
    "the": 1200,
    "and": 1200,
    "with": 1200,
    "for": 1100,
    "from": 1100,
    "that": 1100,
    "this": 1100,
    "when": 1000,
    "where": 1000,
    "what": 1000,
    "which": 1000,
    "while": 900,
    "into": 1000,
    "onto": 900,
    "over": 1000,
    "under": 900,
    "about": 1000,
    "around": 900,
    "through": 900,
    "player": 1000,
    "game": 1100,
    "games": 900,
    "where": 1000,
    "jump": 1000,
    "jumps": 900,
    "jumping": 900,
    "collect": 900,
    "collects": 800,
    "collecting": 800,
    "coins": 800,
    "coin": 800,
    "enemy": 1000,
    "enemies": 1000,
    "attack": 900,
    "attacks": 800,
    "move": 1000,
    "moves": 900,
    "moving": 900,
    "can": 1200,
    "will": 1100,
    "should": 1000,
    "must": 900,
    "may": 900,
    "is": 1200,
    "are": 1200,
    "be": 1200,
    "was": 1100,
    "were": 1000,
    "has": 1100,
    "have": 1200,
    "had": 1100,
    "do": 1100,
    "does": 1000,
    "did": 1000,
    "it": 1200,
    "they": 1100,
    "them": 1100,
    "their": 1100,
    "there": 1100,
    "then": 1000,
    "than": 1000,
    "so": 1100,
    "not": 1200,
    "no": 1200,
    "all": 1100,
    "one": 1100,
    "two": 1000,
    "three": 900,
    "more": 1000,
    "less": 900,
    "like": 1000,
    "also": 900,
    "just": 1000,
    "only": 1000,
    "very": 900,
    "some": 1000,
    "any": 1000,
    "each": 900,
    "every": 900,
    "other": 900,
    "new": 1000,
    "same": 1000,
    "different": 900,
    "another": 900,
    # Gradable adjectives a modification request is built from ("make it
    # bigger", "make the screen darker").  Without these, every one of them is
    # an "unknown term" and the engine asks a question instead of changing the
    # thing -- the defect the held-out audit reproduced ten times.
    "big": 900, "bigger": 900, "biggest": 800, "small": 900, "smaller": 900,
    "tiny": 800, "huge": 800, "large": 800,
    "fast": 900, "faster": 900, "fastest": 800, "quick": 900, "quicker": 800,
    "slow": 900, "slower": 900,
    "dark": 900, "darker": 900, "bright": 800, "brighter": 800, "light": 900,
    "lighter": 800, "hard": 900, "harder": 900, "easy": 900, "easier": 900,
    "high": 900, "higher": 900, "low": 900, "lower": 900, "long": 900,
    "longer": 800, "short": 900, "shorter": 800, "wide": 800, "wider": 800,
    "strong": 800, "stronger": 800, "weak": 800, "weaker": 800,
    "far": 900, "further": 800, "near": 900, "closer": 800,
    # Adverbs that carry the direction of a modification.
    "away": 1000, "back": 1000, "up": 1000, "down": 1000, "again": 1000,
    "together": 900, "forward": 900, "backward": 800, "sideways": 700,
    "instead": 900, "otherwise": 800, "already": 900, "still": 1000,
    "enough": 900, "too": 1000, "really": 900, "quite": 900, "much": 1000,
}

#: Vocabulary a corpus of public-domain prose will not teach us.  Curated by
#: hand: every entry here is a word a user could reasonably type when asking
#: for a game, and a misspelling of which must resolve to something real.
DOMAIN_WORDS: Dict[str, int] = {
    # genre and structure
    "platformer": 900, "platform": 900, "platforms": 800, "shooter": 800,
    # a misspelling split across two words ("plat former") must survive spelling
    "plat": 700,
    "snake": 800, "runner": 800, "puzzle": 700, "arcade": 800, "roguelike": 600,
    "level": 900, "levels": 800, "stage": 700, "world": 800, "map": 700,
    "checkpoint": 600, "spawn": 600, "spawnpoint": 500, "respawn": 600,
    "boss": 700, "miniboss": 500, "wave": 600, "round": 600, "lobby": 500,
    "sandbox": 600, "tutorial": 700, "cutscene": 600, "gameplay": 800,
    # entities
    "player": 1000, "enemy": 1000, "enemies": 1000, "character": 900,
    "sprite": 800, "avatar": 700, "hero": 800, "villain": 700, "npc": 700,
    "collectible": 800, "collectibles": 800, "coin": 800, "coins": 800,
    "gem": 700, "gems": 700, "powerup": 700, "powerups": 700, "item": 800,
    "obstacle": 700, "obstacles": 700, "projectile": 700, "bullet": 800,
    # verbs a game request actually uses -- in a corpus of Shakespeare these
    # are rare, so without this "collet" corrects to "bullet" instead of
    # "collect", which is the wrong reading of the sentence
    "collect": 900, "collecting": 800, "collected": 700, "grab": 700,
    "pick": 700, "reach": 700, "defeat": 700, "fight": 800, "shoot": 800,
    "avoid": 800, "dodge": 700, "chase": 700, "follow": 700, "escape": 700,
    "win": 900, "lose": 800, "play": 900, "playing": 800, "start": 900,
    "stop": 800, "end": 900, "restart": 800, "generate": 700, "create": 900,
    # characters a game request names
    "queen": 900, "king": 800, "princess": 700, "prince": 700, "knight": 700,
    "wizard": 700, "dragon": 800, "ghost": 700, "slime": 700, "robot": 700,
    "alien": 700, "zombie": 700, "skeleton": 700, "spider": 700, "bat": 700,
    "bullet": 800, "missile": 600, "pickup": 700, "ammo": 700,
    # mechanics
    "jump": 1000, "jumps": 900, "jumping": 900, "doublejump": 600,
    "gravity": 900, "collision": 900, "hitbox": 700, "velocity": 800,
    "acceleration": 700, "friction": 600, "momentum": 600, "physics": 900,
    "movement": 900, "dash": 800, "sprint": 700, "crouch": 700, "slide": 700,
    "climb": 700, "swim": 600, "fly": 700, "teleport": 600, "spawn": 600,
    "attack": 900, "damage": 900, "health": 900, "hitpoints": 700, "invincible": 700,
    "invincibility": 700, "shield": 700, "armor": 700, "heal": 700, "respawn": 700,
    "score": 900, "combo": 700, "streak": 700, "lives": 800, "life": 800,
    "timer": 800, "countdown": 700, "pause": 800, "resume": 800, "restart": 800,
    "wrap": 700, "border": 700, "edge": 700, "edges": 700, "boundary": 700,
    # controls
    "keyboard": 900, "key": 800, "keys": 800, "arrow": 800, "arrows": 800,
    "wasd": 800, "spacebar": 700, "click": 800, "touch": 800, "swipe": 700,
    "joystick": 700, "gamepad": 700, "controller": 800, "mouse": 800,
    "input": 800, "button": 800, "buttons": 800,
    # presentation
    "render": 800, "rendering": 700, "draw": 800, "canvas": 800, "pixel": 800,
    "pixels": 700, "sprite": 800, "animation": 800, "animate": 700, "frame": 800,
    "fps": 700, "resolution": 700, "viewport": 700, "camera": 800,
    "background": 800, "foreground": 600, "palette": 700, "theme": 800,
    "style": 800, "color": 800, "colour": 800, "colors": 800, "neon": 700,
    "retro": 700, "shadow": 700, "gradient": 600, "opacity": 600,
    # ui
    "hud": 800, "overlay": 800, "menu": 800, "toolbar": 700, "panel": 700,
    "widget": 700, "gauge": 600, "bar": 700, "label": 700, "badge": 600,
    # programming
    "javascript": 900, "python": 900, "html": 900, "css": 900, "typescript": 800,
    "nodejs": 700, "npm": 700, "json": 800, "api": 800, "function": 800,
    "variable": 800, "array": 800, "object": 800, "class": 800, "loop": 800,
    "debug": 800, "compile": 700, "runtime": 700, "library": 700, "framework": 800,
    "threejs": 700, "webgl": 700, "opengl": 700, "shader": 700, "engine": 800,
    "boxz": 900, "repo": 700, "git": 700, "commit": 700, "deploy": 700,
    # british/american pairs the corpus may under-represent
    "colour": 800, "colours": 800, "behaviour": 800, "behaviours": 800,
    "centre": 800, "grey": 800, "favourite": 800, "realise": 700,
    # negation/modality vocabulary that must never be "corrected" away
    "cannot": 1000, "dont": 900, "doesnt": 900, "didnt": 900, "wont": 900,
    "isnt": 900, "arent": 900, "cant": 900, "shouldnt": 900, "wouldnt": 900,
    "without": 900, "never": 900, "none": 900, "disable": 800, "disabled": 800,
    "enable": 800, "enabled": 800, "remove": 900, "delete": 900, "avoid": 800,
    "exclude": 800, "except": 800, "unless": 800, "not": 1000, "no": 1000,
}
#: ``bullet`` is listed twice above on purpose -- the dict literal keeps one
#: entry, so it is harmless, but a duplicate in a curated list is a typo signal
#: worth not repeating.  (Left in place rather than silently reordered.)

_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z'\-]*")


def tokenize(text: str) -> List[str]:
    """Split text into alphabetic tokens, keeping internal hyphens/apostrophes."""
    return _TOKEN_RE.findall(text or "")


#: Verbs the parser uses to build a relation between two entities.  These are
#: the ones the vocabulary must know; the rest of the action table is ordinary
#: English the corpus already supplies.
_RELATION_VERBS = (
    "hit", "hits", "hit", "collide", "collides", "touch", "touches", "affect",
    "affects", "interact", "interacts", "react", "reacts", "swap", "swaps",
    "fight", "fights", "attack", "attacks", "chase", "chases", "follow",
    "follows", "avoid", "avoids", "dodge", "dodges", "hurt", "hurts", "collect",
    "collects", "grab", "grabs", "shoot", "shoots", "damage", "damages",
    "destroy", "destroys", "kill", "kills", "jump", "jumps", "run", "runs",
    "running", "move", "moves", "fly", "flies", "climb", "climbs", "swim",
    "swims", "walk", "walks", "fall", "falls", "stand", "stands", "stop",
    "stops", "start", "starts", "spin", "spins", "bounce", "bounces",
)


def _plural(noun: str) -> str:
    """The English plural of a noun, or "" when it is already plural.

    "enemy" -> "enemies", not "enemys": inventing the wrong form makes a
    misspelling look like a known word and silently switches the corrector off.
    """
    if not noun or noun.endswith("s"):
        return ""
    if noun.endswith("y") and len(noun) > 1 and noun[-2] not in "aeiou":
        return noun[:-1] + "ies"
    if noun.endswith(("s", "x", "z", "ch", "sh")):
        return noun + "es"
    return noun + "s"


def _inflections(word: str) -> Tuple[str, ...]:
    """Plural and verb forms of one word, spelled the way English spells them.

    "coin" -> "coins", "coin", "coined", "coining"; "collect" -> "collects",
    "collected", "collecting".  Plain concatenation invents "coinse" and
    "coines", and inventing them makes *misspellings* look like known words,
    which silently disables the corrector.
    """
    if len(word) < 3 or word.endswith(("s", "ed", "ing", "ly")):
        return ()
    out = [word + "s", word + "ed", word + "ing"]
    out.append(word + "es" if word.endswith(("s", "x", "z", "ch", "sh", "o"))
               else word + "s")
    if word.endswith("e"):
        out.append(word + "d")
        out.append(word[:-1] + "ing")
    if len(word) > 2 and word[-1] not in "aeiou" and word[-2] in "aeiou":
        out.append(word + word[-1] + "ing")
        out.append(word + word[-1] + "ed")
    return tuple(dict.fromkeys(o for o in out if o != word))


def _words_the_engine_understands() -> Dict[str, int]:
    """Every word the understanding engine itself gives meaning to.

    Imported lazily: ``sentences`` imports ``lexicon``, so a module-level
    import here would be circular.
    """
    from .sentences import ENTITY_NOUNS, _ACTION_LOOKUP
    words: Dict[str, int] = {}
    # Inflections matter: "coins" and "counts" are both one edit from "coines",
    # and with only the base form known the corrector sees a tie and refuses --
    # which is how a correct misspelling stops correcting.  Nouns get a plural;
    # only verbs get a full conjugation, because "coined" is not a form of the
    # noun "coin" and inventing it makes the typo "coines" resolve to nonsense.
    for noun in ENTITY_NOUNS:
        words[noun] = 800
        plural = _plural(noun)
        if plural:
            words.setdefault(plural, 750)
    # Only the verbs the parser reads as a *relation* ("hit", "collide",
    # "affect") are added.  Looping over the whole action table also added
    # "counts" (from "count"), which then tied with "coins" and stopped a real
    # misspelling from correcting.
    for verb in _RELATION_VERBS:
        words[verb] = 800
    return words


class Vocabulary:
    """A frequency-ranked vocabulary with protection for user-defined words.

    ``known(word)`` answers "is this a word", ``rank`` gives a frequency band
    used for ranking corrections.  Protection is separate from presence: a
    protected word stays known and is never rewritten by a later correction
    pass.
    """

    #: Words shorter than this are never spell-corrected.  "in", "on", "up" and
    #: "at" are one edit from many real words, and correcting them is how a
    #: corrector destroys a sentence.  Here "jum" is 3 chars, so the floor is 3.
    MIN_CORRECT_LEN = 3

    def __init__(self, corpus: Optional[pathlib.Path] = None,
                 domain: Optional[Dict[str, int]] = None,
                 registry: object = None,
                 cache: Optional[pathlib.Path] = None,
                 load_corpus: bool = True) -> None:
        self._rank: Dict[str, int] = {}
        self._protected: Set[str] = set()
        self._user: Dict[str, int] = {}
        self._source_counts: Dict[str, int] = {}
        #: Words that are game/Boxz terminology.  Ranked separately because a
        #: request about a game is far likelier to mean "queen" than "tween",
        #: and no general-corpus frequency can express that.
        self._domain: Set[str] = set()

        self._merge(CORE_WORDS, "core")
        source_domain = DOMAIN_WORDS if domain is None else domain
        self._merge(source_domain, "domain")
        self._domain.update(w.lower() for w in source_domain)

        if load_corpus:
            counts = self._load_or_build_corpus(corpus or DEFAULT_CORPUS,
                                                cache or CACHE_PATH)
            self._merge(counts, "corpus")

        if registry is not None:
            skill_words = self._from_registry(registry)
            self._merge(skill_words, "skills")
            self._domain.update(skill_words)

        # The engine's own tables name words it treats as meaningful: relation
        # verbs ("hit", "collide", "affect"), entity nouns ("box") and actions
        # ("jump").  A word the parser acts on must never be offered for
        # spelling correction -- without this, a vocabulary built without the
        # corpus rewrites "hit" to "git" and "box" to "boxz", and the meaning
        # changes silently.
        self._merge(_words_the_engine_understands(), "engine")
        self._domain.update(_words_the_engine_understands())

    # ---------------------------------------------------------------- loading
    @staticmethod
    def _load_or_build_corpus(path: pathlib.Path,
                              cache: pathlib.Path) -> Dict[str, int]:
        if cache.exists():
            try:
                payload = json.loads(cache.read_text())
                if payload.get("format") == "boxz-lexicon-v1":
                    return {k: int(v) for k, v in payload["words"].items()}
            except Exception:
                pass
        if not path.exists():
            return {}
        started = time.monotonic()
        counter: collections.Counter = collections.Counter()
        try:
            with path.open(encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    counter.update(w.lower() for w in tokenize(line))
        except OSError:
            return {}
        # Keep every word seen at least twice.  Keeping singletons tripled the
        # lexicon for no gain: they were never the intended correction anyway.
        words = {w: c for w, c in counter.items() if c >= 2 and len(w) >= 2}
        try:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps({
                "format": "boxz-lexicon-v1",
                "source": str(path),
                "built_seconds": round(time.monotonic() - started, 2),
                "words": words,
            }))
        except OSError:
            pass
        return words

    @staticmethod
    def _from_registry(registry: object) -> Dict[str, int]:
        """Vocabulary derived from the real skill registry."""
        out: Dict[str, int] = {}
        try:
            skills = list(registry.all())        # type: ignore[attr-defined]
        except Exception:
            return out
        for skill in skills:
            for part in re.split(r"[_\-/\s]+", skill.id):
                if len(part) > 2:
                    out[part] = out.get(part, 0) + 600
            for word in tokenize(getattr(skill, "description", "") or ""):
                low = word.lower()
                if len(low) > 3:
                    out[low] = out.get(low, 0) + 300
        for slot in {s for skill in skills for s in getattr(skill, "provides", ())}:
            for part in re.split(r"[:_\-]+", slot):
                if len(part) > 2:
                    out[part] = out.get(part, 0) + 400
        return out

    #: A general corpus is 700k words of Shakespeare, philosophy and licence
    #: text.  "collect" occurs 4 times there; "bullet" 800.  That ratio says
    #: nothing about a game request, so domain words are lifted to a floor
    #: instead of being trusted to outrank a corpus that never saw a game.
    DOMAIN_FLOOR = 700

    def _merge(self, words: Dict[str, int], source: str) -> None:
        added = 0
        floor = self.DOMAIN_FLOOR if source in ("domain", "skills") else 0
        for word, count in words.items():
            low = word.lower()
            if floor:
                count = max(int(count), floor)
            if low in self._rank:
                self._rank[low] = max(self._rank[low], int(count))
            else:
                self._rank[low] = int(count)
                added += 1
        self._source_counts[source] = added

    # ------------------------------------------------------------------ api
    def __len__(self) -> int:
        return len(self._rank)

    def known(self, word: str) -> bool:
        return word.lower() in self._rank

    def rank(self, word: str) -> int:
        return self._rank.get(word.lower(), 0)

    def frequencies(self) -> Dict[str, int]:
        """Read-only view; used by the candidate generator's ranking."""
        return self._rank

    def learn(self, word: str, protect: bool = True) -> None:
        """Add a word the user introduced.  Protected words are never corrected."""
        clean = (word or "").strip()
        if not clean:
            return
        low = clean.lower()
        self._user[low] = self._user.get(low, 0) + 1000
        self._rank[low] = self._rank.get(low, 0) + 1000
        if protect:
            self._protected.add(low)

    def is_protected(self, word: str) -> bool:
        return word.lower() in self._protected

    def is_domain(self, word: str) -> bool:
        """True for game-development / Boxz terminology."""
        return word.lower() in self._domain

    def protected(self) -> List[str]:
        return sorted(self._protected)

    def stats(self) -> dict:
        return {
            "words": len(self._rank),
            "by_source": dict(self._source_counts),
            "protected": len(self._protected),
        }

    # --------------------------------------------------- candidates support
    def similar_length(self) -> Dict[int, List[str]]:
        """Words grouped by length, so candidate search only visits lengths
        within edit distance 2 -- otherwise a 800k lexicon makes every lookup
        a full scan."""
        groups: Dict[int, List[str]] = collections.defaultdict(list)
        for word in self._rank:
            groups[len(word)].append(word)
        return dict(groups)
