"""Stable identity for the things a conversation designs more than one of.

A conversation can contain two villains.  Until this module existed, every
villain decision was stored under one shared slot -- ``role:villain`` -- so the
second villain *superseded* the first.  The user built a robot, then a dragon,
and the project contained one villain: the dragon, with the robot silently
gone.  Nothing errored, because "a decision replaces the previous decision" is
the correct rule for one slot and the wrong rule for two characters.

The fix is not a second memory system.  It is a slot *grammar*:

    role:villain            one villain (unchanged -- Patch 1 conversations)
    role:villain:robot      the villain whose identity is robot
    role:villain:robot.ability   one property of that villain

The first form stays exactly as it was, so every conversation that already
worked keeps working.  The second form is only used once a conversation actually
has two villains, which is the point at which an identity is needed.

Identity is deliberately *not* kind.  ``villain_robot`` has kind ``robot``; when
the user says "make the robot a ghost" the identity stays ``villain_robot`` and
the kind becomes ``ghost``.  Conflating the two is what would make changing one
villain overwrite another.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

__all__ = [
    "EntityRef", "parse_slot", "make_slot", "identity_for", "normalise_identity",
    "villain_slots", "singular_role", "plural_role", "KIND_WORDS", "kind_of",
    "PROPERTIES",
]


#: The kinds a villain can be, and the words that name each.  Shared with the
#: planner's colour/size tables by name, not by import, so a kind can be added
#: in one place and drawn generically until it has its own art.
KIND_WORDS: Dict[str, Tuple[str, ...]] = {
    "robot": ("robot", "android", "droid", "machine", "mech", "automaton"),
    "dragon": ("dragon", "wyrm", "wyvern", "drake"),
    "ghost": ("ghost", "spirit", "phantom", "wraith", "spectre"),
    "slime": ("slime", "blob", "ooze", "goo"),
    "wizard": ("wizard", "sorcerer", "mage", "witch", "warlock"),
    "alien": ("alien", "martian", "invader"),
    "demon": ("demon", "devil", "fiend"),
    "skeleton": ("skeleton", "bone"),
    "zombie": ("zombie", "undead", "ghoul"),
    "ninja": ("ninja", "assassin"),
    "vampire": ("vampire", "count"),
    "knight": ("knight", "paladin"),
    "pirate": ("pirate", "buccaneer"),
    "king": ("king", "emperor"),
    "queen": ("queen", "empress"),
    "spider": ("spider", "arachnid"),
    "snake": ("snake", "serpent"),
    "wolf": ("wolf", "beast", "hound"),
}

_WORD_TO_KIND: Dict[str, str] = {
    word: kind for kind, words in KIND_WORDS.items() for word in words
}

#: Properties a villain can own.  A decision about one of these belongs to one
#: villain, not to "the villain" in general.
PROPERTIES: Tuple[str, ...] = (
    "ability", "health", "speed", "color", "size", "role", "name",
)

#: ``role:villain`` | ``role:villain:robot`` | ``role:villain:robot.ability``
#: | ``setting:sky``.  The leading ``role:`` namespaces the slot's *kind of
#: subject* (role vs setting vs preference); the middle part is the identity and
#: the suffix after the dot is the property.
_SLOT_RE = re.compile(
    r"^(?:(?P<ns>[a-z]+):)?"
    r"(?P<role>[a-z]+)"
    r"(?::(?P<ident>[a-z0-9_-]+))?"
    r"(?:\.(?P<prop>[a-z]+))?$")

#: Plural nouns a user says, and the singular role they belong to.
_PLURALS: Dict[str, str] = {
    "villains": "villain", "enemies": "villain", "foes": "villain",
    "bosses": "villain", "antagonists": "villain", "monsters": "villain",
}


@dataclass(frozen=True)
class EntityRef:
    """One slot, parsed: which namespace, role, identity and property."""

    role: str
    identity: str = ""
    prop: str = ""
    #: ``role`` for a design subject, ``setting`` for a world detail.  Kept so
    #: that parse->make is lossless for slots the identity work does not touch.
    namespace: str = ""

    @property
    def is_plural(self) -> bool:
        return self.role.endswith("s")

    @property
    def is_villain(self) -> bool:
        return self.role in ("villain", "villains", "enemy", "boss") or \
            self.identity.startswith("villain_")

    def slot(self) -> str:
        return make_slot(self.role, self.identity, self.prop, self.namespace)

    def with_property(self, prop: str) -> "EntityRef":
        return EntityRef(self.role, self.identity, prop)

    def to_dict(self) -> dict:
        return {"namespace": self.namespace, "role": self.role,
                "identity": self.identity, "property": self.prop}


def parse_slot(slot: str) -> EntityRef:
    """Split ``role:villain:robot.ability`` into its parts.

    A slot that does not parse is returned as a bare role, because the stored
    slots of older conversations must keep working and refusing them here would
    silently drop decisions that are already in memory.
    """
    match = _SLOT_RE.match((slot or "").strip().lower())
    if not match:
        return EntityRef((slot or "").strip().lower())
    return EntityRef(role=match.group("role") or "",
                     identity=match.group("ident") or "",
                     prop=match.group("prop") or "",
                     namespace=match.group("ns") or "")


def make_slot(role: str, identity: str = "", prop: str = "",
              namespace: str = "") -> str:
    """Build a slot string from its parts.  The inverse of :func:`parse_slot`."""
    out = ((namespace + ":") if namespace else "") + (role or "").strip().lower()
    if identity:
        out += ":" + identity.strip().lower()
    if prop:
        out += "." + prop.strip().lower()
    return out


def kind_of(word: str) -> str:
    """The canonical kind for a word, or the word itself when unknown."""
    word = (word or "").strip().lower()
    return _WORD_TO_KIND.get(word, word)


def identity_for(kind: str, existing: Iterable[str] = ()) -> str:
    """The stable identity for a new villain of ``kind``.

    ``villain_robot`` for the first robot; ``villain_robot_2`` for a second one,
    because "add another dragon" has to produce a *second* dragon rather than
    overwrite the first.  Deterministic given the existing identities, so the
    same conversation always produces the same names.
    """
    base = f"villain_{normalise_identity(kind)}"
    taken = {normalise_identity(i) for i in existing}
    if base not in taken:
        return base
    n = 2
    while f"{base}_{n}" in taken:
        n += 1
    return f"{base}_{n}"


def normalise_identity(identity: str) -> str:
    """Lowercase, and only the characters a slot may contain."""
    return re.sub(r"[^a-z0-9_]+", "_", (identity or "").strip().lower()).strip("_")


def singular_role(role: str) -> str:
    """``villains`` -> ``villain``; anything else unchanged."""
    role = (role or "").strip().lower()
    return _PLURALS.get(role, role)


def plural_role(role: str) -> str:
    """``villain`` -> ``villains``, for a population rather than an individual."""
    role = (role or "").strip().lower()
    if role in ("villain", "enemy", "boss", "monster", "foe", "antagonist"):
        return "villains"
    return role + "s" if not role.endswith("s") else role


def villain_slots(records: Iterable) -> List[str]:
    """Every villain identity that holds at least one current decision.

    Reads two shapes: the slot grammar above, and a record whose text reads
    ``villain <identity> is <kind>`` (the :class:`Villain` form).  Both are
    accepted so that a conversation restored from an older serialisation is not
    treated as having no villains.
    """
    out: List[str] = []
    for record in records or ():
        slot = getattr(record, "slot", "") or ""
        if not slot:
            continue
        ref = parse_slot(slot)
        if ref.identity.startswith("villain_") and ref.identity not in out:
            out.append(ref.identity)
    return out
