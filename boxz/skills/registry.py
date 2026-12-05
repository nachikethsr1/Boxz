"""The skill registry: what Boxz can actually do, answerable without guessing.

The registry is the single source of truth the decision engine consults.  If a
capability is not here, Boxz must say so — it may not invent a skill id, and
:func:`boxz.skills.registry.SkillRegistry.get` raising is the mechanism that
enforces that.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

from .schema import Skill, SkillError, load_manifest

__all__ = ["SkillRegistry", "DEFAULT_SKILLS_ROOT"]

DEFAULT_SKILLS_ROOT = Path("data/skills")


class SkillRegistry:
    """An immutable, indexed collection of skills."""

    def __init__(self, skills: Iterable[Skill]) -> None:
        self._skills: Dict[str, Skill] = {}
        for s in skills:
            if s.id in self._skills:
                raise SkillError(f"duplicate skill id {s.id!r}")
            self._skills[s.id] = s
        self._provided: Dict[str, List[str]] = {}
        for s in self._skills.values():
            for slot in s.provides:
                self._provided.setdefault(slot, []).append(s.id)

    # -- construction ----------------------------------------------------
    @classmethod
    def from_directory(cls, root: str | Path = DEFAULT_SKILLS_ROOT) -> "SkillRegistry":
        root = Path(root)
        if not root.is_dir():
            return cls([])
        skills: List[Skill] = []
        for manifest in sorted(root.glob("*/skill.json")):
            skills.append(load_manifest(manifest))
        return cls(skills)

    # -- lookup ----------------------------------------------------------
    def __len__(self) -> int:
        return len(self._skills)

    def __contains__(self, skill_id: object) -> bool:
        return skill_id in self._skills

    def ids(self) -> List[str]:
        return sorted(self._skills)

    def all(self) -> List[Skill]:
        return [self._skills[i] for i in self.ids()]

    def get(self, skill_id: str) -> Skill:
        try:
            return self._skills[skill_id]
        except KeyError:
            raise SkillError(
                f"unknown skill {skill_id!r}; Boxz has these: {self.ids()}") from None

    def by_category(self, category: str) -> List[Skill]:
        return [s for s in self.all() if s.category == category]

    def providers_of(self, slot: str) -> List[str]:
        return sorted(self._provided.get(slot, []))

    def can_satisfy(self, slot: str) -> bool:
        return slot in self._provided

    # -- capability questions the planner asks ---------------------------
    def find_for(self, slots: Sequence[str]) -> List[str]:
        """Skills that provide at least one of ``slots``, best-covered first."""
        want = set(slots)
        scored = []
        for s in self.all():
            hits = len(want & set(s.provides))
            if hits:
                scored.append((hits, s.id))
        scored.sort(key=lambda t: (-t[0], t[1]))
        return [sid for _, sid in scored]

    def missing_slots(self, slots: Sequence[str]) -> List[str]:
        """Which requested slots nothing in the registry can provide."""
        return sorted({s for s in slots if not self.can_satisfy(s)})

    # -- introspection for prompts / docs --------------------------------
    def catalogue(self, max_desc: int = 90) -> str:
        """A compact one-line-per-skill listing, for prompts and docs."""
        lines = []
        for s in self.all():
            desc = " ".join(s.description.split())[:max_desc]
            lines.append(f"{s.id}: {desc}")
        return "\n".join(lines)

    def to_dict(self, include_source: bool = False) -> dict:
        return {"skills": [s.to_dict(include_source=include_source)
                           for s in self.all()]}
