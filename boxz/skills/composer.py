"""The skill composer: blueprint -> a coherent project, deterministically.

Why this exists
---------------
Concatenating skill sources produces a broken page: three skills each declare
their own loop, two declare ``const GRAVITY``, and every one of them tries to
own the canvas.  The composer solves that *structurally* rather than by a pile
of special cases:

1. **Slots.**  Every skill says what it ``requires`` and ``provides``.  A
   requirement that nothing provides is an error before a single character of
   JavaScript is written.
2. **Ordering.**  A topological sort over *slot edges*: if skill A provides a
   slot skill B requires, A runs first.  Ambiguous/independent skills are
   ordered by their declared phase, then by id, so the output is stable.
3. **Conflicts.**  Two skills that provide the same *exclusive* slot
   (``runtime:loop``, ``system:controls``) cannot coexist.  This is data
   (``conflicts``), not a hardcoded if-statement per pair.
4. **One loop.**  The runtime owns ``requestAnimationFrame``.  Skills register
   ``update``/``draw`` callbacks.  There is no code path by which a skill can
   start a second loop, because skills never call ``requestAnimationFrame``.
5. **Namespacing.**  Object ids are the skill's own names (``player``,
   ``enemy_1``); the runtime refuses a duplicate namespace at add time, so a
   collision is a loud error rather than a silent overwrite.
6. **Parameter substitution.**  ``__name__`` placeholders are replaced from the
   validated parameter set only.  An unreplaced placeholder is an error, never
   shipped (this is the failure mode that produced broken templates before).

What the composer does *not* do: it does not fix a plan.  If the blueprint asks
for ``touch_controls`` and ``keyboard_controls`` together, the answer is a
structured error the planner must resolve, not a silent choice between them.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from ..skills.registry import SkillRegistry
from ..skills.schema import Skill, SkillError

__all__ = [
    "ComposeError",
    "ComposedProject",
    "Composer",
    "PLACEHOLDER_RE",
    "RUNTIME_SKILL",
]

PLACEHOLDER_RE = re.compile(r"__([a-z][a-z0-9_]*)__")

RUNTIME_SKILL = "_runtime"

#: Slots that only one skill may provide.  Everything else may be provided by
#: several skills (many skills add objects; only one owns the loop).
EXCLUSIVE_SLOTS = frozenset({
    "runtime:loop",
    "system:controls",
    "system:physics",
    "system:collision",
    "system:damage",
    "system:win",
    "style:theme",
})

#: Draw/update order for independent skills.  Background first, HUD last.
#: Skills may override with ``order`` in their manifest; this is the fallback
#: so two unrelated visual skills never fight over z-order by accident.
PHASE_ORDER = {
    "core": 0,       # the runtime
    "visual": 10,    # backgrounds, renderers
    "entities": 20,  # spawn and patrol
    "input": 30,     # read keys into intent (vx)
    "physics": 40,   # turn intent into velocity (vy, gravity, jump)
    "motion": 42,    # integrate velocity into position -- exactly once
    "rules": 50,     # collisions resolve the *result* of integration, then
                     # damage, score and win conditions read the settled state
    "ui": 90,        # HUD last, so it paints the state of this frame
}

#: Language -> (extension, page tag) for turning sources into a page.
HTML_LANGS = {"html"}
CSS_LANGS = {"css"}


class ComposeError(ValueError):
    """The blueprint cannot be composed.  ``problems`` lists every reason."""

    def __init__(self, message: str, problems: Optional[Sequence[str]] = None) -> None:
        self.problems = list(problems or ([message] if message else []))
        super().__init__(message if not problems else
                         "; ".join(self.problems))


@dataclass
class ComposedFile:
    path: str
    language: str
    body: str
    skill_ids: List[str] = field(default_factory=list)


@dataclass
class ComposedProject:
    """A runnable project: three files, plus everything needed to explain it."""

    files: Dict[str, ComposedFile]
    order: List[str]
    params: Dict[str, Dict[str, Any]]
    skills: List[str]

    def entry(self) -> str:
        return "index.html"

    def text(self, path: str) -> str:
        return self.files[path].body

    def html(self) -> str:
        return self.files["index.html"].body

    def javascript(self) -> str:
        return self.files.get("game.js", ComposedFile("", "", "")).body

    def css(self) -> str:
        return self.files.get("style.css", ComposedFile("", "", "")).body

    def total_bytes(self) -> int:
        return sum(len(f.body.encode("utf-8")) for f in self.files.values())

    def to_artifacts(self) -> dict:
        return {
            "entry": self.entry(),
            "skills": list(self.skills),
            "order": list(self.order),
            "params": self.params,
            "files": [{"path": f.path, "language": f.language,
                       "bytes": len(f.body.encode("utf-8")),
                       "content": f.body} for f in self.files.values()],
        }


class Composer:
    """Turns ``[(skill_id, params), ...]`` into a :class:`ComposedProject`."""

    def __init__(self, registry: SkillRegistry) -> None:
        self.registry = registry

    # -- public ----------------------------------------------------------
    def compose(self, selections: Sequence[Tuple[str, Mapping[str, Any]]],
                project_params: Optional[Mapping[str, Any]] = None,
                title: str = "Boxz game") -> ComposedProject:
        problems: List[str] = []

        # 1. every id must exist
        skills: List[Skill] = []
        seen: Set[str] = set()
        for skill_id, _ in selections:
            if skill_id not in self.registry:
                problems.append(f"unknown skill {skill_id!r}")
                continue
            if skill_id in seen:
                problems.append(f"skill {skill_id!r} selected twice")
                continue
            seen.add(skill_id)
            skills.append(self.registry.get(skill_id))
        if problems:
            raise ComposeError("cannot compose", problems)

        if RUNTIME_SKILL not in self.registry:
            raise ComposeError("the runtime skill is missing from the registry")

        # 2. resolve parameters (validated) ------------------------------
        resolved: Dict[str, Dict[str, Any]] = {}
        for (skill_id, given), skill in zip(selections, skills):
            try:
                resolved[skill_id] = skill.resolve_params(given)
            except SkillError as exc:
                problems.append(str(exc))

        # 3. slot coverage ----------------------------------------------
        provided: Dict[str, List[str]] = {}
        for skill in skills:
            for slot in skill.provides:
                provided.setdefault(slot, []).append(skill.id)
        # the runtime is injected, so its slots are available to everyone
        runtime = self.registry.get(RUNTIME_SKILL)
        for slot in runtime.provides:
            provided.setdefault(slot, []).append(RUNTIME_SKILL)

        for skill in skills:
            for slot in skill.requires:
                if slot not in provided:
                    problems.append(
                        f"skill {skill.id!r} requires {slot!r}, which nothing "
                        f"in this plan provides")

        # 4. exclusive slots and declared conflicts ----------------------
        for slot, owners in provided.items():
            if slot in EXCLUSIVE_SLOTS and len(owners) > 1:
                problems.append(
                    f"slot {slot!r} is exclusive but is provided by "
                    f"{sorted(owners)}; pick one")
        for skill in skills:
            for other in skill.conflicts:
                if other in seen and other != skill.id:
                    problems.append(
                        f"skills {skill.id!r} and {other!r} are declared "
                        f"incompatible")

        if problems:
            raise ComposeError("cannot compose", problems)

        # 5. order -------------------------------------------------------
        order = self._order(skills, provided)

        # 6. render ------------------------------------------------------
        files = self._render(order, resolved, project_params or {},
                             title=title)
        return ComposedProject(
            files={f.path: f for f in files},
            order=order,
            params=resolved,
            skills=list(order),
        )

    # -- ordering --------------------------------------------------------
    def _order(self, skills: Sequence[Skill], provided: Dict[str, List[str]]) -> List[str]:
        """Topological sort over slot edges, then phase, then id."""
        by_id = {s.id: s for s in skills}
        ids = list(by_id)

        # Edges come from explicit `after` declarations only.  Slot
        # requirements are an *existence* check (step 3), not an ordering
        # statement: "needs a movers to exist" does not mean "must run after
        # the mover", and treating it that way inverted the physics pipeline.
        deps: Dict[str, Set[str]] = {sid: set() for sid in ids}
        for sid in ids:
            for dep in by_id[sid].after:
                if dep in by_id and dep != sid:
                    deps[sid].add(dep)

        # Cycle check first: Kahn's count never reaches zero on a cycle.
        indeg = {sid: len(deps[sid]) for sid in ids}
        queue = [s for s in ids if indeg[s] == 0]
        seen = 0
        while queue:
            node = queue.pop()
            seen += 1
            for sid in ids:
                if node in deps[sid]:
                    indeg[sid] -= 1
                    if indeg[sid] == 0:
                        queue.append(sid)
        if seen != len(ids):
            cycle = sorted(s for s in ids if indeg[s] > 0)
            raise ComposeError("cannot compose",
                               [f"dependency cycle among {cycle}"])

        # Order by the *strictest* constraint in the graph: a skill must come
        # after the largest phase among itself and everything it transitively
        # depends on.  A plain Kahn queue is wrong here -- it emits a node as
        # soon as that node is ready, so an independent skill could slip in
        # before a dependency of a later one.  That is exactly how simple
        # movement ended up running before the physics that feeds it.
        depth: Dict[str, int] = {}

        def rank(sid: str) -> int:
            if sid in depth:
                return depth[sid]
            own = self._phase(by_id[sid]) * 10
            best = own
            for dep in deps[sid]:
                best = max(best, rank(dep) + 1)
            depth[sid] = best
            return best

        return sorted(ids, key=lambda s: (rank(s), self._phase(by_id[s]), s))

    @staticmethod
    def _phase(skill: Skill) -> int:
        return PHASE_ORDER.get(skill.category, 60)

    # -- rendering -------------------------------------------------------
    def _render(self, order: Sequence[str],
                resolved: Dict[str, Dict[str, Any]],
                project_params: Mapping[str, Any],
                title: str) -> List[ComposedFile]:
        runtime = self.registry.get(RUNTIME_SKILL)
        runtime_params = dict(runtime.defaults())
        for key, value in project_params.items():
            if key in runtime_params:
                runtime_params[key] = runtime.param(key).coerce(value)

        js_parts: List[str] = []
        css_parts: List[str] = []
        html_parts: List[str] = []
        owners: Dict[str, List[str]] = {"game.js": [], "style.css": [], "index.html": []}

        width = runtime_params.get("width", 640)
        height = runtime_params.get("height", 360)

        # Configuration must be visible to every skill at *load* time: a skill
        # that reads BOXZ.params.width while it registers would otherwise see
        # the default and build a 640px world inside a 800px canvas.
        js_parts.append(_CONFIG_TEMPLATE.format(
            width=width, height=height,
            speed=float(runtime_params.get("speed_scale", 1.0))))

        # runtime next, always
        for path, language, body in runtime.source():
            body = self._substitute(runtime, runtime_params, body)
            js_parts.append(f"/* --- skill: {RUNTIME_SKILL} --- */\n{body}")
            owners["game.js"].append(RUNTIME_SKILL)

        # then each skill in order
        for index, skill_id in enumerate(order):
            skill = self.registry.get(skill_id)
            params = resolved[skill_id]
            params = dict(params)
            # Update/draw order comes from the *phase*, not from the position
            # in the plan: a backdrop must paint before the entities it sits
            # behind no matter how the planner happened to list them.
            # Monotone in the composed order: registration order is the
            # execution order, so two skills can never swap at runtime.
            params["order"] = index + 1
            for path, language, body in skill.source():
                body = self._substitute(skill, params, body, language)
                if language in CSS_LANGS or path.endswith(".css"):
                    css_parts.append(f"/* --- skill: {skill_id} --- */\n{body}")
                    owners["style.css"].append(skill_id)
                elif language in HTML_LANGS or path.endswith(".html"):
                    html_parts.append(f"<!-- skill: {skill_id} -->\n{body}")
                    owners["index.html"].append(skill_id)
                elif not body.strip():
                    continue
                else:
                    js_parts.append(f"/* --- skill: {skill_id} --- */\n{body}")
                    owners["game.js"].append(skill_id)

        html = _PAGE_TEMPLATE.format(
            title=_escape(title),
            width=width,
            height=height,
            body="\n".join(html_parts) or
                 f'<canvas id="boxz-canvas" width="{width}" height="{height}"></canvas>',
        )

        files = [
            ComposedFile("game.js", "javascript",
                         "\n\n".join(js_parts + [_boot_js(width, height)]),
                         owners["game.js"]),
            ComposedFile("style.css", "css", "\n\n".join(css_parts) or _DEFAULT_CSS,
                         owners["style.css"]),
            ComposedFile("index.html", "html", html, owners["index.html"]),
        ]
        return files

    @staticmethod
    def _substitute(skill: Skill, params: Mapping[str, Any], body: str,
                    language: str = "javascript") -> str:
        """Replace ``__name__`` with the validated literal for that parameter.

        The literal must be correct *for the language the file is written in*.
        A JSON-quoted string is right in JavaScript and wrong in CSS: a
        ``background: "#fff4e6"`` declaration is invalid and the browser drops
        it silently, which makes a theme look applied while painting nothing.
        """
        def repl(m: "re.Match[str]") -> str:
            name = m.group(1)
            if name not in params:
                raise ComposeError(
                    "cannot compose",
                    [f"skill {skill.id!r}: source uses __{name}__ but the "
                     f"manifest does not declare it "
                     f"(declared: {sorted(params)})"])
            value = params[name]
            text = str(value)
            if language in CSS_LANGS:
                # raw token; a stray quote/semicolon here would break out of
                # the declaration, so refuse anything that is not plain.
                if any(ch in text for ch in ";{}<>"):
                    raise ComposeError(
                        "cannot compose",
                        [f"skill {skill.id!r}: parameter {name!r} is not safe "
                         f"in CSS: {text!r}"])
                return text
            if language in HTML_LANGS:
                return _escape(text)
            if isinstance(value, bool):
                return "true" if value else "false"
            if isinstance(value, (int, float)):
                return repr(value)
            # A structured param is a JS *literal*, not a string containing
            # JSON: skills read ``VILLAINS[0].kind`` directly.  Validated as
            # plain data by ParamSpec.coerce, so this cannot emit anything but
            # an array or an object.
            if isinstance(value, (list, dict)):
                return json.dumps(value)
            return json.dumps(text)

        out = PLACEHOLDER_RE.sub(repl, body)
        leftover = PLACEHOLDER_RE.search(out)
        if leftover:                      # pragma: no cover - belt and braces
            raise ComposeError(
                "cannot compose",
                [f"skill {skill.id!r}: unreplaced placeholder "
                 f"{leftover.group(0)}"])
        return out


def _escape(text: str) -> str:
    """Escape a title for HTML text context (no attribute quoting needed)."""
    return (text.replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace('"', "&quot;"))


# ------------------------------------------------------------------ templates
_PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<link rel="stylesheet" href="style.css">
</head>
<body>
{body}
<script src="game.js"></script>
</body>
</html>
"""

