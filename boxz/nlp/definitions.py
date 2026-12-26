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
    relationships: str
    needs: str
    question: str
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
                result.append(Definition(current, fields['NAME'], tuple(a.strip() for a in fields['ALIASES'].split('|') if a.strip()), fields['MEANING'], fields['GAME_CONTEXT'], fields.get('RELATIONSHIPS', ''), fields.get('NEEDS_TO_WORK', ''), fields.get('ASK_IF_UNCLEAR', ''), path.name, start))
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


# Common function words and generic game vocabulary should not act as evidence
# that one sense of an ambiguous word is the intended one.
_CONTEXT_STOP = frozenset("""a an and are as at be by can for from game games
in is it its of on or player players should that the their this to use using
with world your make build create want where has have may while when how
object objects system systems character characters vehicle vehicles""".split())


def _content_words(text: str) -> set[str]:
    def root(word: str) -> str:
        # A small, conservative normalization for lexical evidence only; never
        # rewrite the user's text or use this as a proven semantic match.
        if len(word) > 6 and word.endswith('ing'):
            return word[:-3]
        if len(word) > 5 and word.endswith('s') and not word.endswith('ss'):
            return word[:-1]
        return word
    return {root(w) for w in normalize(text).split() if len(w) >= 3 and w not in _CONTEXT_STOP}


def interpret_request(text: str) -> dict:
    """Return all phrase matches, evidence and tentative context suggestions.

    Uses the same generic algorithm for every definition. It does not infer
    unexpressed relationships or execute metadata. Scores are lexical evidence,
    not probabilities, and context ranking never turns ambiguity into certainty.
    """
    text = text[:10000]
    definitions = {d.id: d for d in load_definitions()}
    words = normalize(text).split()
    mentions = []
    for match in candidates(text):
        # Exclude the matched phrase itself from the contextual evidence.
        surrounding = _content_words(' '.join(words[:match['start']] + words[match['end']:]))
        options = []
        direct = set(match['candidates'])
        # A generic head such as "tile" may have more specific entries such
        # as soil_tile. Suggest them only if another word in the request also
        # appears in the entry's context/meaning. They remain alternatives.
        head = match['phrase']
        expanded = set(direct)
        if ' ' not in head and len(head) >= 4 and head not in _CONTEXT_STOP:
            for ident, d in definitions.items():
                if (head in ident.split('_') and
                        surrounding & _content_words(d.meaning + ' ' + d.context)):
                    expanded.add(ident)
        for ident in expanded:
            d = definitions[ident]
            # Meaning/context provide cues; relationships are returned as prose,
            # not parsed as proven links or used as executable prerequisites.
            cues = sorted(surrounding & _content_words(d.meaning + ' ' + d.context))
            options.append({'id': ident, 'name': d.name, 'meaning': d.meaning,
                            'context': d.context, 'context_cues': cues,
                            'match_type': 'phrase' if ident in direct else 'context_candidate',
                            'source': d.source, 'line': d.line,
                            'relationships': d.relationships, 'needs': d.needs,
                            'question': d.question})
        options.sort(key=lambda option: (-len(option['context_cues']), option['id']))
        prefix = words[max(0, match['start']-3):match['start']]
        # Negation scope cannot generally be determined by a window. Direct
        # markers are tentative; elsewhere, don't claim the mention is positive.
        polarity = ('possibly_negated' if re.search(r'\b(?:no|without|never|not)(?:\s+(?:any|the|a|an|all))*$', ' '.join(prefix))
                    else 'uncertain' if _NEGATION.search(text) else 'mentioned')
        mentions.append({'phrase': match['phrase'], 'start': match['start'],
                         'end': match['end'], 'polarity': polarity,
                         'ambiguous': len(options) > 1, 'candidates': options})
    return {'original_text': text, 'mentions': mentions,
            'limitations': ['Lexical matches and context cues are suggestions, not verified intent.',
                            'Negation and relationships may require clarification.']}


_NEGATION = re.compile(r"\b(?:no|not|never|without|dont|don't|do not|cannot|can't|cant|won't|wont|shouldn't|shouldnt|avoid|instead of)\b", re.I)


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
