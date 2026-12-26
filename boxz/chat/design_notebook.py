"""Source-preserving, per-conversation game-design notebook.

This is not a semantic parser. Notes preserve what the user said; definition
matches and the small set of numerical fields are tentative aids, not proof that
Boxz understood or can build the design.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from copy import deepcopy
import re
from typing import Any, Mapping

_START = re.compile(r'\b(?:idea\s*:|game\s+(?:where|in which|about|with|without)\b|game idea\b)', re.I)
_GAME_CONTENT = re.compile(r'\b(?:player|guy|character|enemy|enemies|block|brick|shoot|bullet|car|vehicle|robot|dragon|tower|puzzle|room|ball|jump|collect|race|protect|defend|platform|fall|world|ship|spaceship)\w*\b', re.I)
_CONTROL = re.compile(r"^\s*(?:(?:ok|okay|cool|yes|please|so|bro)[,\s]+)*(?:let'?s\s+)?(?:build|make|create|start|generate)\s+(?:it|this|that|now)\b[.!?]*\s*$", re.I)
_BUILD_REQUEST = re.compile(r"^\s*(?:(?:please|can you|could you|would you)\s+)*(?:make|build|create|develop|generate|code)\b.*\bgame\b", re.I)
_NEW = re.compile(r"\b(?:start (?:a )?(?:new|different) game|(?:make|build|create|design|start|discuss) (?:me )?(?:a |an )?(?:new|different) game|new game instead)\b", re.I)
_HEDGE = re.compile(r'\b(?:maybe|perhaps|might|what if|how about|possibly|could|if|unless|suppose|for example)\b', re.I)
_NUMBER = r'(?:\d+(?:\.\d+)?|zero|one|two|three|four|five|six|seven|eight|nine|ten)'
_NUMBERS = dict(zip('zero one two three four five six seven eight nine ten'.split(), range(11)))
_DAMAGE = re.compile(r'\b(?:each |every |a |the )?bullets?\s+(?:should\s+|will\s+|can\s+)?(?:do|does|deal|deals|inflict|inflicts)\s+(?P<n>' + _NUMBER + r')\s+(?:points?\s+of\s+)?damage\b', re.I)
_DAMAGE_ATTRIBUTE = re.compile(r'\b(?:bullet|projectile)\s+damage\s+(?:should\s+be|is|to|becomes?|=)\s+(?P<n>' + _NUMBER + r')\b', re.I)
_NEGATION = re.compile(r"\b(?:not|no|without|never|don't|dont|cannot|can't)\b", re.I)


@dataclass
class DesignNotebook:
    notes: list[dict] = field(default_factory=list)
    attributes: list[dict] = field(default_factory=list)
    revision: int = 0
    presented_revision: int | None = None
    confirmed_revision: int | None = None

    @property
    def active(self) -> bool:
        return bool(self.notes)

    def clear(self) -> None:
        self.notes.clear()
        self.attributes.clear()
        self.revision = 0
        self.presented_revision = None
        self.confirmed_revision = None

    def record(self, text: str, turn: int, reading: Mapping[str, Any] | None = None, *, game_context: bool = False, language: Mapping[str, Any] | None = None) -> bool:
        text = (text or '').strip()
        if not text or _CONTROL.search(text):
            return False
        if _NEW.search(text):
            self.clear()
        # Never record a question, including suggestions phrased as questions,
        # as a requirement. Requests for code explanations are not designs.
        if not _BUILD_REQUEST.search(text) and ('?' in text or re.match(r'^\s*(?:what|why|how|can|could|should|do|does|is|are|explain|describe|summarize|summarise)\b', text, re.I)):
            return False
        if not self.active and not (_START.search(text) and
                                    (_GAME_CONTENT.search(text) or game_context or re.search(r'\bgame\b', text, re.I))):
            return False
        if re.search(r'\b(?:explain|describe|summarize|summarise)\b', text, re.I):
            return False
        if self.active and not (_GAME_CONTENT.search(text) or _START.search(text) or
                                re.search(r'\b(?:upgrade|damage|speed|reload|instead|actually|change|add|remove|without|should|must|allow|win|lose)\b', text, re.I)):
            if len(text.split()) < 4 or re.match(r'^\s*(?:thanks|thank you|hello|hi|hey|bye|okay|ok)\b', text, re.I):
                return False
        if any(n['text'] == text for n in self.notes):
            return False
        self.revision += 1
        # A changed note invalidates any earlier presentation and confirmation.
        self.presented_revision = None
        self.confirmed_revision = None
        candidate_ids, mentions = [], []
        for mention in (reading or {}).get('mentions', []):
            ids = []
            for option in mention.get('candidates', []):
                ident = option.get('id')
                if ident and ident not in ids:
                    ids.append(ident)
                if ident and ident not in candidate_ids:
                    candidate_ids.append(ident)
            mentions.append({'phrase': mention.get('phrase', ''), 'candidates': ids,
                             'polarity': mention.get('polarity', 'uncertain')})
        # The existing language engine can misread even simple relations. Keep
        # its proposals as evidence only, never as accepted facts or build steps.
        proposals = deepcopy((language or {}).get('actions', []))
        tentative = bool(_HEDGE.search(text))
        self.notes.append({'text': text, 'turn': turn, 'revision': self.revision,
                           'status': 'idea' if tentative else 'stated',
                           'definition_candidates': candidate_ids,
                           'mentions': mentions, 'relation_suggestions': proposals,
                           'suggestions_status': 'unverified'})
        # This one well-defined field demonstrates safe, auditable revision;
        # no other numeric property is inferred from similarity alone.
        if not tentative and not _NEGATION.search(text) and not re.search(r'\b(?:upgrade|increase|boost|decrease|reduce)\w*\b', text, re.I):
            match = _DAMAGE.search(text) or _DAMAGE_ATTRIBUTE.search(text)
            if match:
                raw = match.group('n').lower()
                value = _NUMBERS[raw] if raw in _NUMBERS else float(raw) if '.' in raw else int(raw)
                for item in self.attributes:
                    if item['key'] == 'bullet_damage' and item['current']:
                        item['current'] = False
                        item['superseded_by'] = self.revision
                self.attributes.append({'key': 'bullet_damage', 'value': value,
                                        'source': text, 'turn': turn,
                                        'revision': self.revision, 'current': True})
        return True

    def to_dict(self) -> dict:
        return {'version': 1, 'revision': self.revision,
                'presented_revision': self.presented_revision,
                'confirmed_revision': self.confirmed_revision,
                'notes': deepcopy(self.notes),
                'attributes': deepcopy(self.attributes),
                'interpretation': 'source notes and tentative candidates; not a verified build specification'}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> 'DesignNotebook':
        return cls(notes=deepcopy(data.get('notes', [])),
                   attributes=deepcopy(data.get('attributes', [])),
                   revision=int(data.get('revision', 0)),
                   presented_revision=data.get('presented_revision'),
                   confirmed_revision=data.get('confirmed_revision'))
