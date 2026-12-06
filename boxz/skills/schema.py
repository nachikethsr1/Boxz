"""The Skill: an independently identifiable, testable capability.

A skill is *not* a snippet of text to be pasted.  It is a contract:

    requires -> [slots]        what it needs to exist in the world
    provides -> [slots]        what it guarantees exists after ``init``
    params   -> [ParamSpec]    everything the planner may configure
    update   -> JS function    what it does each tick
    accept   -> [Assertion]    how anyone can prove it works

The composer refuses a blueprint whose slots cannot all be satisfied, and the
verifier runs the assertions.  Both of those only work because the contract is
declared here rather than inferred from source text.

Skill *source* lives in ``data/skills/<id>/main.js``; this module never reads
it.  That separation is deliberate: the registry must be answerable (what
exists? what does it need?) without evaluating any JavaScript.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

__all__ = [
    "SkillError",
    "ParamSpec",
    "Assertion",
    "Skill",
    "SLOT_KINDS",
    "PARAM_TYPES",
]

#: What a slot refers to.  ``runtime`` is the shared game loop and is provided
#: exactly once by the runtime skill; ``object`` is a live entity in the scene;
#: ``system`` is behaviour that mutates objects; ``ui`` is DOM outside the
#: canvas; ``style`` is CSS.  The distinction is what lets the composer tell
#: "two things both want to own the loop" (an error) from "two things both want
#: to add objects" (fine).
SLOT_KINDS = ("runtime", "object", "system", "ui", "style", "input")

#: ``json`` is a structured value -- a list of records, or a mapping -- for a
#: skill whose configuration is genuinely a *set* of things rather than one
#: scalar.  The villain skill needs it to describe N villains from one skill,
#: because the composer refuses to compose the same skill twice (rule 5,
#: namespacing) and a second skill id would be a second capability rather than
#: a second instance.  It is validated here and emitted as a JS literal.
PARAM_TYPES = ("int", "float", "bool", "string", "color", "enum", "json")


class SkillError(ValueError):
    """A skill manifest is invalid, or a use of it is invalid."""


# ---------------------------------------------------------------- parameters
@dataclass(frozen=True)
class ParamSpec:
    """One configurable knob, with its own validation."""

    name: str
    type: str
    default: Any = None
    minimum: Optional[float] = None
    maximum: Optional[float] = None
    choices: Tuple[str, ...] = ()
    description: str = ""

    def __post_init__(self) -> None:
        if self.type not in PARAM_TYPES:
            raise SkillError(f"param {self.name!r}: unknown type {self.type!r}")
        if self.type == "enum" and not self.choices:
            raise SkillError(f"param {self.name!r}: enum needs choices")

    def _coerce_json(self, value: Any) -> Any:
        """A list or mapping of plain data, with the size a page can carry.

        ``json.dumps`` is the validator: anything that cannot round-trip is not
        configuration, it is a mistake.  The bound exists because this value is
        substituted into the generated script, and an unbounded param is a way
        to make a plan that cannot be composed.
        """
        if not isinstance(value, (list, dict)):
            raise SkillError(
                f"param {self.name!r}: expected a list or mapping, got "
                f"{type(value).__name__}")
        try:
            text = json.dumps(value)
        except (TypeError, ValueError) as exc:
            raise SkillError(
                f"param {self.name!r}: not serialisable ({exc})") from exc
        if len(text) > 4000:
            raise SkillError(
                f"param {self.name!r}: too large ({len(text)} chars, max 4000)")
        return value

    def coerce(self, value: Any) -> Any:
        """Validate and convert one value, or raise :class:`SkillError`.

        Never silently substitutes a default: a plan that asks for an
        impossible value is a plan the planner must be told about.
        """
        if self.type == "int":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise SkillError(f"param {self.name!r}: expected int, got {value!r}")
            out = int(round(value))
        elif self.type == "float":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise SkillError(f"param {self.name!r}: expected float, got {value!r}")
            out = float(value)
        elif self.type == "bool":
            if not isinstance(value, bool):
                raise SkillError(f"param {self.name!r}: expected bool, got {value!r}")
            out = value
        elif self.type == "color":
            if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{3,8}", value):
                raise SkillError(
                    f"param {self.name!r}: expected #rgb or #rrggbb, got {value!r}")
            out = value.lower()
        elif self.type == "json":
            out = self._coerce_json(value)
        elif self.type == "enum":
            if value not in self.choices:
                raise SkillError(
                    f"param {self.name!r}: expected one of {self.choices}, got {value!r}")
            out = value
        else:  # string
            if not isinstance(value, str):
                raise SkillError(f"param {self.name!r}: expected string, got {value!r}")
            if len(value) > 120:
                raise SkillError(f"param {self.name!r}: string too long (max 120)")
            out = value

        if self.minimum is not None and isinstance(out, (int, float)) and out < self.minimum:
            raise SkillError(
                f"param {self.name!r}: {out} is below the minimum {self.minimum}")
        if self.maximum is not None and isinstance(out, (int, float)) and out > self.maximum:
            raise SkillError(
                f"param {self.name!r}: {out} is above the maximum {self.maximum}")
        return out

    def to_dict(self) -> dict:
        return {"name": self.name, "type": self.type, "default": self.default,
                "min": self.minimum, "max": self.maximum,
                "choices": list(self.choices), "description": self.description}


# ---------------------------------------------------------------- assertions
@dataclass(frozen=True)
class Assertion:
    """A behavioural claim that can be *run*.

    ``setup`` runs before ``expr``; both are JavaScript evaluated inside the
    composed page by the jsdom probe.  ``expr`` must evaluate truthy.

    ``tier`` says honestly how strong the evidence is:

    ``headless``  behaviour in jsdom against ``window.BOXZ``: real observation
    ``render``    needs a 2D canvas to read pixels back.  jsdom has none, so this
                  is "unverified" there -- but the probe installs a real canvas
                  backend when it can, and then the result IS an observation.
                  It is still not browser verification: no layout, no paint, no
                  CSS, no real input.
    ``browser``   needs layout/paint/computed styles: always unverified here
    ``human``     needs a person

    ``headless``  provable in jsdom today (state, DOM, styles)
    ``browser``   needs canvas/2D or real layout; jsdom cannot confirm it
    ``human``     needs a person to look at it
    """

    id: str
    expr: str
    description: str = ""
    setup: str = ""
    tier: str = "headless"

    def __post_init__(self) -> None:
        if self.tier not in ("headless", "render", "browser", "human"):
            raise SkillError(f"assertion {self.id!r}: bad tier {self.tier!r}")

    def to_dict(self) -> dict:
        return {"id": self.id, "expr": self.expr, "setup": self.setup,
                "description": self.description, "tier": self.tier}


# --------------------------------------------------------------------- skill
@dataclass
class Skill:
    """One reusable capability, as declared by ``data/skills/<id>/skill.json``."""

    id: str
    name: str
    category: str
    version: str = "1.0.0"
    description: str = ""
    params: List[ParamSpec] = field(default_factory=list)
    requires: List[str] = field(default_factory=list)
    provides: List[str] = field(default_factory=list)
    #: Skills that must be *registered* before this one.  Deliberately separate
    #: from ``requires``: requiring a slot means "this capability must exist
    #: somewhere in the project", which says nothing about execution order.
    #: Conflating the two made gravity (which needs a mover to exist) sort
    #: after the mover that consumes its velocity.
    after: List[str] = field(default_factory=list)
    conflicts: List[str] = field(default_factory=list)
    assertions: List[Assertion] = field(default_factory=list)
    docs: str = ""
    #: ``(path, language, text)`` from the manifest; the source itself is read
    #: lazily so the registry stays cheap to build.
    files: List[Tuple[str, str, str]] = field(default_factory=list)
    #: Filled by the registry: absolute directory holding the sources.
    root: Optional[Path] = None

    def __post_init__(self) -> None:
        # Skill ids are lowercase snake_case.  A leading underscore is reserved
        # for engine-internal skills (the runtime) that the planner may never
        # select, so they are loadable but not plannable.
        if not re.fullmatch(r"_?[a-z][a-z0-9_]{1,40}", self.id or ""):
            raise SkillError(
                f"bad skill id {self.id!r} (lowercase snake_case, optional "
                f"single leading underscore)")
        if not self.provides:
            raise SkillError(f"skill {self.id!r} provides nothing; it cannot be used")
        for slot in self.requires + self.provides:
            if not re.fullmatch(r"[a-z][a-z0-9_]*:[a-z][a-z0-9_]*", slot):
                raise SkillError(
                    f"skill {self.id!r}: slot {slot!r} must look like 'kind:name'")
        if self.id in self.conflicts:
            raise SkillError(f"skill {self.id!r} conflicts with itself")
        names = [p.name for p in self.params]
        if len(names) != len(set(names)):
            raise SkillError(f"skill {self.id!r}: duplicate parameter names")

    # -- parameters ------------------------------------------------------
    def param(self, name: str) -> Optional[ParamSpec]:
        for p in self.params:
            if p.name == name:
                return p
        return None

    def param_names(self) -> List[str]:
        return [p.name for p in self.params]

    def defaults(self) -> Dict[str, Any]:
        return {p.name: p.default for p in self.params}

    def resolve_params(self, given: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
        """Merge ``given`` over the defaults, validating every key and value."""
        given = dict(given or {})
        unknown = [k for k in given if self.param(k) is None]
        if unknown:
            raise SkillError(
                f"skill {self.id!r} has no parameter(s) {sorted(unknown)}; "
                f"it accepts {sorted(self.param_names())}")
        out = self.defaults()
        for name, value in given.items():
            out[name] = self.param(name).coerce(value)
        return out

    # -- slots -----------------------------------------------------------
    def required_kinds(self) -> List[str]:
        return sorted({s.split(":", 1)[0] for s in self.requires})

    def source(self) -> List[Tuple[str, str, str]]:
        """Read the declared files, substituting nothing."""
        if self.root is None:
            raise SkillError(f"skill {self.id!r} is not loaded from a directory")
        out: List[Tuple[str, str, str]] = []
        for path, language, _ in self.files:
            full = self.root / path
            if not full.is_file():
                raise SkillError(f"skill {self.id!r}: missing source {path}")
            body = full.read_text(encoding="utf-8")
            # A placeholder inside quotes becomes ""value"": the composer
            # already emits a quoted literal for strings.  Catch it at load
            # time rather than as a JavaScript syntax error after composing.
            if language == "javascript":
                quoted = re.search(r'"(__[a-z][a-z0-9_]*__)"', body)
                if quoted:
                    raise SkillError(
                        f"skill {self.id!r} ({path}): {quoted.group(0)} is "
                        f"quoted; write {quoted.group(1)} without quotes -- the "
                        f"composer adds them for string parameters")
            out.append((path, language, body))
        return out

    def to_dict(self, include_source: bool = False) -> dict:
        d = {
            "id": self.id, "name": self.name, "category": self.category,
            "version": self.version, "description": self.description,
            "params": [p.to_dict() for p in self.params],
            "requires": list(self.requires), "provides": list(self.provides),
            "after": list(self.after),
            "conflicts": list(self.conflicts),
            "assertions": [a.to_dict() for a in self.assertions],
            "docs": self.docs,
        }
        if include_source:
            d["files"] = [p for p, _, _ in self.files]
        return d


# ------------------------------------------------------------------ manifest
def load_manifest(path: Path) -> Skill:
    """Parse one ``skill.json`` into a :class:`Skill`."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise SkillError(f"{path}: manifest must be an object")

    # Accept either a bare list of param names (defaults only) or full objects.
    params: List[ParamSpec] = []
    for item in raw.get("params", []):
        if isinstance(item, str):
            params.append(ParamSpec(name=item, type="string"))
            continue
        params.append(ParamSpec(
            name=item["name"], type=item.get("type", "string"),
            default=item.get("default"),
            minimum=item.get("min"), maximum=item.get("max"),
            choices=tuple(item.get("choices", ())),
            description=item.get("description", "")))

    assertions = [Assertion(id=a["id"], expr=a["expr"],
                            description=a.get("description", ""),
                            setup=a.get("setup", ""),
                            tier=a.get("tier", "headless"))
                  for a in raw.get("assertions", [])]

    files = [(f["path"], f.get("language", "javascript"), f.get("role", ""))
             for f in raw.get("files", [])]

    skill = Skill(
        id=raw["id"], name=raw.get("name", raw["id"]),
        category=raw.get("category", "uncategorised"),
        version=raw.get("version", "1.0.0"),
        description=raw.get("description", ""),
        params=params,
        requires=list(raw.get("requires", [])),
        provides=list(raw.get("provides", [])),
        after=list(raw.get("after", [])),
        conflicts=list(raw.get("conflicts", [])),
        assertions=assertions,
        docs=raw.get("docs", ""),
        files=files,
        root=Path(path).parent,
    )
    return skill
