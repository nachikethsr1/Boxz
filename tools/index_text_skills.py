#!/usr/bin/env python3
"""Build non-executable, source-qualified level indexes for text skill libraries."""
from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path
import sys
from urllib.parse import quote

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from boxz.skills.text_registry import LIBRARIES_DIR, TextRegistry

INDEX_ROOT = REPO / 'skills'
CATEGORIES = {
    'basic': ('Basic', 'Skills marked BASIC in their source.'),
    'medium': ('Medium', 'Skills marked INTERMEDIATE or MEDIUM in their source.'),
    'advanced': ('Advanced', 'Skills marked ADVANCED or ULTRA in their source.'),
    'unclassified': ('Unclassified', 'Skills with no recognized level in their source; no level has been guessed.'),
}
LEVEL_MAP = {'BASIC': 'basic', 'INTERMEDIATE': 'medium', 'MEDIUM': 'medium',
             'ADVANCED': 'advanced', 'ULTRA': 'advanced'}


def inventory():
    """Inspect each source separately so cross-library duplicate IDs stay visible."""
    groups = defaultdict(list)
    for source in sorted(LIBRARIES_DIR.glob('*.txt'), key=lambda p: p.name.casefold()):
        registry = TextRegistry.load([source])
        if registry.issues or registry.duplicates:
            raise ValueError(f'{source.name}: source has registry issues: {registry.issues}')
        for skill in registry.get_all_skills():
            level = skill.fields.get('LEVEL', '').strip().upper()
            group = LEVEL_MAP.get(level, 'unclassified')
            groups[group].append((source.name, skill.line, skill.id, skill.fields.get('NAME', ''), level))
    return {group: sorted(groups[group], key=lambda item: (item[0].casefold(), item[1]))
            for group in CATEGORIES}


def render_indexes():
    indexes = {}
    for group, rows in inventory().items():
        title, description = CATEGORIES[group]
        lines = [f'# {title} skills', '', description, '',
                 f'{len(rows)} source-qualified entries. These are navigation indexes, not executable copies.',
                 'Levels are source labels, not independent assessments of difficulty or safety.', '',
                 'Regenerate with `python tools/index_text_skills.py`.', '']
        previous = None
        for filename, line, sid, name, level in rows:
            if filename != previous:
                if previous is not None:
                    lines.append('')
                lines.extend((f'## {filename}', ''))
                previous = filename
            path = quote('../libraries/' + filename, safe='/')
            display = ' '.join(name.split()).replace('|', '\\|')
            suffix = f' — {display}' if display else ''
            if group == 'advanced' and level == 'ULTRA':
                suffix += ' (ULTRA)'
            if group == 'unclassified' and level:
                suffix += f' (source level: {level})'
            lines.append(f'- [`{sid}`]({path}#L{line}){suffix}')
        indexes[INDEX_ROOT / group / 'README.md'] = '\n'.join(lines) + '\n'
    return indexes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='fail if the committed indexes are out of date')
    args = parser.parse_args()
    for path, content in render_indexes().items():
        if args.check:
            if not path.exists() or path.read_text(encoding='utf-8') != content:
                print(f'Out of date: {path.relative_to(REPO)}', file=sys.stderr)
                return 1
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding='utf-8')
            print(f'Updated {path.relative_to(REPO)}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
