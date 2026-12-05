"""The blueprint: the only thing the neural model is allowed to emit.

A blueprint is a *decision*, not a program.  It names capabilities and their
parameters; the engine owns the implementations.  That is what makes it fit in
a 512-token context (measured: 188 tokens for a complete platformer) and what
makes it checkable — an unknown skill id or an out-of-range number is rejected
before anything is built.

Validation happens in two passes, and they are different questions:

``structural``  is this the right shape?  (schema, required keys, types)
``semantic``    does it make sense against *this* registry?  (do the skills
                exist, can every required slot be satisfied, do the parameters
                exist, is any pair of skills incompatible)

A blueprint that passes both is still not trusted: the composer re-checks
exclusivity and the verifier runs the acceptance criteria.  Nothing here
"approves" a plan; it only refuses obviously bad ones early.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from ..skills.registry import SkillRegistry
from ..skills.schema import SkillError

__all__ = [
    "BlueprintError",
    "SkillChoice",
    "Blueprint",
    "TASK_TYPES",
    "RESEARCH_MODES",
    "parse_blueprint",
    "blueprint_schema_text",
    "compact",
    "from_compact",
]

#: Task types the engine distinguishes.  Deliberately *not* game-only: a request
#: to explain CSS or to do arithmetic must not be forced into the game pipeline.
TASK_TYPES = (
    "build_game",        # a playable thing built from skills
    "build_ui",          # a page/interaction without game rules
    "modify_project",    # change something that already exists
    "explain",           # answer from the model / tools, build nothing
    "research",          # gather and summarise information
    "math",              # exact computation
    "chat",              # ordinary conversation
)

RESEARCH_MODES = ("none", "needed", "deferred")


class BlueprintError(ValueError):
    """The blueprint is invalid.  ``errors`` lists every reason found."""

    def __init__(self, errors: Sequence[str]) -> None:
        self.errors = list(errors)
        super().__init__("; ".join(self.errors) if self.errors else "invalid blueprint")


@dataclass
class SkillChoice:
    id: str
    params: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"id": self.id, "params": dict(self.params)}


@dataclass
class Blueprint:
    """A validated plan."""

    task: str
    goal: str
    skills: List[SkillChoice]
    acceptance: List[str] = field(default_factory=list)
    research: str = "none"
    queries: List[str] = field(default_factory=list)
    assumptions: List[str] = field(default_factory=list)
    clarifications: List[str] = field(default_factory=list)
    title: str = "Boxz project"
    viewport: Tuple[int, int] = (640, 360)
    #: Populated by :func:`validate_semantic`; the ids the planner may not use.
    missing_slots: List[str] = field(default_factory=list)

    # -- convenience -----------------------------------------------------
    def skill_ids(self) -> List[str]:
        return [s.id for s in self.skills]

    def selections(self) -> List[Tuple[str, Dict[str, Any]]]:
        return [(s.id, dict(s.params)) for s in self.skills]

    def to_dict(self) -> dict:
        return {
            "task": self.task, "goal": self.goal,
            "skills": [s.to_dict() for s in self.skills],
            "acceptance": list(self.acceptance),
            "research": self.research, "queries": list(self.queries),
            "assumptions": list(self.assumptions),
            "clarifications": list(self.clarifications),
            "title": self.title,
            "viewport": list(self.viewport),
        }

    def render(self) -> str:
        """The canonical one-line JSON form used for training targets."""
        return json.dumps(self.to_dict(), separators=(",", ":"))

    # -- compact form ----------------------------------------------------
    def render_compact(self, registry: Optional[SkillRegistry] = None,
                       include_acceptance: bool = False) -> str:
        """A form small enough for a 512-token context.

        The full JSON repeats every key name and every parameter name.  On a
        small context that is most of the budget before any content.  This
        serialisation drops keys that are empty, drops the defaults that the
        registry would fill in anyway, and uses the shortest unambiguous
        spelling of a skill (its id, one line each).

        It is lossy *by design*: ``from_compact`` restores the plan through
        the same parser as JSON, so anything that would not survive
        validation cannot be smuggled in this way.

        Acceptance criteria are omitted by default because they are *derived*
        from the chosen skills (each skill's headless assertions), so repeating
        them in the plan costs context and adds a second source of truth that
        can disagree.  Pass ``include_acceptance=True`` for a self-contained
        record.
        """
        lines = [f"task={self.task}", f"goal={self.goal}"]
        if self.title and self.title != "Boxz project":
            lines.append(f"title={self.title}")
        lines.append("skills=" + " ".join(
            self._compact_skill(s, registry) for s in self.skills))
        if include_acceptance and self.acceptance:
            lines.append("accept=" + " ".join(self.acceptance))
        if self.research != "none":
            lines.append("research=" + self.research)
            if self.queries:
                lines.append("queries=" + " | ".join(self.queries))
        if self.assumptions:
            lines.append("assume=" + " | ".join(self.assumptions))
        if self.viewport and tuple(self.viewport) != (640, 360):
            lines.append(f"viewport={self.viewport[0]}x{self.viewport[1]}")
        return "\n".join(lines)

    @staticmethod
    def _compact_skill(choice: "SkillChoice",
                       registry: Optional[SkillRegistry]) -> str:
        """``id`` or ``id(k=v,k=v)``, omitting parameters at their default."""
        if not choice.params:
            return choice.id
        shown = dict(choice.params)
        if registry is not None and choice.id in registry:
            defaults = registry.get(choice.id).resolve_params({})
            shown = {k: v for k, v in shown.items()
                     if defaults.get(k) != v}
        if not shown:
            return choice.id
        body = ",".join(f"{k}={_compact_value(v)}" for k, v in shown.items())
        return f"{choice.id}({body})"


def _compact_value(value: Any) -> str:
    """The shortest spelling of a parameter value that round-trips."""
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return repr(value)
    text = str(value)
    return text if all(ch not in text for ch in " ,()|=\n") else json.dumps(text)


def compact(bp: Blueprint,
            registry: Optional[SkillRegistry] = None,
            include_acceptance: bool = False) -> str:
    """Module-level form of :meth:`Blueprint.render_compact`."""
    return bp.render_compact(registry, include_acceptance=include_acceptance)


#: Stands in for the goal until the caller substitutes the user's request.
_GOAL_PLACEHOLDER = "(goal taken from the request)"


def from_compact(text: str,
                 registry: Optional[SkillRegistry] = None) -> Blueprint:
    """Parse the compact form back into a validated blueprint.

    Parsing goes through :func:`parse_blueprint`, so the compact form cannot
    bypass a single rule: an unknown skill or an out-of-range parameter fails
    here exactly as it would from JSON.
    """
    raw: Dict[str, Any] = {"skills": []}
    #: The goal is the user's words, not the model's.  The decoder no longer
    #: emits ``goal=`` (it was the only free-form field, and the model repeated
    #: itself in it); a compact plan carrying one is still accepted, but when it
    #: is absent this placeholder is filled from the request by the caller --
    #: which is where a goal belongs, because only the caller has the request.
    raw["goal"] = _GOAL_PLACEHOLDER
    for line in str(text).splitlines():
        line = line.strip()
        if not line or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if key == "task":
            raw["task"] = value
        elif key == "goal":
            raw["goal"] = value
        elif key == "title":
            raw["title"] = value
        elif key == "research":
            raw["research"] = value
        elif key == "accept":
            raw["acceptance"] = [a for a in value.split() if a]
        elif key == "queries":
            raw["queries"] = [q.strip() for q in value.split("|") if q.strip()]
        elif key == "assume":
            raw["assumptions"] = [a.strip() for a in value.split("|") if a.strip()]
        elif key == "viewport":
            w, _, h = value.partition("x")
            raw["viewport"] = [int(w), int(h)]
        elif key == "skills":
            raw["skills"] = _parse_compact_skills(value)
    return parse_blueprint(raw, registry)


def _parse_compact_skills(text: str) -> List[dict]:
    """Split ``a b(k=v,k=v) c`` on whitespace that is outside parentheses."""
    out: List[dict] = []
    depth, current = 0, ""
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch.isspace() and depth == 0:
            if current:
                out.append(current)
            current = ""
            continue
        current += ch
    if current:
        out.append(current)

    skills: List[dict] = []
    for item in out:
        name, _, rest = item.partition("(")
        params: Dict[str, Any] = {}
        if rest:
            for pair in rest.rstrip(")").split(","):
                if not pair.strip():
                    continue
                k, _, v = pair.partition("=")
                params[k.strip()] = _loose_value(v.strip())
        entry: Dict[str, Any] = {"id": name.strip()}
        if params:
            entry["params"] = params
        skills.append(entry)
    return skills


def _loose_value(text: str) -> Any:
    """Best-effort literal.  Validation later decides if it is acceptable."""
    if text in ("1", "0") and text != "1.0":
        return text == "1"
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        pass
    if text.startswith('"') and text.endswith('"'):
        try:
            return json.loads(text)
        except ValueError:
            return text
    return text


# ------------------------------------------------------------------ parsing
def _as_list(value: Any, what: str, errors: List[str]) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if not isinstance(value, list):
        errors.append(f"{what} must be a list")
        return []
    return value


def parse_blueprint(raw: Mapping[str, Any],
                    registry: Optional[SkillRegistry] = None,
                    *, validate: bool = True) -> Blueprint:
    """Turn model output into a :class:`Blueprint`, or raise.

    Accepts a dict (already parsed JSON) so the caller can decide how strict
    the JSON decoding was.  Never guesses a default for ``task`` or ``skills``:
    a plan that does not say what it is is not a plan.
    """
    errors: List[str] = []
    if not isinstance(raw, Mapping):
        raise BlueprintError(["blueprint must be a JSON object"])

    task = raw.get("task")
    if task not in TASK_TYPES:
        errors.append(f"task must be one of {list(TASK_TYPES)}, got {task!r}")

    goal = raw.get("goal")
    if not isinstance(goal, str) or not goal.strip():
        errors.append("goal must be a non-empty string")
        goal = ""

    skills_raw = raw.get("skills")
    if skills_raw is None:
        errors.append("skills is required (use an empty list only for non-build tasks)")
        skills_raw = []
    if not isinstance(skills_raw, list):
        errors.append("skills must be a list")
        skills_raw = []

    choices: List[SkillChoice] = []
    for item in skills_raw:
        if isinstance(item, str):
            choices.append(SkillChoice(id=item))
            continue
        if not isinstance(item, Mapping) or "id" not in item:
            errors.append(f"each skill must be an id or an object with 'id', got {item!r}")
            continue
        params = item.get("params") or {}
        if not isinstance(params, Mapping):
            errors.append(f"skill {item.get('id')!r}: params must be an object")
            continue
        choices.append(SkillChoice(id=str(item["id"]), params=dict(params)))

    research = raw.get("research", "none")
    if research not in RESEARCH_MODES:
        errors.append(f"research must be one of {list(RESEARCH_MODES)}, got {research!r}")

    viewport = raw.get("viewport") or [640, 360]
    if (not isinstance(viewport, (list, tuple)) or len(viewport) != 2
            or not all(isinstance(v, int) and not isinstance(v, bool)
                       for v in viewport)):
        errors.append("viewport must be [width, height] integers")
        viewport = (640, 360)

    if errors:
        raise BlueprintError(errors)

    bp = Blueprint(
        task=task,
        goal=goal.strip(),
        skills=choices,
        acceptance=[str(a) for a in _as_list(raw.get("acceptance"), "acceptance", errors)],
        research=research,
        queries=[str(q) for q in _as_list(raw.get("queries"), "queries", errors)],
        assumptions=[str(a) for a in _as_list(raw.get("assumptions"), "assumptions", errors)],
        clarifications=[str(c) for c in _as_list(raw.get("clarifications"), "clarifications", errors)],
        title=str(raw.get("title") or "Boxz project"),
        viewport=(int(viewport[0]), int(viewport[1])),
    )
    if errors:
        raise BlueprintError(errors)
    if registry is not None and validate:
        validate_semantic(bp, registry)
    return bp


def validate_semantic(bp: Blueprint, registry: SkillRegistry) -> None:
    """Check the plan against what Boxz can actually do.

    Raises :class:`BlueprintError` listing every problem.  This is the gate that
    stops the model inventing ``mario_maker_skill`` or asking for a parameter
    that does not exist.
    """
    errors: List[str] = []

    if bp.task in ("build_game", "build_ui", "modify_project") and not bp.skills:
        errors.append(f"task {bp.task!r} needs at least one skill")

    seen: set = set()
    for choice in bp.skills:
        if choice.id.startswith("_"):
            errors.append(
                f"skill {choice.id!r} is engine-internal and may not be planned")
            continue
        if choice.id not in registry:
            errors.append(
                f"unknown skill {choice.id!r}; available: {registry.ids()}")
            continue
        if choice.id in seen:
            errors.append(f"skill {choice.id!r} listed twice")
            continue
        seen.add(choice.id)
        skill = registry.get(choice.id)
        try:
            skill.resolve_params(choice.params)
        except SkillError as exc:
            errors.append(str(exc))

    if errors:
        raise BlueprintError(errors)

    # slot coverage: every requirement must be met by something in the plan or
    # by the injected runtime
    provided = {"runtime:loop", "system:input", "system:scene"}
    for choice in bp.skills:
        provided.update(registry.get(choice.id).provides)
    missing = sorted({slot for choice in bp.skills
                      for slot in registry.get(choice.id).requires
                      if slot not in provided})
    if missing:
        bp.missing_slots = missing
        errors.append(
            "unmet requirements: " + ", ".join(
                f"{slot} (needed by "
                f"{[c.id for c in bp.skills if slot in registry.get(c.id).requires]})"
                for slot in missing)
            + "; nothing in the registry provides them")

    # exclusivity inside the plan
    owners: Dict[str, List[str]] = {}
    for choice in bp.skills:
        for slot in registry.get(choice.id).provides:
            owners.setdefault(slot, []).append(choice.id)
    exclusive = {"runtime:loop", "system:controls", "system:physics",
                 "system:collision", "system:damage", "system:win", "style:theme"}
    for slot, who in owners.items():
        if slot in exclusive and len(who) > 1:
            errors.append(f"slot {slot!r} is exclusive but {who} all provide it")

    if errors:
        raise BlueprintError(errors)


# ------------------------------------------------------------------ schema
def blueprint_schema_text(registry: Optional[SkillRegistry] = None,
                          max_chars: Optional[int] = None) -> str:
    """The schema, as text for a prompt or a docstring.

    Includes the live skill catalogue when a registry is given, because the
    model must be shown the *actual* skills it is allowed to name.

    ``max_chars`` truncates the *catalogue* only -- never the rules.  A prompt
    that will not fit the context is worse than a short one: the model then
    ignores the tail, which is where the rules are.
    """
    lines = [
        '{"task": one of ' + "|".join(TASK_TYPES) + ",",
        ' "goal": short string,',
        ' "skills": [{"id": skill_id, "params": {...}}, ...],',
        ' "acceptance": ["a checkable statement", ...],',
        ' "research": "none"|"needed"|"deferred",',
        ' "queries": [search query, ...],',
        ' "assumptions": [string, ...],',
        ' "viewport": [w, h]}',
    ]
    if registry is not None:
        lines.append("")
        lines.append("available skills:")
        catalogue = registry.catalogue()
        if max_chars is not None:
            head = "\n".join(lines)
            budget = max(200, max_chars - len(head) - 20)
            if len(catalogue) > budget:
                catalogue = catalogue[:budget].rsplit("\n", 1)[0] + "\n..."
        lines.append(catalogue)
    return "\n".join(lines)
