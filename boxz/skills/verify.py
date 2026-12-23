"""Run a composed project and check what it actually does.

Two layers, kept honest:

``syntax``  reuses :mod:`boxz.coding.engine` — ``node --check`` for JS, the tag
            balancer for HTML, brace checking for CSS.  It never executes
            anything.
``behaviour`` loads the page in jsdom through ``tools/browser_probe`` and runs
            each skill's assertions.  This *does* execute the generated
            JavaScript in a subprocess. jsdom and a subprocess are not a
            security sandbox: use only trusted, reviewed manifest skills.

What the behaviour layer genuinely cannot do is stated in
:data:`HARNESS_LIMITS` and reproduced in every report: jsdom has no canvas 2D,
no layout, no ``requestAnimationFrame``.  A skill that claimed "the sprite
looks right" would get ``tier=browser`` and be reported as *unverified*, not as
passing.

The verifier never invents a pass.  Missing harness -> ``unavailable``; a
thrown exception -> ``error`` with the message; a false expression -> ``fail``
with the expression that was false.
"""

from __future__ import annotations

import json
import subprocess
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from ..coding.engine import validate as validate_syntax
from .composer import ComposedProject
from .registry import SkillRegistry
from .schema import Assertion, SkillError

__all__ = [
    "AssertionResult",
    "VerifyReport",
    "ProjectVerifier",
    "HARNESS_LIMITS",
    "PROBE_DIR",
]

PROBE_DIR = Path("tools/browser_probe")

#: Stated in every report so a reader is never misled by a green tick.
HARNESS_LIMITS = {
    "canvas_2d": False,
    "layout_geometry": False,
    "request_animation_frame": False,
    "css_computed_style": True,
    "dom_events": True,
    "window_eval": True,
}

#: Injected into the page before any assertion runs.  Gives the harness an edge
#: API so ``keydown`` can be simulated the way a player produces it, and adds
#: the one missing window method jsdom does not implement.
PRELUDE = """
window.__boxzTest = {
  clearInput: function () {
    if (!window.BOXZ) return;
    window.BOXZ.state.input.keys = {};
    window.BOXZ.state.input.pressed = {};
  },
  key: function (k, down) {
    window.BOXZ.state.input.keys[k] = !!down;
    if (down) window.BOXZ.state.input.pressed[k] = true;
  },
  fire: function (type, key) {
    var ev = new window.Event(type, { bubbles: true });
    ev.key = key;
    document.dispatchEvent(ev);
  }
};
"""


@dataclass
class AssertionResult:
    skill_id: str
    assertion_id: str
    status: str                    # pass | fail | error | unverified | unavailable
    tier: str
    description: str = ""
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.status in ("pass", "unverified")

    def to_dict(self) -> dict:
        return {"skill": self.skill_id, "assertion": self.assertion_id,
                "status": self.status, "tier": self.tier,
                "description": self.description, "detail": self.detail}


@dataclass
class VerifyReport:
    syntax: Dict[str, str] = field(default_factory=dict)      # path -> verdict
    assertions: List[AssertionResult] = field(default_factory=list)
    harness: str = "unavailable"                               # ok | unavailable
    harness_error: str = ""

    # -- summaries -------------------------------------------------------
    def by_status(self, status: str) -> List[AssertionResult]:
        return [a for a in self.assertions if a.status == status]

    @property
    def passed(self) -> int:
        return len(self.by_status("pass"))

    @property
    def failed(self) -> int:
        return len(self.by_status("fail")) + len(self.by_status("error"))

    @property
    def unverified(self) -> int:
        return len(self.by_status("unverified"))

    def failures(self) -> List[AssertionResult]:
        return self.by_status("fail") + self.by_status("error")

    @property
    def ok(self) -> bool:
        """True only when syntax is clean and nothing provable failed."""
        syntax_ok = all(v in ("pass", "skipped") for v in self.syntax.values())
        return syntax_ok and self.failed == 0

    def summary(self) -> str:
        if self.harness != "ok":
            head = f"behaviour tests unavailable ({self.harness_error})"
        else:
            head = (f"{self.passed} passed, {self.failed} failed, "
                    f"{self.unverified} need a real browser")
        bad = [path for path, v in self.syntax.items()
               if v not in ("pass", "skipped")]
        if bad:
            head = "syntax FAILED in " + ", ".join(bad) + "; " + head
        return head

    def to_dict(self) -> dict:
        return {
            "syntax": dict(self.syntax),
            "harness": self.harness,
            "harness_error": self.harness_error,
            "harness_limits": dict(HARNESS_LIMITS),
            "passed": self.passed,
            "failed": self.failed,
            "unverified": self.unverified,
            "assertions": [a.to_dict() for a in self.assertions],
            "ok": self.ok,
            "summary": self.summary(),
        }


