"""Reusable capabilities: the schema, the registry, and the composer.

The three are deliberately separate:

``schema``    what a skill *is* (a contract, not a snippet)
``registry``  what Boxz *can do* (answerable without running any JavaScript)
``composer``  how skills become one project (slots, order, one loop)
"""

from .schema import Assertion, ParamSpec, Skill, SkillError, load_manifest
from .registry import SkillRegistry, DEFAULT_SKILLS_ROOT
from .composer import ComposedProject, Composer, ComposeError

__all__ = [
    "Assertion", "ParamSpec", "Skill", "SkillError", "load_manifest",
    "SkillRegistry", "DEFAULT_SKILLS_ROOT",
    "ComposedProject", "Composer", "ComposeError",
]
