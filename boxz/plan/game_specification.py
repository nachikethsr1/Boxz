"""Reviewable design snapshots and conservative, non-executing skill discovery.

A matching word is not a supported feature. No part of this module enables a
build or executes library content. All requirements remain source statements,
and the older language engine's proposed relationships stay unverified.
"""
from __future__ import annotations

from pathlib import Path
import re
from typing import Any, Mapping

from ..skills.registry import SkillRegistry
from ..skills.text_registry import LIBRARIES_DIR, TextRegistry

_STOP = frozenset('''a an the and or but if then than that this these those it its i me my we our you your he she they them their is are was were be been being do does did doing have has had will would can could should may might make makes made making get gets got let lets just also very so too of to in on at for with without from by as about into over under again more some any no not now what which who when where why how each every zero one two three four five six seven eight nine ten number numbers array object objects string strings boolean function functions value values type types game games player'''.split())


def _words(text: str) -> set[str]:
    out = set()
    for word in re.findall(r'[a-z0-9]+', (text or '').lower()):
        if word in _STOP or len(word) < 3 or word.isdigit():
            continue
        if len(word) > 5 and word.endswith('ies'):
            word = word[:-3] + 'y'
        elif len(word) > 6 and word.endswith('ing'):
            word = word[:-3]
        elif len(word) > 5 and word.endswith('s') and not word.endswith('ss'):
            word = word[:-1]
        out.add(word)
    return out


def make_specification(notebook: Mapping[str, Any]) -> dict:
    """Convert the notebook into traceable review items, not invented facts."""
    requirements = []
    relationships = []
    for note in notebook.get('notes', []):
        if note.get('withdrawn'):
            continue
        revision = note.get('revision')
        source_text = note.get('text', '')
        for action in note.get('relation_suggestions', []):
            subject = str(action.get('subject_surface') or '').strip()
            target = str(action.get('target_surface') or '').strip()
            # Keep only surface words actually present in this statement. The
            # relation itself is still the fallible language engine's guess.
            if (not subject or not target or subject.casefold() == target.casefold()
                    or not all(re.search(r'(?<!\w)' + re.escape(word) + r'(?!\w)', source_text, re.I)
                               for word in (subject, target))):
                continue
            relationships.append({'subject': subject, 'action': action.get('action', ''),
                                  'target': target, 'relation': action.get('relationship', ''),
                                  'negated': bool(action.get('negated')), 'source_note': f'note-{revision}',
                                  'source_text': source_text, 'status': 'unverified'})
        # A note often contains several sentences with different mechanics.
        # Splitting is only a navigation aid: keep the full source alongside
        # every item, and never claim each sentence is one complete requirement.
        sentences = [part.strip() for part in re.split(r'(?<=[.!?])\s+', source_text) if part.strip()]
        for index, sentence in enumerate(sentences, 1):
            requirements.append({
                'id': f'note-{revision}-{index}', 'text': sentence,
                'source_note': f'note-{revision}', 'source_text': source_text,
                'turn': note.get('turn'), 'revision': revision,
                'status': note.get('status', 'stated'),
                'mentions': list(note.get('mentions', [])),
                'relation_suggestions': list(note.get('relation_suggestions', [])),
                'relations_status': 'unverified',
            })
    revision = notebook.get('revision', 0)
    confirmed = notebook.get('confirmed_revision')
    return {'version': 1, 'revision': revision,
            'requirements': requirements, 'suggested_relationships': relationships,
            'note_history': [dict(n) for n in notebook.get('notes', []) if n.get('withdrawn')],
            'current_attributes': [dict(a) for a in notebook.get('attributes', []) if a.get('current')],
            'history': [dict(a) for a in notebook.get('attributes', []) if not a.get('current')],
            'notes_confirmed': bool(requirements and confirmed == revision),
            'interpretation_verified': False,
            'ready_to_build': False,
            'limitations': ['Source sentences may contain multiple requirements or revisions.',
                            'Candidates and relationships are not verified.',
                            'Confirming the notes does not validate skill coverage.']}


def _catalog(registry: SkillRegistry) -> tuple[list[dict], list[str]]:
    """Read metadata and hash-pinned fixed-plan coverage, never run snippets."""
    errors = []
    try:
        from ..skills.coverage import report
        coverage = report()
        if coverage.get('unavailable_plans'):
            errors.append('Some fixed-plan pins failed verification')
        if coverage.get('new_edition_issues'):
            errors.append('Some text skill registry or pin checks reported issues')
    except (OSError, ValueError, KeyError) as exc:
        coverage = None
        errors.append(f'Fixed-plan coverage unavailable: {type(exc).__name__}')
    default = TextRegistry.load()
    entries = []
    for skill in registry.all():
        entries.append({'id': skill.id, 'name': skill.name, 'source': 'manifest',
                        'description': skill.description, 'plans': [],
                        'requires': list(skill.requires), 'provides': list(skill.provides),
                        'declared_assertions': len(skill.assertions),
                        'classification': 'registered_manifest',
                        '_words': _words(' '.join((skill.id.replace('_', ' '), skill.name, skill.description)))})
    from ..skills.text_registry import DEFAULT_LIBRARIES
    from ..skills.coverage import NEW_EDITION_LIBRARIES
    paths = sorted(LIBRARIES_DIR.glob('*.txt'))
    expected = {p.name for p in DEFAULT_LIBRARIES} | set(NEW_EDITION_LIBRARIES)
    missing = expected - {p.name for p in paths}
    if missing:
        errors.append('Expected text libraries missing: ' + ', '.join(sorted(missing)))
    for path in paths:
        source = TextRegistry.load([path])
        if any('cannot read library' in issue.get('message', '') for issue in source.issues):
            errors.append(f'Could not read {path.name}')
        for skill in source.skills.values():
            fields = skill.fields
            plans = []
            if coverage:
                plans = coverage.get('new_edition_connected', {}).get(f'{path.name}::{skill.id}', [])
                original = default.skills.get(skill.id)
                if not plans and original and Path(original.source) == path:
                    plans = coverage.get('connected', {}).get(skill.id, [])
            description = fields.get('PURPOSE', '')
            entries.append({'id': skill.id, 'name': fields.get('NAME', skill.id),
                            'source': path.name, 'line': skill.line,
                            'description': description, 'plans': list(plans),
                            'dependencies': list(skill.dependencies),
                            'classification': 'fixed_plan_pin' if plans else 'text_library_candidate',
                            '_words': _words(' '.join((skill.id.replace('_', ' '), fields.get('NAME', ''), description, fields.get('INPUTS', ''), fields.get('OUTPUTS', ''))))})
    if not LIBRARIES_DIR.is_dir():
        errors.append('Text skill library directory unavailable')
    return entries, errors


