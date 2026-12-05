"""Skill schema and registry: the contract, and what it refuses."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from boxz.skills import SkillRegistry, SkillError, load_manifest
from boxz.skills.schema import Assertion, ParamSpec, Skill

SKILLS = Path("data/skills")


# ------------------------------------------------------------------ params
def test_int_param_rejects_wrong_type():
    p = ParamSpec(name="speed", type="int")
    with pytest.raises(SkillError):
        p.coerce("fast")


def test_int_param_rejects_bool():
    """True is an int in Python; accepting it would be a silent bug."""
    p = ParamSpec(name="speed", type="int")
    with pytest.raises(SkillError):
        p.coerce(True)


def test_param_bounds_are_enforced_with_the_value_in_the_message():
    p = ParamSpec(name="gravity", type="float", minimum=1.0, maximum=10.0)
    with pytest.raises(SkillError) as exc:
        p.coerce(0.5)
    assert "below the minimum" in str(exc.value)
    assert p.coerce(5) == 5.0


def test_colour_param_requires_hex():
    p = ParamSpec(name="color", type="color")
    assert p.coerce("#4DA3FF") == "#4da3ff"
    for bad in ("blue", "#12", "rgb(1,2,3)"):
        with pytest.raises(SkillError):
            p.coerce(bad)


def test_enum_param_requires_a_declared_choice():
    p = ParamSpec(name="mode", type="enum", choices=("a", "b"))
    with pytest.raises(SkillError):
        p.coerce("c")


def test_unknown_param_type_is_rejected_at_construction():
    with pytest.raises(SkillError):
        ParamSpec(name="x", type="datetime")


# ------------------------------------------------------------------- skill
def test_skill_must_provide_something():
    with pytest.raises(SkillError):
        Skill(id="noop", name="n", category="c", provides=[])


def test_skill_rejects_malformed_slot_names():
    with pytest.raises(SkillError):
        Skill(id="demo_x", name="n", category="c", provides=["player"])


def test_skill_rejects_duplicate_param_names():
    with pytest.raises(SkillError):
        Skill(id="demo_x", name="n", category="c", provides=["a:b"],
              params=[ParamSpec(name="p", type="int"),
                      ParamSpec(name="p", type="int")])


def test_resolve_params_rejects_unknown_names():
    s = Skill(id="demo_x", name="n", category="c", provides=["a:b"],
              params=[ParamSpec(name="speed", type="int", default=1)])
    with pytest.raises(SkillError) as exc:
        s.resolve_params({"sped": 3})
    assert "no parameter" in str(exc.value)


def test_resolve_params_merges_defaults():
    s = Skill(id="demo_x", name="n", category="c", provides=["a:b"],
              params=[ParamSpec(name="speed", type="int", default=100),
                      ParamSpec(name="on", type="bool", default=True)])
    assert s.resolve_params({"speed": 300}) == {"speed": 300, "on": True}


def test_assertion_tier_is_validated():
    with pytest.raises(SkillError):
        Assertion(id="a", expr="true", tier="magic")


# ---------------------------------------------------------------- registry
def test_registry_loads_the_real_library():
    reg = SkillRegistry.from_directory(SKILLS)
    assert len(reg) >= 15
    assert "_runtime" in reg


def test_registry_get_names_the_alternatives():
    reg = SkillRegistry.from_directory(SKILLS)
    with pytest.raises(SkillError) as exc:
        reg.get("does_not_exist")
    assert "create_player" in str(exc.value)


def test_every_skill_source_parses_as_a_manifest():
    for manifest in sorted(SKILLS.glob("*/skill.json")):
        skill = load_manifest(manifest)
        assert skill.id == manifest.parent.name or skill.id.startswith("_")


def test_every_plannable_skill_declares_assertions():
    """A capability nobody can check is not a capability.

    The runtime is exempt: it is injected by the composer, never selected by a
    plan, and it is exercised by every other skill's assertions.
    """
    reg = SkillRegistry.from_directory(SKILLS)
    for skill in reg.all():
        if skill.id.startswith("_"):
            continue
        assert skill.assertions, f"{skill.id} has no acceptance assertions"


def test_every_declared_source_file_exists():
    reg = SkillRegistry.from_directory(SKILLS)
    for skill in reg.all():
        files = skill.source()            # raises if a file is missing
        assert files, f"{skill.id} declares no files"


def test_placeholder_inside_quotes_is_rejected_at_load():
    """The composer emits a quoted literal; double quoting is a syntax error."""
    reg = SkillRegistry.from_directory(SKILLS)
    for skill in reg.all():
        for path, language, body in skill.source():
            if language == "javascript":
                import re
                assert not re.search(r'"(?:__[a-z][a-z0-9_]*__)"', body), \
                    f"{skill.id}/{path} quotes a placeholder"


def test_providers_of_reports_who_owns_a_slot():
    reg = SkillRegistry.from_directory(SKILLS)
    assert "create_player" in reg.providers_of("object:player")
    assert reg.can_satisfy("runtime:loop")


def test_missing_slots_are_reported():
    reg = SkillRegistry.from_directory(SKILLS)
    assert reg.missing_slots(["object:player", "object:dragon"]) == ["object:dragon"]


def test_catalogue_is_one_line_per_skill():
    reg = SkillRegistry.from_directory(SKILLS)
    lines = reg.catalogue().splitlines()
    assert len(lines) == len(reg)
    assert all(": " in ln for ln in lines)


def test_duplicate_skill_ids_are_refused(tmp_path):
    for name in ("a", "b"):
        d = tmp_path / name
        d.mkdir()
        (d / "skill.json").write_text(json.dumps(
            {"id": "same", "provides": ["x:y"], "files": []}))
    with pytest.raises(SkillError):
        SkillRegistry.from_directory(tmp_path)
