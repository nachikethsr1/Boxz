"""Definition-backed candidate lookup and a bounded defense-goal interpreter.

Candidates are evidence, not a dependency graph, executable instructions, or
proof of general natural-language understanding. Ambiguous aliases stay plural.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
FILES = tuple(ROOT / f'{level} Definition.txt' for level in ('Basic', 'Medium', 'Advanced'))


@dataclass(frozen=True)
class Definition:
    id: str
    name: str
    aliases: tuple[str, ...]
    meaning: str
    context: str
    source: str
    line: int


def normalize(text: str) -> str:
    text = text.casefold().replace('’', "'")
    text = re.sub(r"(?<=\w)'s\b", 's', text)
    text = re.sub(r"(?<=s)'(?=\W|$)", '', text)
    return ' '.join(re.findall(r'[^\W_]+', text, re.UNICODE))


@lru_cache(maxsize=1)
def load_definitions() -> tuple[Definition, ...]:
    result = []
    ids = set()
    for path in FILES:
        current, fields, start = None, {}, 0
        for line_no, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
            if line.startswith('=== DEFINITION: '):
                if current is not None:
                    raise ValueError(f'{path.name}:{line_no}: nested definition')
                current, fields, start = line.split(':', 1)[1].strip(), {}, line_no
            elif line == '=== END DEFINITION':
                if current is None or current in ids or not all(fields.get(k) for k in ('NAME', 'ALIASES', 'MEANING', 'GAME_CONTEXT')):
                    raise ValueError(f'{path.name}:{line_no}: invalid definition')
                ids.add(current)
                result.append(Definition(current, fields['NAME'], tuple(a.strip() for a in fields['ALIASES'].split('|') if a.strip()), fields['MEANING'], fields['GAME_CONTEXT'], path.name, start))
                current = None
            elif current is not None and ':' in line:
                key, value = line.split(':', 1)
                if key in fields:
                    raise ValueError(f'{path.name}:{line_no}: duplicate field')
                fields[key] = value.strip()
        if current is not None:
            raise ValueError(f'{path.name}:{start}: missing end marker')
    return tuple(result)


@lru_cache(maxsize=1)
def _phrase_index():
    index = {}
    for definition in load_definitions():
        for phrase in (definition.name, definition.id.replace('_', ' '), *definition.aliases):
            phrase = normalize(phrase)
            if phrase:
                index.setdefault(phrase, {})[definition.id] = definition
    return tuple((tuple(phrase.split()), tuple(values.values())) for phrase, values in index.items())


def candidates(text: str) -> list[dict]:
    """Exact token-phrase matches, retaining all meanings of ambiguous phrases.

    Longest overlapping phrases win, without resolving candidates sharing a span.
    """
    words = normalize(text[:10000]).split()
    matches = []
    for phrase, meanings in _phrase_index():
        length = len(phrase)
        for pos in range(len(words) - length + 1):
            if tuple(words[pos:pos + length]) == phrase:
                matches.append((pos, pos + length, ' '.join(phrase), meanings))
    selected = []
    for start, end, phrase, meanings in sorted(matches, key=lambda x: (-(x[1]-x[0]), x[0])):
        if any(start < item['end'] and end > item['start'] for item in selected):
            continue
        selected.append({'start': start, 'end': end, 'phrase': phrase,
                         'candidates': [d.id for d in meanings]})
    return sorted(selected, key=lambda x: x['start'])


_NEGATION = re.compile(r"\b(?:no|not|never|without|dont|don't|do not|avoid|instead of)\b", re.I)


def interpret_building_defense(text: str) -> dict | None:
    """Recognize a narrowly supported relation, not generic sentence semantics.

    Require an explicit defense action, building and hostile unit, in that order
    with a 'from/against' relation. Reject any negation rather than guess scope.
    """
    if _NEGATION.search(text) or _NEGATION.search(normalize(text)):
        return None
    found = candidates(text)
    actions = [m for m in found if 'defend_objective' in m['candidates']]
    buildings = [m for m in found if 'building_structure' in m['candidates']]
    enemies = [m for m in found if 'enemy' in m['candidates']]
    words = normalize(text[:10000]).split()
    for action in actions:
        for building in buildings:
            for enemy in enemies:
                if (action['end'] <= building['start'] and building['end'] <= enemy['start']
                        and any(w in ('from', 'against') for w in words[building['end']:enemy['start']])):
                    return {'goal': 'defend', 'target': building['phrase'],
                            'threat': enemy['phrase'], 'evidence': [action, building, enemy],
                            'original_request': text}
    return None
