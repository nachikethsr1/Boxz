#!/usr/bin/env python3
"""Check the uploaded definition files; report ambiguous aliases, not resolve them."""
from collections import defaultdict
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
FILES = tuple(ROOT / f'{level} Definition.txt' for level in ('Basic', 'Medium', 'Advanced'))
FIELDS = ('NAME', 'ALIASES', 'GAME_CONTEXT', 'MEANING', 'VISUAL', 'BEHAVIOR',
          'RELATIONSHIPS', 'NEEDS_TO_WORK', 'ASK_IF_UNCLEAR')
ID = re.compile(r'^[a-z][a-z0-9_]*$')


def check(paths=FILES):
    errors, ids, aliases, counts = [], {}, defaultdict(list), {}
    for path in paths:
        path = Path(path)
        try:
            lines = path.read_text(encoding='utf-8').splitlines()
        except (OSError, UnicodeError) as exc:
            errors.append(f'{path.name}: {exc}')
            continue
        current, fields, start, count = None, {}, 0, 0
        for number, line in enumerate(lines, 1):
            where = f'{path.name}:{number}'
            if line.startswith('=== DEFINITION:'):
                if current is not None:
                    errors.append(f'{where}: nested definition (previous at line {start})')
                current, fields, start = line.partition(':')[2].strip(), {}, number
                if not ID.fullmatch(current):
                    errors.append(f'{where}: invalid ID {current!r}')
                if current in ids:
                    errors.append(f'{where}: duplicate ID {current!r}; first at {ids[current]}')
                else:
                    ids[current] = where
            elif line == '=== END DEFINITION':
                if current is None:
                    errors.append(f'{where}: unexpected end marker')
                    continue
                count += 1
                for field in FIELDS:
                    if not fields.get(field, '').strip():
                        errors.append(f'{path.name}:{start}: {current}: missing or empty {field}')
                for alias in fields.get('ALIASES', '').split('|'):
                    alias = alias.strip().casefold()
                    if alias and (current, f'{path.name}:{start}') not in aliases[alias]:
                        aliases[alias].append((current, f'{path.name}:{start}'))
                current = None
            elif current is not None and line.strip():
                match = re.fullmatch(r'([A-Z_]+):\s*(.*)', line)
                if not match or match.group(1) not in FIELDS:
                    errors.append(f'{where}: unexpected content or field')
                elif match.group(1) in fields:
                    errors.append(f'{where}: duplicate field {match.group(1)}')
                else:
                    fields[match.group(1)] = match.group(2)
            elif current is None and line.strip():
                errors.append(f'{where}: content outside definition')
        if current is not None:
            errors.append(f'{path.name}:{start}: missing end marker for {current}')
        counts[path.name] = count
    collisions = {alias: refs for alias, refs in sorted(aliases.items())
                  if len({ident for ident, _ in refs}) > 1}
    return counts, errors, collisions


def main():
    counts, errors, collisions = check()
    for name, count in counts.items():
        print(f'{name}: {count} definitions')
    for error in errors:
        print(f'ERROR: {error}', file=sys.stderr)
    print(f'{len(collisions)} shared aliases (review in context; not errors):')
    for alias, refs in collisions.items():
        print(f'  {alias}: ' + ', '.join(f'{ident} ({where})' for ident, where in refs))
    return bool(errors)


if __name__ == '__main__':
    sys.exit(main())