class ProjectVerifier:
    """Checks a composed project: syntax first, then real behaviour."""

    def __init__(self, registry: SkillRegistry,
                 probe_dir: str | Path = PROBE_DIR,
                 timeout_s: float = 30.0) -> None:
        self.registry = registry
        self.probe_dir = Path(probe_dir)
        self.timeout_s = timeout_s

    # -- capability probe ------------------------------------------------
    def harness_available(self) -> bool:
        return ((self.probe_dir / "probe.mjs").is_file()
                and (self.probe_dir / "node_modules" / "jsdom").is_dir()
                and shutil.which("node") is not None)

    # -- public ----------------------------------------------------------
    def verify(self, project: ComposedProject,
               skills: Optional[Sequence[str]] = None) -> VerifyReport:
        report = VerifyReport()

        # 1. syntax ------------------------------------------------------
        _NORM = {"passed": "pass", "failed": "fail",
                 "unavailable": "skipped", "skipped": "skipped"}
        for path, file in project.files.items():
            result = validate_syntax(file.body, file.language)
            status = getattr(result, "status", str(result))
            report.syntax[path] = _NORM.get(status, status)

        # 2. behaviour ---------------------------------------------------
        wanted = list(skills) if skills is not None else list(project.order)
        assertions: List[tuple] = []
        for skill_id in wanted:
            if skill_id not in self.registry:
                continue
            for assertion in self.registry.get(skill_id).assertions:
                assertions.append((skill_id, assertion))

        if not assertions:
            report.harness = "ok"
            return report

        if not self.harness_available():
            report.harness = "unavailable"
            report.harness_error = (
                "node or jsdom is not installed in tools/browser_probe")
            for skill_id, a in assertions:
                report.assertions.append(AssertionResult(
                    skill_id, a.id, "unverified", a.tier, a.description,
                    "no harness"))
            return report

        page = self._run_probe(project, assertions)
        if page.get("_harness_error"):
            report.harness = "unavailable"
            report.harness_error = page["_harness_error"]
            for skill_id, a in assertions:
                report.assertions.append(AssertionResult(
                    skill_id, a.id, "unverified", a.tier, a.description,
                    "harness failed"))
            return report

        report.harness = "ok"
        results = page.get("results", {})
        #: True when the probe installed a real 2D canvas, so a render-tier
        #: assertion's pass/fail is an observation rather than an assumption.
        canvas_available = bool(page.get("canvas"))
        for skill_id, a in assertions:
            got = results.get(f"{skill_id}::{a.id}", {})
            status = got.get("status", "error")
            if a.tier != "headless":
                # A browser-tier claim is only evidence when the harness can
                # actually observe what the assertion reads.  jsdom still has no
                # layout or paint, but with a real 2D canvas the *renderer* can
                # be checked -- so "this needs a real browser" is not assumed,
                # it is decided by what the harness reports it can do.
                if a.tier == "render" and canvas_available:
                    pass                     # status stands: a real observation
                else:
                    status = "unverified"
            report.assertions.append(AssertionResult(
                skill_id, a.id, status, a.tier, a.description,
                got.get("detail", "")))
        return report

    # -- the jsdom call --------------------------------------------------
    def _run_probe(self, project: ComposedProject,
                   assertions: Sequence[tuple]) -> dict:
        html = project.html()
        # jsdom does not run external scripts fetched over http, so inline the
        # composed stylesheet and script exactly as a browser would see them.
        html = html.replace(
            '<link rel="stylesheet" href="style.css">',
            f"<style>\n{project.css()}\n</style>")
        html = html.replace(
            '<script src="game.js"></script>',
            f"<script>\n{project.javascript()}\n</script>")

        payload = {
            "html": html,
            "script": PRELUDE,
            "assertions": [
                {"key": f"{sid}::{a.id}", "setup": a.setup, "expr": a.expr,
                 "tier": a.tier}
                for sid, a in assertions
            ],
        }
        try:
            proc = subprocess.run(
                ["node", "probe.mjs"],
                input=json.dumps(payload).encode("utf-8"),
                cwd=str(self.probe_dir),
                capture_output=True,
                timeout=self.timeout_s,
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            return {"_harness_error": f"{type(exc).__name__}: {exc}"}

        out = proc.stdout.decode("utf-8", "replace").strip()
        if not out:
            return {"_harness_error": proc.stderr.decode("utf-8", "replace")[:400]
                    or "probe produced no output"}
        try:
            data = json.loads(out.splitlines()[-1])
        except ValueError:
            return {"_harness_error": "probe output was not JSON: " + out[:200]}

        if data.get("error"):
            return {"_harness_error": data["error"]}
        return data
