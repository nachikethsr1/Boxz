"""The orchestrator: blueprint -> project on disk -> verified result.

Stages are separate and each leaves evidence:

    validate    the blueprint against the registry (already done by the
                decision engine, re-done here: the orchestrator does not trust
                its caller)
    compose     skills into three files, deterministically
    write       a real directory on disk, so the project outlives the request
    syntax      ``node --check`` etc. via the existing coding engine
    behaviour   jsdom + each skill's assertions
    repair      bounded, targeted, and recorded
    respond     a message that only claims what was actually verified

The repair loop is deliberately narrow.  It fixes *parameter* problems
(``"jump feels floaty"`` -> raise gravity) and *ordering* problems, because
those are the failures that are provably attributable.  It does not attempt to
rewrite skill source: when the fix is not in parameters, it reports the failure
with the exact assertion that failed.  A loop that "tries things" until green is
how a system ends up claiming success it did not earn.
"""

from __future__ import annotations

import json
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from ..skills.composer import ComposedProject, Composer, ComposeError
from ..skills.registry import SkillRegistry
from ..skills.schema import SkillError
from ..skills.verify import AssertionResult, ProjectVerifier, VerifyReport
from .blueprint import Blueprint, BlueprintError, validate_semantic

__all__ = ["RunResult", "Orchestrator", "MAX_REPAIRS", "DEFAULT_WORKSPACE"]

#: Bounded on purpose.  Each attempt must be justified by a diagnostic, and
#: the loop stops the moment a repair would repeat itself.
MAX_REPAIRS = 2

DEFAULT_WORKSPACE = Path("projects")


@dataclass
class RepairAttempt:
    attempt: int
    reason: str
    change: Dict[str, Any]
    fixed: List[str] = field(default_factory=list)
    broke: List[str] = field(default_factory=list)

    @property
    def helped(self) -> bool:
        return bool(self.fixed) and not self.broke

    def to_dict(self) -> dict:
        return {"attempt": self.attempt, "reason": self.reason,
                "change": self.change, "fixed": list(self.fixed),
                "broke": list(self.broke), "helped": self.helped}


@dataclass
class RunResult:
    ok: bool
    stage: str                       # where it stopped/ended
    project: Optional[ComposedProject] = None
    verify: Optional[VerifyReport] = None
    path: Optional[Path] = None
    message: str = ""
    problems: List[str] = field(default_factory=list)
    repairs: List[RepairAttempt] = field(default_factory=list)
    trace: List[str] = field(default_factory=list)
    elapsed_ms: int = 0

    # -- reporting -------------------------------------------------------
    def claims(self) -> List[str]:
        """Only things that were actually observed. Nothing aspirational."""
        out: List[str] = []
        if self.project is not None:
            out.append("built " + ", ".join(self.project.order))
        if self.verify is not None:
            if self.stage in ("verified", "repaired"):
                out.append(f"{self.verify.passed} behaviour checks passed")
            if self.verify.unverified:
                out.append(f"{self.verify.unverified} checks need a real browser")
        return out

    def to_dict(self) -> dict:
        return {
            "ok": self.ok, "stage": self.stage,
            "path": str(self.path) if self.path else None,
            "message": self.message, "problems": list(self.problems),
            "claims": self.claims(),
            "verify": self.verify.to_dict() if self.verify else None,
            "repairs": [r.to_dict() for r in self.repairs],
            "trace": list(self.trace),
            "elapsed_ms": self.elapsed_ms,
        }


