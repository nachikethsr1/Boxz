"""Inventory the draft text skill libraries without executing their contents.

Text snippets are untrusted and are *not* members of the executable manifest
registry.  Metadata, dependencies and examples are retained verbatim; no claim
of interface compatibility or successful validation is inferred from them.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Iterable

ROOT = Path(__file__).resolve().parents[2]
LIBRARIES_DIR = ROOT / 'skills' / 'libraries'
DEFAULT_LIBRARIES = tuple(LIBRARIES_DIR / name for name in (
    'skills_basic_medium.txt', 'skills_advanced.txt', 'skills_open_world.txt',
    'core_engine_and_math_skill_library.txt', '2d_rendering_and_vfx_skill_library.txt',
    'Physics and Collision 2D Skill Library.txt', 'Input Audio and UI Skill Library.txt',
    'Platformer 2D Skill Library.txt', 'Shooter and Arcade Skill Library.txt',
    'Racing and Sports 2D Skill Library.txt', 'Puzzle and Grid Games Skill Library.txt',
    'Strategy and Tower Defense Skill Library.txt', 'Game AI and Pathfinding Skill Library.txt',
    'Procedural Generation and Maps Skill Library (1).txt',
    'Architecture Testing and Optimization Skill Library.txt',
    'Visual Polish and Juice Skill Library.txt', '2D Lighting and Atmosphere Skill Library.txt',
    'UI Polish and Transitions Skill Library.txt', 'Large World and Performance Skill Library.txt',
    'Level and Content Authoring Skill Library.txt', 'Complex Entities and Systems Skill Library.txt'))
HEADER = re.compile(r'^=== SKILL:[ \t]*(.*?)[ \t]*$', re.M)
END = re.compile(r'^=== END SKILL[ \t]*$', re.M)
FIELD = re.compile(r'^(NAME|LEVEL|CATEGORY|PURPOSE|LANGUAGE|ENVIRONMENT|FILE|DEPENDS_ON|INPUTS|OUTPUTS|EXPLANATION|USAGE|CONFIGURATION|NOTES|LIMITATIONS|CONFLICTS_WITH|CODE|IMPLEMENTATION|EXAMPLE|VALIDATION|VERSION):[ \t]*(.*)$', re.M)
ID = re.compile(r'^[a-z][a-z0-9_]*$')
REQUIRED = ('NAME', 'PURPOSE', 'LANGUAGE', 'DEPENDS_ON', 'INPUTS', 'OUTPUTS')


@dataclass(frozen=True)
class TextSkill:
    id: str
    source: str
    line: int
    fields: dict[str, str]
    dependencies: tuple[str, ...]

    def to_dict(self, include_code: bool = False) -> dict:
        fields = dict(self.fields)
        if not include_code:
            fields.pop('CODE', None)
            fields.pop('IMPLEMENTATION', None)
        return {'id': self.id, 'source': self.source, 'line': self.line,
                'fields': fields, 'dependencies': list(self.dependencies),
                'execution_status': 'unreviewed'}


@dataclass
class TextRegistry:
    skills: dict[str, TextSkill] = field(default_factory=dict)
    issues: list[dict] = field(default_factory=list)
    sources: dict[str, int] = field(default_factory=dict)
    # Every colliding ID is unavailable, rather than silently picking one.
    duplicates: set[str] = field(default_factory=set)
    _seen: set[str] = field(default_factory=set, repr=False)

    @classmethod
    def load(cls, paths: Iterable[Path] = DEFAULT_LIBRARIES) -> 'TextRegistry':
        registry = cls()
        for path in paths:
            registry._load(Path(path))
        return registry

    def _issue(self, source: Path, line: int, message: str, skill: str = '') -> None:
        self.issues.append({'source': str(source), 'line': line, 'skill': skill,
                            'message': message})

    def _load(self, path: Path) -> None:
        try:
            text = path.read_text(encoding='utf-8')
        except (OSError, UnicodeError) as exc:
            self._issue(path, 0, f'cannot read library: {exc}')
            return
        headers = list(HEADER.finditer(text))
        ends = list(END.finditer(text))
        self.sources[str(path)] = len(headers)
        for end in ends:
            if not any(h.end() < end.start() < (headers[i+1].start() if i+1 < len(headers) else len(text))
                       for i, h in enumerate(headers)):
                self._issue(path, text.count('\n', 0, end.start()) + 1, 'orphan end marker')
        for i, header in enumerate(headers):
            sid = header.group(1).strip()
            line = text.count('\n', 0, header.start()) + 1
            stop = headers[i+1].start() if i+1 < len(headers) else len(text)
            matches = [e for e in ends if header.end() < e.start() < stop]
            if not ID.fullmatch(sid):
                self._issue(path, line, 'invalid skill ID', sid)
                continue
            if sid in self._seen:
                self.skills.pop(sid, None)
                self.duplicates.add(sid)
                self._issue(path, line, 'duplicate skill ID; all copies excluded', sid)
                continue
            self._seen.add(sid)
            if len(matches) != 1:
                self._issue(path, line, f'expected one end marker, found {len(matches)}', sid)
                continue
            body = text[header.end():matches[0].start()]
            fields: dict[str, str] = {}
            markers = list(FIELD.finditer(body))
            for n, marker in enumerate(markers):
                key = marker.group(1)
                if key in fields:
                    self._issue(path, line, f'duplicate field {key}', sid)
                    continue
                end = markers[n+1].start() if n+1 < len(markers) else len(body)
                fields[key] = (marker.group(2) + body[marker.end():end]).strip()
            for key in REQUIRED:
                if not fields.get(key):
                    self._issue(path, line, f'missing {key}', sid)
            if not (fields.get('CODE') or fields.get('IMPLEMENTATION')):
                self._issue(path, line, 'missing CODE/IMPLEMENTATION', sid)
            deptext = fields.get('DEPENDS_ON', '').strip()
            deps: list[str] = []
            if deptext and deptext.lower() != 'none':
                if deptext.startswith('-'):
                    for entry in deptext.splitlines():
                        m = re.fullmatch(r'\s*-\s*([a-z][a-z0-9_]*)(?:\s*\([^\n]*\))?\s*', entry)
                        if m:
                            deps.append(m.group(1))
                        elif entry.strip():
                            self._issue(path, line, f'unparsed dependency: {entry.strip()}', sid)
                else:
                    for entry in deptext.split(','):
                        entry = entry.strip()
                        if ID.fullmatch(entry):
                            deps.append(entry)
                        else:
                            self._issue(path, line, f'unparsed dependency: {entry}', sid)
            self.skills[sid] = TextSkill(sid, str(path), line, fields, tuple(deps))

    def get_skill(self, skill_id: str) -> TextSkill:
        return self.skills[skill_id]

    def get_all_skills(self) -> list[TextSkill]:
        return [self.skills[k] for k in sorted(self.skills)]

    def search_skills(self, query: str, limit: int = 20) -> list[TextSkill]:
        """Metadata keyword search; results are candidates, not proven matches."""
        terms = set(re.findall(r'[a-z0-9]+', query.lower()))
        scored = []
        for skill in self.skills.values():
            haystack = ' '.join([skill.id.replace('_', ' ')] + [skill.fields.get(k, '')
                                for k in ('NAME', 'PURPOSE', 'CATEGORY')]).lower()
            words = set(re.findall(r'[a-z0-9]+', haystack))
            score = len(terms & words)
            if score:
                scored.append((-score, skill.id, skill))
        return [s for _, _, s in sorted(scored)[:max(0, limit)]]

    def resolve_dependencies(self, selected: Iterable[str]) -> dict:
        order: list[str] = []
        errors: list[str] = []
        done: set[str] = set()
        visiting: list[str] = []
        def visit(sid: str) -> None:
            if sid in visiting:
                errors.append('cycle: ' + ' -> '.join(visiting[visiting.index(sid):] + [sid]))
                return
            if sid in done:
                return
            skill = self.skills.get(sid)
            if skill is None:
                errors.append(f'missing or duplicate skill: {sid}' +
                              (f' (required by {visiting[-1]})' if visiting else ''))
                return
            for issue in self.issues:
                if issue['skill'] == sid:
                    errors.append(f"{sid}: {issue['message']}")
            visiting.append(sid)
            for dep in skill.dependencies:
                visit(dep)
            visiting.pop()
            done.add(sid)
            order.append(sid)
        for sid in selected:
            visit(sid)
        for sid in order:
            skill = self.skills[sid]
            for conflict in re.findall(r'[a-z][a-z0-9_]*', skill.fields.get('CONFLICTS_WITH', '').lower()):
                if conflict in done:
                    errors.append(f'conflict: {sid} conflicts with {conflict}')
            lang = skill.fields.get('LANGUAGE', '').lower()
            for dep in skill.dependencies:
                other = self.skills.get(dep)
                if other:
                    other_lang = other.fields.get('LANGUAGE', '').lower()
                    if ('python' in lang and ('javascript' in other_lang or other_lang == 'js')) or (('javascript' in lang or lang == 'js') and 'python' in other_lang):
                        errors.append(f'language incompatibility: {sid} -> {dep}')
        return {'ok': not errors, 'order': order, 'errors': list(dict.fromkeys(errors)),
                'warning': 'Dependency names do not establish interface compatibility or safety.'}


def main(argv: list[str] | None = None) -> int:
    """Inspect the draft libraries, or resolve an explicitly chosen skill."""
    import argparse
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--library', action='append', type=Path,
                        help='library path; may be repeated (defaults to the configured text libraries)')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('inventory')
    search = sub.add_parser('search')
    search.add_argument('query')
    show = sub.add_parser('show')
    show.add_argument('skill_id')
    resolve = sub.add_parser('resolve')
    resolve.add_argument('skill_ids', nargs='+')
    args = parser.parse_args(argv)
    registry = TextRegistry.load(args.library or DEFAULT_LIBRARIES)
    if args.command == 'inventory':
        result = {'count': len(registry.skills), 'sources': registry.sources,
                  'issues': registry.issues, 'duplicate_ids': sorted(registry.duplicates),
                  'status': 'draft metadata only; no skills executed or verified'}
    elif args.command == 'search':
        result = {'candidates': [s.to_dict() for s in registry.search_skills(args.query)],
                  'warning': 'Keyword matches are candidates, not verified task routing.'}
    elif args.command == 'show':
        skill = registry.skills.get(args.skill_id)
        result = skill.to_dict(include_code=True) if skill else {'error': 'unknown or duplicate skill'}
    else:
        result = registry.resolve_dependencies(args.skill_ids)
    print(json.dumps(result, indent=2))
    if args.command == 'inventory':
        return 1 if registry.issues else 0
    if args.command == 'resolve':
        return 0 if result['ok'] else 1
    return 1 if 'error' in result else 0


if __name__ == '__main__':
    raise SystemExit(main())
