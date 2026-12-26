"""Inspect explicit manifest selections without executing generated code.

Contracts are declarations. A passing static composition check is not evidence
that the user's game requirements were satisfied or browser-tested.
"""
from __future__ import annotations

import re
from typing import Any, Sequence

from ..skills.composer import Composer, ComposeError, RUNTIME_SKILL
from ..skills.registry import SkillRegistry
from ..skills.schema import SkillError

_COMMAND = re.compile(r'^\s*(?:please\s+)?(?:check|verify)\s+(?:skill\s+)?contracts(?:\s+for)?(?:\s+(.+?))?\s*[.!?]*\s*$', re.I)
_ID = re.compile(r'^[a-z][a-z0-9_]{0,79}$')


def parse_contract_command(message: str) -> list[str] | None:
    match = _COMMAND.fullmatch(message or '')
    if not match:
        return None
    body = (match.group(1) or '').rstrip(' .!?')
    return [p for p in re.split(r'[\s,]+', body.lower()) if p and p != 'and']


def suggest_dependencies(registry: SkillRegistry, ids: Sequence[str]) -> dict[str, Any]:
    """Suggest uniquely declared providers; never add them to the user's plan.

    This follows manifest slots only, does not resolve user intent, and does not
    check whether the resulting selection is conflict-free or correct at runtime.
    Ambiguous or absent providers are reported without guessing.
    """
    selected = list(ids)
    suggested: list[dict[str, str]] = []
    if any(s not in registry for s in selected) or RUNTIME_SKILL not in registry:
        return {'suggested': [], 'unresolved': [], 'status': 'unavailable'}
    proposed = set(selected)
    proposed.add(RUNTIME_SKILL)
    while True:
        provided = {slot for sid in proposed for slot in registry.get(sid).provides}
        additions = []
        for sid in sorted(proposed):
            for slot in registry.get(sid).requires:
                if slot in provided:
                    continue
                providers = registry.providers_of(slot)
                if len(providers) == 1 and providers[0] not in proposed:
                    additions.append((providers[0], slot, sid))
        if not additions:
            break
        for provider, slot, consumer in additions:
            if provider not in proposed:
                proposed.add(provider)
                suggested.append({'id': provider, 'provides': slot, 'needed_by': consumer})
        if len(proposed) > len(registry):
            break
    provided = {slot for sid in proposed for slot in registry.get(sid).provides}
    unresolved = []
    for sid in sorted(proposed):
        for slot in registry.get(sid).requires:
            if slot not in provided:
                unresolved.append({'skill': sid, 'slot': slot,
                                   'registered_providers': registry.providers_of(slot)})
    return {'suggested': suggested, 'unresolved': unresolved,
            'status': 'suggestions_only'}


def inspect_contracts(registry: SkillRegistry, ids: Sequence[str]) -> dict[str, Any]:
    """Check explicitly chosen skills; do not select, execute or build a game."""
    ids = list(ids)
    result: dict[str, Any] = {
        'selected': ids, 'status': 'invalid', 'checks': [], 'skills': [],
        'provided_slots': {}, 'missing_slots': [], 'errors': [], 'dependency_suggestions': None,
        'execution': 'not_run', 'game_requirements_verified': False,
        'warning': ('Manifest slots and static composition are not functional tests, '
                    'do not establish that the skills work together in a browser, '
                    'and do not prove a game design is supported.'),
    }
    if not ids:
        result['errors'].append('No skills selected.')
        return result
    if len(ids) > 30 or any(not isinstance(s, str) or not _ID.fullmatch(s) for s in ids):
        result['errors'].append('Use at most 30 valid manifest skill IDs.')
        return result
    if len(set(ids)) != len(ids):
        result['errors'].append('A skill was selected more than once.')
        return result
    if RUNTIME_SKILL in ids:
        result['errors'].append('The runtime is injected automatically; do not select it.')
        return result
    unknown = [s for s in ids if s not in registry]
    if unknown:
        result['errors'].append('Unknown manifest skill IDs: ' + ', '.join(unknown))
        return result
    if RUNTIME_SKILL not in registry:
        result['errors'].append('The manifest runtime is unavailable.')
        return result
    result['dependency_suggestions'] = suggest_dependencies(registry, ids)
    skills = [registry.get(s) for s in ids]
    provided: dict[str, list[str]] = {}
    for skill in [registry.get(RUNTIME_SKILL), *skills]:
        for slot in skill.provides:
            provided.setdefault(slot, []).append(skill.id)
    result['provided_slots'] = {k: sorted(v) for k, v in sorted(provided.items())}
    for skill in skills:
        result['skills'].append({'id': skill.id, 'name': skill.name,
                                 'description': skill.description,
                                 'requires': list(skill.requires),
                                 'provides': list(skill.provides),
                                 'conflicts': list(skill.conflicts),
                                 'declared_assertions': len(skill.assertions)})
        for slot in skill.requires:
            if slot not in provided:
                result['missing_slots'].append({'skill': skill.id, 'slot': slot,
                                                'registered_providers': registry.providers_of(slot)})
    try:
        # Composer reads manifest source and renders to memory; it never runs JS
        # or writes artifacts. It enforces parameters, slots, conflicts and order.
        project = Composer(registry).compose([(sid, {}) for sid in ids])
    except (ComposeError, SkillError, OSError, ValueError) as exc:
        result['errors'].append(str(exc))
        return result
    result['status'] = 'static_check_passed'
    result['checks'] = ['manifest IDs', 'default parameters', 'declared slots',
                        'declared conflicts', 'ordering among selected skills', 'source rendering']
    result['order'] = list(project.order)
    return result


def render_contracts(report: dict[str, Any]) -> str:
    selected = ', '.join(report['selected']) or '(none)'
    lines = [f"Manifest contract check: {selected}"]
    for skill in report['skills']:
        lines.append(f"- {skill['id']}: provides {', '.join(skill['provides']) or 'no declared slots'}; "
                     f"requires {', '.join(skill['requires']) or 'none'}; "
                     f"{skill['declared_assertions']} declared checks (not run).")
    for missing in report['missing_slots']:
        providers = ', '.join(missing['registered_providers']) or 'none in the manifest registry'
        lines.append(f"- {missing['skill']} needs {missing['slot']}; registered providers: {providers}.")
    suggestions = report.get('dependency_suggestions') or {}
    for suggestion in suggestions.get('suggested', []):
        lines.append(f"- Possible dependency (not added): {suggestion['id']} provides {suggestion['provides']} for {suggestion['needed_by']}.")
    for error in report['errors']:
        lines.append('- ' + error)
    if report['status'] == 'static_check_passed':
        lines.append('The declared slots, conflicts, selected-skill ordering and source rendering pass a static check.')
    if not report['selected']:
        lines.append('Example: check skill contracts create_player keyboard_controls simple_movement')
    lines.append(report['warning'])
    return '\n'.join(lines)