def assess_skills(spec: Mapping[str, Any], registry: SkillRegistry) -> dict:
    """Find word-overlap leads per note, never prove a capability by lookup."""
    catalog, errors = _catalog(registry)
    items = []
    for req in spec.get('requirements', []):
        query = _words(req.get('text', ''))
        scored = []
        for entry in catalog:
            hits = sorted(query & entry['_words'])
            # Two words, not a single ubiquitous word, are required; this
            # deliberately trades recall for fewer misleading suggestions.
            if len(hits) < 2:
                continue
            item = {k: v for k, v in entry.items() if not k.startswith('_')}
            item['matched_words'] = hits
            scored.append((len(hits), item))
        scored.sort(key=lambda pair: (-pair[0], pair[1]['source'], pair[1]['id']))
        items.append({'requirement_id': req.get('id'), 'text': req.get('text', ''),
                      'status': 'unverified', 'candidate_count': len(scored),
                      'candidates': [item for _, item in scored[:4]]})
    return {'requirements': items, 'catalog_errors': errors,
            'complete_plan_verified': False,
            'warning': ('Lexical matches are leads, not verified implementations. '
                        'No match does not prove a skill is absent; pinned skills only prove use in their named fixed plans.')}


def render_spec(spec: Mapping[str, Any]) -> str:
    if not spec.get('requirements'):
        return 'I have no game-design notes to review yet. Describe your idea first.'
    lines = [f"Game-design review (revision {spec['revision']}):"]
    seen = set()
    for item in spec['requirements']:
        if item['source_note'] in seen:
            continue
        seen.add(item['source_note'])
        prefix = 'Possible idea' if item['status'] == 'idea' else 'Your words'
        lines.append(f"- {item['source_note']} — {prefix}: {item['source_text']}")
    if spec.get('suggested_relationships'):
        lines.append('Possible relationships (please check; these are guesses):')
        for relation in spec['suggested_relationships']:
            verb = relation.get('relation') or relation.get('action') or 'relates to'
            negative = 'not ' if relation.get('negated') else ''
            lines.append(f"- {relation['subject']} → {negative}{verb} → {relation['target']}")
    for attr in spec.get('current_attributes', []):
        if attr.get('key') == 'bullet_damage':
            lines.append(f"- Latest recognized bullet damage: {attr['value']} (older notes may contain previous values).")
    lines.append('These are your source notes, not a verified interpretation. Please correct anything wrong; use “confirm game specification” after reviewing.')
    return '\n'.join(lines)


def render_assessment(assessment: Mapping[str, Any]) -> str:
    lines = ['Possible related skills (not verified for this game):']
    for item in assessment.get('requirements', []):
        names = [f"{c['name']} ({c['source']} · {c['id']})" for c in item['candidates'][:4]]
        lines.append(f"- {item['text']}\n  " + ('Candidates: ' + '; '.join(names) if names else 'No close metadata match found.'))
    if assessment.get('catalog_errors'):
        lines.append('Some skill catalog checks were unavailable; this list may be incomplete.')
    lines.append('These are word-overlap leads only. I cannot yet verify the complete design or say that unmatched skills are missing; I will not build a substitute.')
    lines.append('For manifest IDs, you can use “check skill contracts” followed by the IDs. Text-library entries are not supported by that check.')
    return '\n'.join(lines)


def review_command(message: str) -> str:
    """Recognize explicit notebook commands, never a build or ordinary question."""
    text = re.sub(r'\s+', ' ', (message or '').strip().lower()).strip(' .!?')
    text = re.sub(r'^(?:please |bro[, ]+|can you |could you )+', '', text)
    if re.fullmatch(r'(?:show|review) (?:my |the )?(?:game )?(?:design |note )?history', text):
        return 'history'
    if re.fullmatch(r'(?:show|review|summarize|summarise) (?:my |the )?(?:game )?(?:specification|spec|design|design notes)', text):
        return 'show'
    if re.fullmatch(r'(?:confirm|approve) (?:my |the )?(?:game )?(?:specification|spec|design|design notes)', text):
        return 'confirm'
    if re.fullmatch(r'(?:check|review|show) (?:my |the )?(?:game )?(?:skills|skill coverage|skill candidates)', text):
        return 'skills'
    return ''
