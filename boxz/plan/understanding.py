"""Understand a request before deciding anything about it.

This is the layer that turns

    "Make me a Mario-style platformer where a blue player escapes
     red enemies and reaches a queen"

into a structure the decision engine can reason over: a task type, a genre, the
concepts the user asked for, the colour/quantity preferences, and — crucially —
**which of those concepts Boxz has no skill for**.

Three deliberate design choices:

1. **It is deterministic, and that is a feature at this stage.**  The neural
   model is not trained for this yet, and pretending it is would make every
   integration test flaky.  Everything here is a pure function of the text plus
   the skill registry, so it can be unit-tested exhaustively.  The model can
   replace the *decision* layer later; this stays as the fallback and as the
   validator (a model blueprint that contradicts a confidently-extracted
   requirement is rejected).

2. **Concepts are mapped through the registry, not hardcoded.**  ``"jumping"``
   becomes ``gravity_jump`` because the registry says that skill exists and
   covers the concept.  Add a skill, and understanding picks it up.

3. **Gaps are first-class.**  ``"a boss fight"`` produces a
   :class:`CapabilityGap` rather than being silently dropped, so the system can
   say "I cannot do that yet" instead of building something else and calling it
   done.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from ..skills.registry import SkillRegistry

__all__ = [
    "Concept",
    "CapabilityGap",
    "Understood",
    "understand",
    "CONCEPTS",
    "GENRES",
]


# --------------------------------------------------------------------- data
@dataclass(frozen=True)
class Concept:
    """A thing a user can ask for, and how to recognise it in text."""

    name: str
    #: Which skill realises it.  ``None`` means Boxz has no skill for it yet,
    #: which is a *finding*, not an error.
    skill: Optional[str]
    patterns: Tuple[str, ...]
    #: True when the concept is essential to the genre rather than a flourish.
    essential: bool = False


@dataclass
class CapabilityGap:
    """Something the user asked for that Boxz cannot do."""

    concept: str
    phrase: str
    reason: str = "no skill provides this capability"

    def to_dict(self) -> dict:
        return {"concept": self.concept, "phrase": self.phrase,
                "reason": self.reason}


@dataclass
class Understood:
    """The structured reading of one user request."""

    text: str
    task: str = "chat"
    goal: str = ""
    genre: Optional[str] = None
    concepts: List[str] = field(default_factory=list)
    skills: List[str] = field(default_factory=list)
    gaps: List[CapabilityGap] = field(default_factory=list)
    colors: Dict[str, str] = field(default_factory=dict)
    counts: Dict[str, int] = field(default_factory=dict)
    preferences: Dict[str, str] = field(default_factory=dict)
    constraints: List[str] = field(default_factory=list)
    unknown_entities: List[str] = field(default_factory=list)
    is_modification: bool = False
    needs_research: bool = False
    research_reasons: List[str] = field(default_factory=list)
    needs_clarification: bool = False
    clarification: str = ""
    assumptions: List[str] = field(default_factory=list)
    #: The villain's kind, when the conversation confirmed one ("robot").
    #: Carried as a value, not re-parsed from the sentence, because the sentence
    #: that confirmed it may be four turns ago.
    villain: str = ""
    #: The player character's kind, when one was confirmed.
    hero_kind: str = ""
    #: Abilities decided for a named object: {"villain": "laser"}.
    abilities: Dict[str, str] = field(default_factory=dict)
    #: The antagonists, when the conversation supplied them as a cast.  Empty
    #: for a single-villain request, which keeps the Patch 1 path unchanged.
    villains: List[Dict[str, Any]] = field(default_factory=list)
    #: Things the user explicitly forbade ("no enemies", "without coins").
    #: Produced by the language engine and honoured by the planner; empty when
    #: nothing negated was recognised.
    negated_requirements: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "text": self.text, "task": self.task, "goal": self.goal,
            "genre": self.genre, "concepts": list(self.concepts),
            "skills": list(self.skills),
            "gaps": [g.to_dict() for g in self.gaps],
            "colors": dict(self.colors), "counts": dict(self.counts),
            "preferences": dict(self.preferences),
            "constraints": list(self.constraints),
            "unknown_entities": list(self.unknown_entities),
            "is_modification": self.is_modification,
            "needs_research": self.needs_research,
            "research_reasons": list(self.research_reasons),
            "needs_clarification": self.needs_clarification,
            "clarification": self.clarification,
            "assumptions": list(self.assumptions),
            "villain": self.villain, "hero_kind": self.hero_kind,
            "abilities": dict(self.abilities),
            "villains": list(self.villains),
            "negated_requirements": list(self.negated_requirements),
        }


# ----------------------------------------------------------------- concepts
#: concept -> skill, with the phrasings that identify it.  Ordered roughly by
#: what a request tends to mention first; order only affects the emitted skill
#: order, never whether a concept is detected.
CONCEPTS: Tuple[Concept, ...] = (
    Concept("player", "create_player",
            (r"\bplayer\b", r"\bhero\b", r"\bcharacter\b(?!s?\s+set)",
             r"\bavatar\b", r"\bprotagonist\b", r"\bblue\s+(?:player|box|square)\b"),
            essential=True),
    Concept("movement", "keyboard_controls",
            (r"\b(?:arrow|arrow key|keyboard|wasd|move|moves|moving|controll?able|"
             r"controll?ed|steer|walk|run|runs)\b",),
            essential=True),
    Concept("jump", "gravity_jump",
            (r"\bjump(?:s|ing|ed)?\b", r"\bleap\b", r"\bhop\b", r"\bdouble jump\b",
             r"\bmario\b", r"\bhopper\b"),
            essential=True),
    Concept("gravity", "gravity_jump",
            (r"\bgravity\b", r"\bfalling\b", r"\bfalls\b", r"\bphysics\b",
             r"\bplatformer\b", r"\bplatform game\b")),
    Concept("platforms", "platform_collide",
            (r"\bplatform(?:s)?\b", r"\blevel\b", r"\bground\b", r"\bfloor\b",
             r"\bterrain\b", r"\bblocks?\b", r"\bcollision\b", r"\bland(?:ing|s)?\b"),
            essential=True),
    Concept("enemies", "enemy_patrol",
            (r"\benem(?:y|ies)\b", r"\bfoe(?:s)?\b", r"\bmonsters?\b",
             r"\bopponents?\b", r"\bzombies?\b",
             r"\bred\s+(?:enem|foe|monster)"),
            essential=True),
    Concept("health", "health_system",
            (r"\bhealth\b", r"\bhearts?\b", r"\blives\b", r"\bhits?\b", r"\bdamage\b",
             r"\bhp\b", r"\blose\b")),
    Concept("collectibles", "collectible",
            (r"\bcoins?\b", r"\bcollect(?:ible|able)?s?\b", r"\bgems?\b", r"\bpickups?\b",
             r"\btreasure\b", r"\bscore\b", r"\bpoints?\b", r"\bfruit\b", r"\bdots?\b"),
            essential=False),
    Concept("goal", "win_condition",
            (r"\b(?:win|winning|goal|finish|exit|door|flag|princess|queen|king|"
             r"castle|trophy|prize|objective)\b", r"\breach(?:es|ed|ing)?\b"),
            essential=True),
    Concept("hud", "hud_score",
            (r"\bscore\b", r"\bhud\b", r"\bdisplay\b", r"\bui\b", r"\bcounter\b",
             r"\btimer\b"),
            essential=True),
    Concept("theme", "style_dark_arcade",
            (r"\bstyle\b", r"\btheme\b", r"\blook\b", r"\bpolish(?:ed)?\b",
             r"\bvisuals?\b", r"\bdesign\b", r"\bpretty\b", r"\bbeautiful\b",
             r"\bdark\b", r"\bneon\b", r"\bretro\b", r"\barcade\b",
             r"\bcandy\b", r"\bpastel\b", r"\bkawaii\b", r"\bcute\b")),
    Concept("background", "background_design",
            (r"\bbackground\b", r"\bscenery\b", r"\bsky\b", r"\bstar(?:s|ry)?\b",
             r"\bbackdrop\b")),
    Concept("animation", "animation",
            (r"\banimat(?:e|ed|ion|ions)\b", r"\bjuice\b", r"\bmotion\b",
             r"\bsmooth\b", r"\beffects?\b", r"\bglow(?:ing)?\b", r"\bpulse\b")),
    Concept("quests", "quest",
            (r"\bquests?\b", r"\bobjectives?\b", r"\bmissions?\b",
             r"\btasks?\b", r"\bgoals?\b"),
            essential=True),
    Concept("villain", "villain",
            (r"\bvillains?\b", r"\bbad ?guys?\b", r"\bantagonists?\b",
             r"\bnemesis\b", r"\bfinal boss\b", r"\bboss\b",
             r"\barchvillain\b"),
            essential=True),
    Concept("touch", "touch_controls",
            (r"\btouch\b", r"\bmobile\b", r"\bphone\b", r"\btablet\b", r"\bswipe\b",
             r"\bon-?screen\b", r"\bfinger\b")),
)

#: concept name -> concept, for the requirement path, which needs to ask "does a
#: confirmed concept exist?" without scanning the tuple on every turn.
_CONCEPT_INDEX: Dict[str, Concept] = {c.name: c for c in CONCEPTS}


def skills_for_concepts(concepts: Iterable[str],
                        registry: Any) -> List[str]:
    """The skills that realise ``concepts``, in concept order.

    Exposed because the planner adds concepts after reading the request (from
    the conversation's confirmed requirements) and needs the same mapping the
    reader used.  One implementation, so a concept cannot map to two skills
    depending on which path added it.
    """
    out: List[str] = []
    for name in concepts:
        concept = _CONCEPT_INDEX.get(name)
        if not concept or not concept.skill:
            continue
        if registry is not None and concept.skill not in registry:
            continue
        if concept.skill not in out:
            out.append(concept.skill)
    return out


#: Concepts with no skill behind them *yet*.  Detecting these is the whole
#: point of the gaps list: it is how Boxz says "not yet" without pretending.
KNOWN_GAPS: Tuple[Concept, ...] = (
    Concept("boss", None, (r"\bboss(?:es)?\b", r"\bfinal ?boss\b")),
    Concept("multiplayer", None,
            (r"\bmulti-?player\b", r"\b2 ?players?\b", r"\btwo ?players?\b",
             r"\bco-?op\b", r"\bversus\b", r"\bpvp\b")),
    Concept("3d", None, (r"\b3d\b", r"\bwebgl\b", r"\bthree\.?js\b", r"\bvoxel\b")),
    Concept("sound", None, (r"\bsound\b", r"\bmidi\b", r"\bvoice\b", r"\bmusic\b")),
    Concept("save_system", None, (r"\bsave\s+(?:game|file|state)\b", r"\bpersistent world\b")),
    Concept("level_editor", None, (r"\beditor\b", r"\blevel designer\b", r"\bmap maker\b")),
    Concept("ai_pathfinding", None, (r"\bpathfind(?:ing)?\b", r"\bbfs\b", r"\ba\* ?search\b")),
    Concept("procedural_generation", None,
            (r"\bprocedural(?:ly)?\b", r"\brandom(?:ly)? generated\b", r"\bendless\b")),
    Concept("online_leaderboard", None,
            (r"\bleaderboard\b", r"\bonline\b", r"\bserver\b", r"\bmultiplayer\s+api\b")),
    Concept("npc_dialogue", None, (r"\bdialogue\b", r"\bnpc\b", r"\bconversation tree\b")),
)

#: Genres, and the concepts each one implies even if the user did not say them.
#: "make a platformer" must produce jumping even without the word "jump".
GENRES: Dict[str, Dict[str, object]] = {
    "platformer": {
        "patterns": (r"\bplatformer\b", r"\bplatform game\b", r"\bmario\b",
                     r"\bjump(?:ing)? game\b"),
        "implies": ["player", "movement", "jump", "gravity", "platforms", "goal"],
    },
    "arcade_runner": {
        "patterns": (r"\brunner\b", r"\bendless run\b", r"\bside ?scroll\w*\b"),
        "implies": ["player", "movement", "jump", "gravity", "platforms"],
    },
    "snake": {
        "patterns": (r"\bsnake\b", r"\bworm game\b"),
        "implies": ["player", "movement", "collectibles", "goal"],
    },
    "shooter": {
        "patterns": (r"\bshoot(?:er|ing)\b", r"\bspace invaders\b", r"\bbullets?\b"),
        "implies": ["player", "movement", "enemies", "health", "goal"],
    },
    "collector": {
        "patterns": (r"\bcollect(?:ing)? game\b", r"\bcoin ?collector\b"),
        "implies": ["player", "movement", "collectibles", "goal"],
    },
    "puzzle": {
        "patterns": (r"\bpuzzle\b", r"\bmatch-?3\b", r"\bsokoban\b"),
        "implies": ["player", "movement", "goal"],
    },
    "animation": {
        "patterns": (r"\banimation\b", r"\bparticles?\b", r"\bvisuali[sz]er\b"),
        "implies": ["theme", "animation"],
    },
    "adventure": {
        # "quest" alone is not enough: "Blorp Quest" is a title, and matching it
        # made every game with the word in its name an adventure.  The genre is
        # named by the words below, or by a request that asks for quests.
        "patterns": (r"\badventure\b", r"\brpg\b", r"\bdungeon\b",
                     r"\bquest\s*(?:-| )?(?:based|driven|game|mode)\b"),
        "implies": ["player", "movement", "quests", "enemies", "goal", "hud"],
    },
    "ui_demo": {
        "patterns": (r"\bclick(?:er)?\b", r"\bcounter\b", r"\bbutton\b", r"\btimer\b",
                     r"\bform\b", r"\bpage\b"),
        "implies": ["hud"],
    },
}

#: Words that make a request a modification of something that already exists.
_MODIFY = re.compile(
    r"^\s*(?:add|change|make it|set|remove|delete|rename|move|increase|decrease|"
    r"reduce|speed|slow|turn|switch|use|put|give|update|fix|improve|polish|"
    r"restyle|make the|make my)\b", re.I)

_BUILD = re.compile(
    r"\b(make|create|build|write|generate|code|develop|design|implement|"
    r"program|i want|i need|i'd like|i would like|give me|can you "
    r"(?:make|build|create)|please (?:make|build|create)|"
    # A request is a build when it names a game and something to do in it,
    # whatever verb introduces it: "a game where you avoid red things and grab
    # blue things" is as much a build request as "make a game ...".  Without
    # this, five held-out build requests were classified as chat.
    r"(?:a|an|some|another|my kid wants a|my son wants a|my daughter wants a)"
    r"\s+\w+\s+game)\b"
    # ...or when it asks for a game at all.
    r"|\bgame\b(?=.*\b(?:where|with|about|that|which)\b)", re.I)

_EXPLAIN = re.compile(r"^\s*(?:what|why|how does|how do|explain|describe|tell me|"
                      r"who|when|which|is it|are there|difference)\b", re.I)

_MATH = re.compile(r"(?:\b(?:calculate|compute|how much is|solve)\b"
                   r"|\bwhat\s+is\s+[-+\d(]"
                   r"|\d+\s*[+\-*/^%]\s*\d+"
                   r"|\b\d+\s*(?:%|percent)\s+of\b)", re.I)

_RESEARCH_REQUEST = re.compile(
    r"\b(?:search|look up|google|research|find out|latest|newest|recent|"
    r"as of \d{4}|current(?:ly)?|up[- ]to[- ]date|docs?|documentation)\b", re.I)

_COLORS = {
    "red": "#e05252", "blue": "#4da3ff", "green": "#3ddc97", "yellow": "#ffd166",
    "orange": "#ff9f43", "purple": "#a06cd5", "pink": "#ff6b9d",
    "white": "#f5f7fa", "black": "#111111", "cyan": "#38d9d9", "gold": "#ffcf5c",
}

_NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
                 "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}

#: Capitalised words that are ordinary English / product names, not the name of
#: a game the user has in mind.
_NOT_ENTITIES = {
    "i", "my", "a", "an", "the", "make", "build", "create", "please", "can",
    "boxz", "html", "css", "javascript", "js", "canvas", "wasd", "ai", "npc",
    "hud", "ui", "dom", "json", "api", "mario",  # mario is handled as a genre
}


# -------------------------------------------------------------------- engine
#: theme names the user might say, mapped to the palette we know how to build.
_NAMED_STYLES = (
    ("dark_arcade", r"\bdark\b|\bneon\b|\bretro\b|\barcade\b|\bcyberpunk\b"),
    ("candy", r"\bcandy\b|\bpastel\b|\bkawaii\b|\bcute\b|\bbright\b"),
    ("nature", r"\bnature\b|\bforest\b|\bgrass\b|\boutdoor\b|\bwoodland\b"),
)


def _named_style(raw: str) -> str:
    low = raw.lower()
    for name, pattern in _NAMED_STYLES:
        if re.search(pattern, low):
            return name
    return ""


def _first_match(patterns: Sequence[str], text: str) -> Optional[str]:
    for pat in patterns:
        m = re.search(pat, text, re.I)
        if m:
            return m.group(0).strip()
    return None


_PLAYER_NOUNS = ("player", "hero", "character", "avatar", "box", "square", "figure")
_ENEMY_NOUNS = ("enemy", "enemies", "foe", "foes", "monster", "monsters", "zombie")


def _extract_colors(text: str) -> Dict[str, str]:
    """Attribute a colour to the noun it modifies.

    "a blue player escapes red enemies" must give player=blue and enemy=red.
    The bare-colour fallback runs *after* the loop, so a colour that was already
    attached to a noun can never be stolen for the player slot.
    """
    out: Dict[str, str] = {}
    bare: List[str] = []
    for word, hexcode in _COLORS.items():
        hit = False
        for m in re.finditer(r"\b" + word + r"\b\s+(?:colou?red\s+)?([a-z]{3,20})",
                             text, re.I):
            hit = True
            noun = m.group(1).lower()
            if noun in _PLAYER_NOUNS:
                out.setdefault("player", hexcode)
            elif noun in _ENEMY_NOUNS:
                out.setdefault("enemy", hexcode)
            elif noun in ("background", "sky", "backdrop", "screen"):
                out.setdefault("background", hexcode)
        if not hit and re.search(r"\b" + word + r"\b", text, re.I):
            bare.append(hexcode)
    if "player" not in out and bare:
        out["player"] = bare[0]
    return out


def _extract_counts(text: str) -> Dict[str, int]:
    """How many of a thing the user asked for.

    One table for both orders, because English puts the quantity either side of
    the noun: "three hearts" and "with 100 health" are the same request.  The
    earlier version read only the number-first order and matched only
    "health"/"lives", so every "starts with N health", every "N hp" and every
    "N players" was silently dropped -- visible in the held-out audit as
    counts 0/12.
    """
    out: Dict[str, int] = {}
    words = "|".join(_NUMBER_WORDS)
    for concept, nouns, after_nouns in _COUNTED_NOUNS:
        # number before the noun: "ten coins", "5 hearts", "100 health"
        m = re.search(r"\b(\d+|" + words + r")\s+(?:\w+\s+)?(?:" + nouns
                      + r")\b", text, re.I)
        if not m:
            # noun before the number: "with 100 health" is the number-first
            # order with a gap, so allow a short gap *before* this pattern
            # instead ("starts with 100 health") -- and require the number to
            # follow the noun directly, or after only "is/are/:/=" so an
            # unrelated later number is never picked up.
            # Only nouns that a quantity can *follow*.  "give the player three
            # hearts" is not "player: 3" -- the number belongs to the hearts.
            m = re.search(r"\b(?:" + after_nouns + r")(?:\s+(?:is|are|of|=|:))?\s*"
                          r"(\d+|" + words + r")\b", text, re.I)
        if m:
            raw = m.group(1).lower()
            out[concept] = int(raw) if raw.isdigit() else _NUMBER_WORDS[raw]
    return out


#: The things a request can count, and the words that name each of them.
#: Ordered: the first match for a concept wins.
_COUNTED_NOUNS: List[Tuple[str, str, str]] = [
    ("health", r"hearts?|lives?|life|health|hp|hitpoints?",
     r"health|hp|hitpoints?"),
    ("enemies", r"enem(?:y|ies)|foes?|monsters?|bosses?|waves?|players?",
     r"enem(?:y|ies)|foes?|monsters?|bosses?|waves?"),
    ("collectibles", r"coins?|gems?|collectibles?|pickups?|stars?|rings?",
     r"coins?|gems?|collectibles?|pickups?|stars?|rings?"),
]


#: Sentence-initial imperatives and question words are capitalised by grammar,
#: not because they name something.  "Add gravity" must not look like a proper
#: noun the way "Celeste" does.
_LEADING_WORDS = {
    "add", "make", "build", "create", "change", "set", "remove", "please",
    "what", "why", "how", "when", "where", "who", "which", "is", "are", "can",
    "could", "would", "should", "give", "turn", "use", "put", "let", "i",
    "we", "my", "the", "a", "an", "and", "but", "also", "now", "then", "it",
    "this", "that", "these", "those", "there", "here", "after", "before",
}


def _extract_entities(text: str) -> List[str]:
    """Proper nouns that might name a game the user wants to imitate."""
    out: List[str] = []
    for m in re.finditer(r"\b([A-Z][a-z]{2,})\b", text):
        word = m.group(1)
        low = word.lower()
        if low in _NOT_ENTITIES or low in _COLORS or low in _LEADING_WORDS:
            continue
        # a capitalised word at the very start of the sentence is grammar
        if m.start() == 0:
            continue
        out.append(word)
    # dedupe, keep order
    seen: Set[str] = set()
    uniq = []
    for w in out:
        if w not in seen:
            seen.add(w)
            uniq.append(w)
    return uniq


def understand(text: str, registry: Optional[SkillRegistry] = None) -> Understood:
    """Read one request.  Pure function: same text, same result."""
    raw = (text or "").strip()
    u = Understood(text=raw)

    if not raw:
        u.needs_clarification = True
        u.clarification = "What would you like me to build?"
        return u

    low = raw.lower()

    # ---- task type ---------------------------------------------------
    if _MATH.search(raw) and not _BUILD.search(raw):
        u.task = "math"
    elif _MODIFY.match(raw):
        u.task = "modify_project"
        u.is_modification = True
    elif _BUILD.search(raw):
        u.task = "build_game"      # refined to build_ui below if no game genre
    elif _EXPLAIN.match(raw):
        u.task = "explain"
    else:
        u.task = "chat"

    # ---- genre -------------------------------------------------------
    for name, spec in GENRES.items():
        if _first_match(spec["patterns"], raw):     # type: ignore[arg-type]
            u.genre = name
            break
    if u.task in ("build_game", "modify_project") and u.genre in (
            "ui_demo", "animation"):
        u.task = "build_ui"

    # ---- concepts ----------------------------------------------------
    found: List[str] = []
    if u.genre and u.genre in GENRES:
        found.extend(GENRES[u.genre]["implies"])     # type: ignore[arg-type]

    for concept in CONCEPTS:
        phrase = _first_match(concept.patterns, raw)
        if phrase:
            if concept.name not in found:
                found.append(concept.name)
            if concept.name == "touch" and "touch_controls" not in u.skills:
                u.preferences["input"] = "touch"
    u.concepts = [c for c in found if any(x.name == c for x in CONCEPTS)]

    # ---- gaps --------------------------------------------------------
    for gap in KNOWN_GAPS:
        phrase = _first_match(gap.patterns, raw)
        if phrase:
            u.gaps.append(CapabilityGap(concept=gap.name, phrase=phrase))

    # ---- map concepts to skills, in concept order --------------------
    if registry is not None:
        for name in u.concepts:
            concept = next((c for c in CONCEPTS if c.name == name), None)
            if not concept or not concept.skill:
                continue
            if concept.skill in registry and concept.skill not in u.skills:
                u.skills.append(concept.skill)

        # a buildable project always needs the shell and the HUD
        if u.task in ("build_game", "build_ui"):
            for required in ("ui_overlay", "hud_score"):
                if required in registry and required not in u.skills:
                    u.skills.append(required)

        # physics only makes sense with a player
        if "gravity_jump" in u.skills and "platform_collide" in u.skills:
            if "create_player" not in u.skills:
                u.skills.insert(0, "create_player")

        # style: pick a theme when none was named, and honour a named palette
        named_style = _named_style(raw)
        if named_style:
            u.preferences["style"] = named_style
        if "style_dark_arcade" in u.skills:
            if named_style and named_style != "dark_arcade":
                u.assumptions.append(f"{named_style} palette, chosen by name")
            else:
                u.assumptions.append("dark arcade theme (no other theme named)")
        elif u.task in ("build_game", "build_ui") and "style_dark_arcade" in registry:
            u.skills.append("style_dark_arcade")
            u.assumptions.append("dark arcade theme, since no visual style was described")

    # ---- preferences from text --------------------------------------
    u.colors = _extract_colors(raw)
    u.counts = _extract_counts(raw)
    # A change request that mentions both WASD and arrows means "arrows only",
    # which is the default anyway -- so it is not a WASD preference.
    if re.search(r"\bfrom\s+wasd\s+to\s+arrow", low):
        u.preferences["input"] = "arrows"
        u.constraints.append("arrows only, not wasd")
    elif re.search(r"\btouch|mobile|phone|tablet|swipe\b", low):
        u.preferences["input"] = "touch"
    elif re.search(r"\bwasd\b", low):
        u.preferences["input"] = "wasd"
    elif re.search(r"\barrow", low):
        u.preferences["input"] = "arrows"

    # ---- constraints ------------------------------------------------
    if re.search(r"\bno (?:sound|audio|music)\b", low):
        u.constraints.append("no audio")
    if re.search(r"\bsingle file\b|\bone file\b", low):
        u.constraints.append("single file")
    if re.search(r"\bwraps? around\b|\bwrap-?around\b", low):
        u.constraints.append("wrap around edges")
        if registry is not None and "wrap_around" in registry \
                and "wrap_around" not in u.skills:
            u.skills.append("wrap_around")

    # ---- unknowns and research --------------------------------------
    u.unknown_entities = [e for e in _extract_entities(raw)
                          if e.lower() not in GENRES]
    if u.unknown_entities:
        u.needs_research = True
        u.research_reasons.append(
            "request names something I do not know: "
            + ", ".join(u.unknown_entities))
    if _RESEARCH_REQUEST.search(raw):
        u.needs_research = True
        u.research_reasons.append("the request asks for current information")
    if u.gaps:
        u.research_reasons.append(
            "missing capabilities: " + ", ".join(g.concept for g in u.gaps))

    # ---- clarification ----------------------------------------------
    if u.gaps and not u.skills:
        u.needs_clarification = True
        u.clarification = (
            "I do not have the capability that request needs yet: "
            + ", ".join(g.concept for g in u.gaps)
            + ". I will not pretend to build it. I can do platformers, snake, "
              "collect-em-ups and simple interactive pages.")
    elif u.task in ("build_game", "build_ui") and not u.skills:
        u.needs_clarification = True
        u.clarification = (
            "I can build this, but I do not have a skill for the kind of thing "
            "you described yet. I can do platformers, snake, collect-em-ups and "
            "simple interactive pages. Which is closest?")
    elif u.task == "modify_project" and not re.search(
            r"\b(it|my|the|this|that|existing|current|project|game)\b", low):
        u.needs_clarification = True
        u.clarification = (
            "Which project should I change? I do not have one open in this "
            "conversation yet.")

    # ---- goal -------------------------------------------------------
    u.goal = raw if len(raw) < 200 else raw[:197] + "..."
    return u
