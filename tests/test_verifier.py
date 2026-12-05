"""The verifier: syntax, real behaviour, and an honest account of the limits.

These tests exercise the harness for real (node + jsdom).  If the harness is
absent they skip — they never pretend a project was checked when it was not.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from boxz.skills import Composer, SkillRegistry
from boxz.skills.verify import HARNESS_LIMITS, ProjectVerifier, VerifyReport

SKILLS = Path("data/skills")


@pytest.fixture(scope="module")
def reg():
    return SkillRegistry.from_directory(SKILLS)


@pytest.fixture(scope="module")
def verifier(reg):
    return ProjectVerifier(reg)


@pytest.fixture(scope="module")
def has_harness(verifier):
    if not verifier.harness_available():
        pytest.skip("node/jsdom not installed")


def _platformer(reg):
    return Composer(reg).compose([
        ("ui_overlay", {}), ("create_player", {}), ("simple_movement", {}),
        ("keyboard_controls", {}), ("gravity_jump", {}),
        ("platform_collide", {}), ("enemy_patrol", {}),
        ("health_system", {}), ("win_condition", {}), ("hud_score", {}),
    ])


# ---------------------------------------------------------------- reporting
def test_limits_are_declared_not_implied():
    assert HARNESS_LIMITS["canvas_2d"] is False
    assert HARNESS_LIMITS["layout_geometry"] is False
    assert HARNESS_LIMITS["dom_events"] is True


def test_syntax_is_checked_per_file(verifier, reg, has_harness):
    report = verifier.verify(_platformer(reg))
    assert set(report.syntax) == {"game.js", "style.css", "index.html"}
    assert all(v in ("pass", "skipped") for v in report.syntax.values())


def test_behaviour_actually_runs(verifier, reg, has_harness):
    report = verifier.verify(_platformer(reg))
    assert report.harness == "ok"
    assert report.passed > 15, report.summary()
    assert report.failed == 0, [a.to_dict() for a in report.failures()]


def test_a_browser_only_claim_is_never_reported_as_passing(verifier, reg, has_harness):
    """A tier=browser assertion must come back 'unverified', never 'pass'."""
    project = Composer(reg).compose([
        ("ui_overlay", {}), ("create_player", {}), ("simple_movement", {}),
        ("style_dark_arcade", {}),
    ])
    report = verifier.verify(project)
    tiers = {a.tier for a in report.assertions}
    assert "browser" in tiers, "the theme skill must carry a browser-tier claim"
    for a in report.assertions:
        if a.tier != "headless":
            assert a.status == "unverified", a.to_dict()


def test_missing_harness_degrades_to_unavailable(reg, tmp_path):
    """A verifier with no probe must say so, not pass everything."""
    v = ProjectVerifier(reg, probe_dir=str(tmp_path))
    assert not v.harness_available()
    report = v.verify(_platformer(reg))
    assert report.harness == "unavailable"
    assert report.harness_error
    assert report.passed == 0
    assert all(a.status == "unverified" for a in report.assertions)


def test_report_serialises_every_observation(verifier, reg, has_harness):
    d = verifier.verify(_platformer(reg)).to_dict()
    for key in ("syntax", "harness", "passed", "failed", "unverified",
                "assertions", "harness_limits", "ok", "summary"):
        assert key in d


# ------------------------------------------------------- failure detection
def test_a_broken_skill_fails_and_names_the_assertion(reg, has_harness):
    """Flip a parameter so the physics cannot work, and require a loud failure."""
    project = Composer(reg).compose([
        ("create_player", {}), ("simple_movement", {}),
        ("keyboard_controls", {}),
        ("gravity_jump", {"gravity": 200.0, "jump_power": 100.0}),
        ("platform_collide", {"platforms": "[]"}),
    ])
    js = project.javascript()
    # Break the collision test itself: nothing is ever detected as touching,
    # so the player falls straight through the world.
    marker = "a.y + a.h + SLOP > b.y"
    assert marker in js, "the overlap test should be in the composed source"
    broken = js.replace(marker, "false")
    project.files["game.js"].body = broken
    report = ProjectVerifier(reg).verify(project)
    assert report.failed >= 1
    assert not report.ok


def test_syntax_failure_is_reported_not_swallowed(reg, has_harness):
    project = Composer(reg).compose([("create_player", {}),
                                     ("simple_movement", {})])
    project.files["game.js"].body += "\nfunction broken( { \n"
    report = ProjectVerifier(reg).verify(project)
    assert report.syntax["game.js"] in ("fail", "failed")
    assert not report.ok


def test_empty_report_is_not_a_pass():
    r = VerifyReport()
    r.syntax = {"a": "pass"}
    assert r.ok                      # nothing to fail
    assert "unavailable" in r.summary()
