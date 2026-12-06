"""What a conversation confirmed, expressed so the planner can *use* it.

The conversation layer knows things the planner used to be told in prose:
"villain is robot", "an adventure game", "the user prefers a dark look".  Those
phrases were passed along as a list of strings and appended to the request
sentence, which meant the planner's own reader had to re-derive them from
English -- and "villain is robot" reads as chat to anything that is looking for
a build request.

This module is the narrow translation layer.  It turns the conversation's
confirmed decisions into two things the plan can act on:

* a **genre**, when the confirmed project names one the planner knows;
* a set of **facts**, each attached to exactly one part of the design
  (the villain, the hero, the goal, a preference), which the planner then
  realises as a skill and parameters.

The rule it enforces is the same one the conversation layer already follows: a
requirement is carried because it was *confirmed*, not because it was mentioned,
and a change of project discards what belonged to the old project.

Nothing here chooses skills.  That stays in the planner, where the capability
gaps live -- this module's only job is to stop information being lost at the
boundary.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

__all__ = [
    "Requirement", "RequirementSet", "parse_requirements", "CAPABILITY_GAPS",
    "VillainSpec", "cast_from_context",
    "GENRE_ALIASES", "ROLE_SLOTS", "DEFAULT_ROBOT_ABILITY",
]


#: Confirmed requirements that Boxz has no way to realise in a browser canvas
#: project.  A capability here is *reported*, never quietly dropped -- the user
#: decided it, so the answer is "I cannot" rather than a surprise.
CAPABILITY_GAPS: Dict[str, str] = {
    "3d": "3d", "three.js": "3d", "threejs": "3d", "webgl": "3d",
    "voxel": "3d", "multiplayer": "multiplayer", "multi-player": "multiplayer",
    "co-op": "multiplayer", "coop": "multiplayer", "pvp": "multiplayer",
    "sound": "sound", "music": "sound", "audio": "sound",
    "pathfinding": "ai_pathfinding", "procedural": "procedural_generation",
    "procedurally": "procedural_generation", "leaderboard": "online_leaderboard",
    "online": "online_leaderboard", "level editor": "level_editor",
    "dialogue": "npc_dialogue", "npc": "npc_dialogue",
}

@dataclass(frozen=True)
class VillainSpec:
    """One antagonist, as the conversation designed it.

    ``identity`` is the stable name (``villain_robot``); ``kind`` is what it
    looks like now.  They are separate fields because changing the kind must not
    change the identity -- that is what stops "make the dragon a ghost" from
    overwriting an unrelated villain.
    """

    identity: str
    kind: str = ""
    ability: str = ""
    health: int = 0
    speed: float = 0.0
    color: str = ""
    final_boss: bool = False

    def to_dict(self) -> dict:
        out = {"identity": self.identity, "kind": self.kind}
        if self.ability:
            out["ability"] = self.ability
        if self.health:
            out["health"] = self.health
        if self.speed:
            out["speed"] = self.speed
        if self.color:
            out["color"] = self.color
        if self.final_boss:
            out["final_boss"] = True
        return out


#: Slot prefixes the conversation uses for "one part of the design".
#: ``role:villain`` is the villain; ``role:hero`` is the player character.
ROLE_SLOTS = ("villain", "hero")

#: A project named "adventure"/"rpg" is not a genre the skill table knows, but
#: it does say something the planner can honour: quests, an enemy, a goal.  The
#: alias table maps the conversation's vocabulary onto the planner's, so a
#: request for an adventure game stops falling through to the generic default.
GENRE_ALIASES: Dict[str, Tuple[str, ...]] = {
    "adventure": ("quests", "enemies", "goal", "story"),
    "rpg": ("quests", "enemies", "health", "goal"),
    "dungeon": ("quests", "enemies", "health", "goal"),
    "maze": ("player", "movement", "goal"),
    "space": ("player", "movement", "enemies", "collectibles"),
    "horror": ("player", "movement", "enemies", "goal"),
    "racing": ("player", "movement", "goal"),
    "quiz": ("goal", "hud"),
    "tower defence": ("enemies", "goal", "health"),
    "battle": ("enemies", "health", "goal"),
}

#: The user's word for a part -> the planner's concept name.  Both vocabularies
#: exist for good reasons (memory quotes the user, concepts map to skills), so
#: this is the one place they meet.
_FEATURE_CONCEPTS: Dict[str, str] = {
    "jumping": "jump", "jump": "jump", "quest": "quests", "quests": "quests",
    "enemy": "enemies", "enemies": "enemies", "coin": "collectibles",
    "coins": "collectibles", "collectibles": "collectibles",
    "platform": "platforms", "platforms": "platforms",
    "platforming": "platforms", "health": "health", "story": "goal",
    "a boss": "boss", "boss": "boss",
}

#: The ability a robot villain gets when the user asks "what should its special
#: ability be?" and then builds without answering.  It is a *stated assumption*
#: in the plan, not a silent one -- see ``RequirementSet.assumptions``.
DEFAULT_ROBOT_ABILITY = "laser"

#: Wording a robot's ability tends to arrive in.  Used only to pick the
#: parameter; a phrase outside this set falls back to the default and the
#: assumption is recorded.
_ABILITY_WORDS: Dict[str, Tuple[str, ...]] = {
    "laser": ("laser", "beam", "ray", "zap", "shoot"),
    "shockwave": ("shockwave", "slam", "stomp", "quake"),
    "magnet": ("magnet", "pull", "gravity"),
    "charge": ("charge", "dash", "rush", "ram"),
    "spikes": ("spike", "drill", "saw"),
}

#: "villain", "the bad guy", "nemesis" ...  What the user calls the antagonist.
_VILLAIN_WORDS = (r"villain|bad ?guy|antagonist|nemesis|enemy|foe|boss|monster")
#: The cast of villains that are also a *kind* of thing the skills can draw.
_VILLAIN_KINDS: Tuple[str, ...] = (
    "robot", "android", "dragon", "slime", "ghost", "wizard", "alien", "ninja",
    "skeleton", "zombie", "demon", "bat", "spider", "snake", "pirate", "knight",
    "king", "queen", "witch", "blob", "goblin", "troll", "orc", "vampire",
    "shark", "crab", "eagle", "wolf", "bear", "clown", "mummy", "yeti",
)

_COPULA = re.compile(
    r"\b(?:the\s+)?(?P<slot>" + _VILLAIN_WORDS + r"|hero|player)\b"
    r"\s*(?:should\s+be|is|will\s+be|becomes?|has\s+to\s+be)\s+"
    r"(?:an?\s+|the\s+)?(?P<value>[a-z][a-z0-9 _-]{0,30})", re.I)

_MAKE = re.compile(
    r"\bmake\s+(?:the\s+)?(?P<slot>" + _VILLAIN_WORDS + r"|hero|player)\b"
    r"\s+(?:in)?to\s+(?:an?\s+|the\s+)?(?P<value>[a-z][a-z0-9 _-]{0,30})", re.I)

_ABILITY = re.compile(
    r"\b(?:ability|power|weapon|attack|special)\b[^.]{0,40}?"
    r"\b(?:should\s+be|is|be)\s+(?:an?\s+|the\s+)?(?P<value>[a-z][a-z0-9 _-]{0,24})",
    re.I)

#: A requirement that names a capability ("no 3d", "with multiplayer", "add sound")
#: rather than a part of the design.  These cannot be realised by a parameter,
#: so the only honest thing to do is carry them and let the planner refuse.
_CAPABILITY = re.compile(
    r"\b(?P<value>3d|three\.?js|webgl|voxel|multi-?player|co-?op|pvp|"
    r"sound|music|audio|save\s+(?:game|file|state)|level\s+editor|"
    r"pathfind(?:ing)?|procedural(?:ly)?|leaderboard|online|"
    r"dialogue|npc|boss\s+fight)\b", re.I)

#: "the platformer has jumping" -- the form the conversation records a project's
#: parts in.  Without this the parts survive the conversation and are still lost
#: at the boundary, which is the exact bug this module exists to close.
_HAS = re.compile(
    r"\b(?:the\s+)?[a-z]+\s+(?:has|have|includes?|contains?)\s+"
    r"(?:an?\s+|the\s+)?(?P<value>[a-z][a-z0-9 _-]{0,30})", re.I)

_PREFERENCE = re.compile(
    r"\b(?:keep|make)\s+(?:it|things|the game)\s+(?P<value>[a-z][a-z0-9 _-]{0,24})",
    re.I)

#: Words that end a captured value because they start the next clause.
_STOP = re.compile(
    r"\b(?:instead|now|please|and|but|with|that|which|who|so|then|also)\b", re.I)


@dataclass(frozen=True)
class Requirement:
    """One confirmed thing, and the part of the design it belongs to."""

    #: ``genre`` | ``role`` | ``ability`` | ``preference``
    kind: str
    #: For ``role``: ``villain`` or ``hero``.  Empty for the other kinds.
    slot: str
    value: str
    #: The user's own words, kept so a caveat can quote them.
    source: str = ""
    #: True when this came from a decision rather than from the project name.
    confirmed: bool = True

    def to_dict(self) -> dict:
        return {"kind": self.kind, "slot": self.slot, "value": self.value,
                "source": self.source, "confirmed": self.confirmed}

    @property
    def is_villain(self) -> bool:
        return self.kind == "role" and self.slot == "villain"


def _clean(value: str) -> str:
    """Trim a captured value back to the noun the user meant."""
    value = (value or "").strip().strip(".,;:")
    cut = _STOP.search(value)
    if cut:
        value = value[:cut.start()].strip()
    # "a robot that shoots" -> "robot"
    value = re.split(r"\s+", value)[0] if re.fullmatch(r"[a-z]+ .*", value) else value
    return value.lower().strip()


def _slot_of(word: str) -> str:
    word = word.lower()
    if word in ("hero", "player"):
        return "hero"
    return "villain"


def parse_requirements(items: Iterable[Any]) -> "RequirementSet":
    """Turn the conversation's confirmed phrases into planner-facing facts.

    ``items`` is what ``ConversationEngine._confirmed_requirements()`` returns:
    plain ``str`` phrases.  Anything already a :class:`Requirement` or a
    mapping is accepted too, so callers are not forced to serialise.
    """
    out = RequirementSet()
    for item in items or ():
        if isinstance(item, Mapping) and item.get("identity"):
            out.villains.append(VillainSpec(
                identity=str(item.get("identity") or ""),
                kind=str(item.get("kind") or ""),
                ability=str(item.get("ability") or ""),
                health=int(item.get("health") or 0),
                speed=float(item.get("speed") or 0.0),
                color=str(item.get("color") or ""),
                final_boss=bool(item.get("final_boss"))))
            continue
        if isinstance(item, Requirement):
            out.add(item)
            continue
        if isinstance(item, Mapping):
            kind = str(item.get("kind") or "")
            if kind in ("genre", "role", "ability", "preference"):
                out.add(Requirement(kind=kind,
                                    slot=str(item.get("slot") or ""),
                                    value=str(item.get("value") or ""),
                                    source=str(item.get("source") or "")))
                continue
            item = str(item.get("text") or item.get("value") or "")
        text = str(item or "").strip()
        if not text:
            continue
        low = text.lower()

        cap = _CAPABILITY.search(text)
        if cap:
            out.add(Requirement("capability", "",
                                cap.group("value").lower().strip(), text))
            continue

        m = _ABILITY.search(text)
        if m:
            raw = _clean(m.group("value"))
            if raw:
                out.add(Requirement("ability", "villain", _ability_of(raw), text))
                continue

        m = _HAS.search(text)
        if m:
            value = _clean(m.group("value"))
            if value:
                out.add(Requirement("feature", "", value, text))
                continue

        for pattern in (_COPULA, _MAKE):
            m = pattern.search(text)
            if m:
                value = _clean(m.group("value"))
                if not value:
                    continue
                out.add(Requirement("role", _slot_of(m.group("slot")),
                                    value, text))
                break
        else:
            m = _PREFERENCE.search(text)
            if m:
                value = _clean(m.group("value"))
                if value:
                    out.add(Requirement("preference", "", value, text))
                    continue
            # A bare project phrase: "an adventure game" / "a platformer game".
            genre = _genre_of(low)
            if genre:
                out.add(Requirement("genre", "", genre, text))
    return out


def _ability_of(raw: str) -> str:
    for name, words in _ABILITY_WORDS.items():
        if any(w in raw for w in words):
            return name
    return DEFAULT_ROBOT_ABILITY


def cast_from_context(context: Mapping[str, Any]) -> "RequirementSet":
    """The requirements for a turn: prose phrases plus, if present, the cast.

    One entry point, so the planner never has to know which shape it was given.
    """
    parsed = parse_requirements((context or {}).get("confirmed_requirements") or ())
    for raw in ((context or {}).get("villains") or ()):
        if isinstance(raw, Mapping) and raw.get("identity"):
            parsed.villains.append(VillainSpec(
                identity=str(raw.get("identity") or ""),
                kind=str(raw.get("kind") or ""),
                ability=str(raw.get("ability") or ""),
                health=int(raw.get("health") or 0),
                speed=float(raw.get("speed") or 0.0),
                color=str(raw.get("color") or ""),
                final_boss=bool(raw.get("final_boss"))))
    return parsed


def _genre_of(low: str) -> str:
    """The project genre a confirmed phrase names, if any."""
    low = re.sub(r"\b(?:a|an|the)\b", " ", low)
    low = low.replace(" game", " ").strip()
    for genre in GENRE_ALIASES:
        if re.search(rf"\b{re.escape(genre)}\b", low):
            return genre
    return ""


@dataclass
class RequirementSet:
    """The confirmed requirements, indexed by the part of the design they own."""

    items: List[Requirement] = field(default_factory=list)
    #: The antagonists, when the conversation supplied them as structure rather
    #: than as prose.  Empty for a Patch 1 conversation, which is why the
    #: single-villain path below is unchanged.
    villains: List[VillainSpec] = field(default_factory=list)
    #: Stated openly in the plan: a decision the build had to invent because the
    #: conversation left it open ("ability not decided -> laser").
    assumptions: List[str] = field(default_factory=list)

    def add(self, req: Requirement) -> None:
        if not req.value:
            return
        for existing in self.items:
            if (existing.kind, existing.slot) == (req.kind, req.slot):
                # A revision replaces.  The conversation layer already decided
                # this; re-appending would let a superseded value win by being
                # second in the list.
                self.items[self.items.index(existing)] = req
                return
        self.items.append(req)

    # -- accessors -------------------------------------------------------
    @property
    def genre(self) -> str:
        for r in self.items:
            if r.kind == "genre":
                return r.value
        return ""

    def role(self, slot: str) -> str:
        for r in self.items:
            if r.kind == "role" and r.slot == slot:
                return r.value
        return ""

    @property
    def villain(self) -> str:
        """The kind of the single villain, or the first one's, for the old path."""
        if len(self.villains) == 1:
            return self.villains[0].kind
        if self.villains:
            return self.villains[0].kind
        return self.role("villain")

    @property
    def has_cast(self) -> bool:
        return bool(self.villains)

    @property
    def ability(self) -> str:
        for r in self.items:
            if r.kind == "ability":
                return r.value
        return ""

    @property
    def feature_concepts(self) -> List[str]:
        """Feature words mapped to the planner's concept names.

        The conversation records parts in the user's words ("jumping"); the
        concept table names them its own way ("jump").  Translating here keeps
        one vocabulary in the planner and one in the memory, instead of forcing
        either to speak the other's language.
        """
        out: List[str] = []
        for value in self.features:
            key = value.lower().strip()
            mapped = _FEATURE_CONCEPTS.get(key, key)
            if mapped not in out:
                out.append(mapped)
        return out

    @property
    def features(self) -> List[str]:
        """Parts of the design the conversation said the project has."""
        return [r.value for r in self.items if r.kind == "feature"]

    @property
    def preferences(self) -> List[str]:
        return [r.value for r in self.items if r.kind == "preference"]

    def implies(self) -> Tuple[str, ...]:
        """Concepts the confirmed genre brings with it."""
        return GENRE_ALIASES.get(self.genre, ())

    def concepts(self) -> Tuple[str, ...]:
        """Concepts the *requirements* ask for, beyond the genre's own list."""
        out: List[str] = []
        if self.villain:
            # A named antagonist is its own concept, realised by the villain
            # skill.  It is deliberately *not* "enemies": an anonymous patrol is
            # a different thing from the character the user described, and using
            # one for the other is how "the villain is a robot" produced a
            # generic game with three red rectangles in it.
            out.append("villain")
        if self.genre == "adventure":
            out.append("goal")
        for feature in self.feature_concepts:
            out.append(feature)
        for r in self.items:
            if r.kind == "capability":
                out.append(r.value)
        return tuple(dict.fromkeys(out))

    @property
    def capabilities(self) -> List[str]:
        """Requirements that name a capability rather than a design part."""
        return [r.value for r in self.items if r.kind == "capability"]

    # -- facts for other layers -----------------------------------------
    def to_facts(self) -> List["Requirement"]:
        """What the build must contain, one requirement per design part.

        A robot villain with an undecided ability gains an ``ability``
        requirement here, and the default is recorded as an assumption.  That is
        the difference between "we implemented the villain" and "we implemented
        a villain and told you what we picked".
        """
        self.assumptions = [a for a in self.assumptions if not a.startswith("ability")]
        out: List[Requirement] = []
        for r in self.items:
            out.append(r)
        if self.villains:
            # A cast states its own abilities; only a *single* robot villain with
            # an undecided ability needs the stated assumption from Patch 1.
            for villain in self.villains:
                if villain.ability:
                    out.append(Requirement(
                        "ability", f"villain:{villain.identity}", villain.ability,
                        f"the {villain.kind} villain's ability"))
            return out
        if self.villain == "robot" and not self.ability:
            self.assumptions.append(
                f"the robot's ability was never decided, so it got "
                f"{DEFAULT_ROBOT_ABILITY} (say which one you want and I will change it)")
            out.append(Requirement("ability", "villain", DEFAULT_ROBOT_ABILITY,
                                   "assumed", confirmed=False))
        return out

    def to_dict(self) -> dict:
        return {"items": [r.to_dict() for r in self.items],
                "villains": [v.to_dict() for v in self.villains],
                "assumptions": list(self.assumptions),
                "genre": self.genre, "villain": self.villain,
                "ability": self.ability}

    def __bool__(self) -> bool:
        return bool(self.items)

    def __len__(self) -> int:
        return len(self.items)

    def summary(self) -> str:
        """One line for a trace or a caveat."""
        bits = []
        if self.genre:
            bits.append(f"genre={self.genre}")
        if self.villain:
            bits.append(f"villain={self.villain}")
        if self.ability:
            bits.append(f"ability={self.ability}")
        for p in self.preferences:
            bits.append(f"prefers {p}")
        return ", ".join(bits) or "none"