_CONFIG_TEMPLATE = """/* --- configuration: composer-generated, runs before any skill --- */
(function (global) {{
  "use strict";
  if (!global.BOXZ) return;
  global.BOXZ.configure({{ width: {width}, height: {height}, speed_scale: {speed} }});
}}(typeof window !== "undefined" ? window : this));
"""

def _boot_js(width: int, height: int) -> str:
    """The boot block: starts the loop, after every skill has registered.

    Built by concatenation rather than ``str.format`` on purpose.  This template
    contains JavaScript object literals and a ``getContext("2d")`` call, and
    every previous attempt to express it as a format string either emitted a
    literal ``{{`` (a syntax error that silently stopped the whole game) or blew
    up on ``2d"`` being read as a conversion specifier.  There is nothing to
    gain from templating four numbers.
    """
    return (
        "/* --- skill: boot --- */\n"
        "/* Composer-generated. Not a skill: this is the only place that starts\n"
        " * the animation loop, and it is emitted after every skill registered. */\n"
        "(function (global) {\n"
        '  "use strict";\n'
        "  var B = global.BOXZ;\n"
        "  if (!B) return;\n"
        "  B.bind(global);\n"
        '  var canvas = document.getElementById("boxz-canvas");\n'
        "  var ctx = null;\n"
        "  if (canvas) {\n"
        f"    canvas.width = {int(width)};\n"
        f"    canvas.height = {int(height)};\n"
        '    ctx = canvas.getContext ? canvas.getContext("2d") : null;\n'
        "  }\n"
        "  // A headless harness (jsdom) has no rAF.  Detect that and stay\n"
        "  // step-driven, so a test can call BOXZ.step() deterministically.\n"
        "  if (ctx && global.requestAnimationFrame) {\n"
        "    B.start(canvas, ctx);\n"
        "  }\n"
        '})(typeof window !== "undefined" ? window : this);\n'
    )


_DEFAULT_CSS = """* { box-sizing: border-box; }
body { margin: 0; min-height: 100vh; display: grid; place-items: center;
       background: #0e1116; color: #e6edf3; font-family: monospace; }
canvas { display: block; }
"""