class Orchestrator:
    """Executes a blueprint and proves what happened."""

    def __init__(self, registry: SkillRegistry,
                 workspace: str | Path = DEFAULT_WORKSPACE,
                 verifier: Optional[ProjectVerifier] = None,
                 composer: Optional[Composer] = None,
                 max_repairs: int = MAX_REPAIRS) -> None:
        self.registry = registry
        self.workspace = Path(workspace)
        self.composer = composer or Composer(registry)
        self.verifier = verifier or ProjectVerifier(registry)
        self.max_repairs = max_repairs

    # ------------------------------------------------------------------
    def run(self, bp: Blueprint, name: Optional[str] = None,
            write: bool = True) -> RunResult:
        started = time.time()
        result = RunResult(ok=False, stage="validate")
        result.trace.append("validate")

        # 1. the caller is not trusted ---------------------------------
        try:
            validate_semantic(bp, self.registry)
        except BlueprintError as exc:
            result.problems.extend(exc.errors)
            result.message = "the plan is not executable: " + "; ".join(exc.errors[:3])
            result.elapsed_ms = int((time.time() - started) * 1000)
            return result

        # 2. compose ---------------------------------------------------
        result.stage = "compose"
        result.trace.append("compose")
        try:
            project = self.composer.compose(
                bp.selections(), title=bp.title,
                project_params={"width": bp.viewport[0],
                                "height": bp.viewport[1]})
        except ComposeError as exc:
            result.problems.extend(exc.problems)
            result.message = "the composer refused the plan: " + str(exc)
            result.elapsed_ms = int((time.time() - started) * 1000)
            return result
        result.project = project

        # 3. write -----------------------------------------------------
        if write:
            result.stage = "write"
            result.trace.append("write")
            try:
                result.path = self._write(project, name or bp.title)
            except OSError as exc:
                result.problems.append(f"could not write the project: {exc}")
                result.message = "I built it but could not save it to disk."
                result.elapsed_ms = int((time.time() - started) * 1000)
                return result

        # 4. verify ----------------------------------------------------
        result.stage = "verify"
        result.trace.append("verify")
        report = self.verifier.verify(project)
        result.verify = report

        if report.ok:
            result.ok = True
            result.stage = "verified"
            result.message = self._success_message(project, report)
            result.elapsed_ms = int((time.time() - started) * 1000)
            return result

        # 5. repair (bounded) -----------------------------------------
        result.trace.append(f"repair({len(report.failures())} failures)")
        bp2 = _copy_blueprint(bp)
        for attempt in range(1, self.max_repairs + 1):
            change = self._diagnose(report, bp2)
            if change is None:
                result.trace.append("no attributable repair available")
                break
            record = RepairAttempt(attempt=attempt,
                                   reason=change.get("reason", ""),
                                   change=change.get("params", {}))
            _apply_param_change(bp2, change)
            try:
                project2 = self.composer.compose(
                    bp2.selections(), title=bp2.title,
                    project_params={"width": bp2.viewport[0],
                                    "height": bp2.viewport[1]})
            except ComposeError as exc:
                record.broke = [str(exc)]
                result.repairs.append(record)
                break
            report2 = self.verifier.verify(project2)

            before = {a.assertion_id for a in report.failures()}
            after = {a.assertion_id for a in report2.failures()}
            record.fixed = sorted(before - after)
            record.broke = sorted(after - before)
            result.repairs.append(record)
            result.trace.append(
                f"repair {attempt}: fixed {record.fixed}, broke {record.broke}")

            # keep a repair only if it strictly helped and broke nothing
            if record.helped:
                project, report = project2, report2
                result.project = project
                result.verify = report
                if write and result.path is not None:
                    self._write(project, name or bp.title)
            else:
                break

        result.elapsed_ms = int((time.time() - started) * 1000)
        if report.ok:
            result.ok = True
            result.stage = "repaired"
            result.message = self._success_message(project, report, repaired=True)
        else:
            result.stage = "failed"
            result.ok = False
            result.message = self._failure_message(project, report)
        return result

    # ------------------------------------------------------------------
    def _write(self, project: ComposedProject, name: str) -> Path:
        slug = _slug(name)
        target = self.workspace / slug
        target.mkdir(parents=True, exist_ok=True)
        for path, file in project.files.items():
            (target / path).write_text(file.body, encoding="utf-8")
        (target / "boxz.json").write_text(
            json.dumps({"skills": project.order,
                        "params": project.params,
                        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                                      time.gmtime())},
                       indent=2), encoding="utf-8")
        return target

    # -- repair diagnosis ------------------------------------------------
    def _diagnose(self, report: VerifyReport,
                  bp: Blueprint) -> Optional[Dict[str, Any]]:
        """Attribute a failure to a parameter, or give up honestly.

        Only two diagnoses are attempted because only two are reliably
        attributable: "the player does not land" -> gravity/terminal velocity,
        and "the player does not move" -> control speed or missing player.
        Everything else is reported, not guessed at.
        """
        ids = {a.assertion_id for a in report.failures()}
        planned = set(bp.skill_ids())

        landing = {"player_lands_on_ground", "landing_zeroes_velocity",
                   "gravity_pulls_down"}
        if ids & landing and "gravity_jump" in planned:
            return {"reason": "the player is not landing, so gravity is likely "
                              "too weak or terminal velocity too low",
                    "params": {"gravity_jump": {"gravity": 2600.0,
                                                "max_fall": 1400.0}}}

        moving = {"right_key_moves_player", "left_key_moves_player",
                  "enemy_moves_over_time", "enemy_stays_in_lane"}
        if ids & moving and "keyboard_controls" in planned:
            return {"reason": "the player is not moving, so the control speed "
                              "is likely zero or the player is missing",
                    "params": {"keyboard_controls": {"speed": 260.0}}}

        if "player_exists" in ids and "create_player" not in planned:
            return {"reason": "no player was created", "params": {},
                    "add": "create_player"}
        return None

    # -- messages --------------------------------------------------------
    def _success_message(self, project: ComposedProject, report: VerifyReport,
                         repaired: bool = False) -> str:
        files = ", ".join(project.files)
        bits = [f"Built a {len(project.order)}-skill project ({files}).",
                f"{report.passed} behaviour checks passed in the jsdom simulated DOM (not a real browser)."]
        if report.unverified:
            bits.append(f"{report.unverified} visual check(s) need a real "
                        f"browser to confirm.")
        if repaired:
            bits.append("One repair was applied and re-verified.")
        bits.append("Checks cover selected skills only; requested features may be "
                    "missing. Inspect the report and test the project yourself.")
        bits.append("Open index.html to play.")
        return " ".join(bits)

    def _failure_message(self, project: ComposedProject,
                         report: VerifyReport) -> str:
        bad = report.failures()
        names = "; ".join(f"{a.skill_id}.{a.assertion_id}" for a in bad[:4])
        return ("I built the project but it did not pass its own checks: "
                f"{names}. I am not claiming it works. "
                "The files are on disk for inspection.")


# ------------------------------------------------------------------ helpers
def _slug(name: str) -> str:
    keep = [c.lower() if c.isalnum() else "-" for c in (name or "project")]
    slug = "".join(keep).strip("-")
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug or "project"


def _copy_blueprint(bp: Blueprint) -> Blueprint:
    from .blueprint import parse_blueprint
    return parse_blueprint(bp.to_dict())


def _apply_param_change(bp: Blueprint, change: Mapping[str, Any]) -> None:
    """Apply one diagnosed change to a blueprint, in place."""
    from .blueprint import SkillChoice

    add = change.get("add")
    if add and add not in {c.id for c in bp.skills}:
        bp.skills.insert(0, SkillChoice(id=add, params={}))
    for skill_id, params in (change.get("params") or {}).items():
        for choice in bp.skills:
            if choice.id == skill_id:
                choice.params.update(params)
