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
_INTENT_GAME = re.compile(r"\b(?:i|we)\s+(?:would like to|'?d like to|want to|wanna|plan to|hope to|need to)\s+(?:make|build|create|design)\b[^?]*\bgame\b", re.I)
_GENERIC_INTENT = re.compile(r"^\s*(?:i|we)\s+(?:would like to|'?d like to|want to|wanna|plan to|hope to|need to)\s+(?:make|build|create|design)\s+(?:a\s+)?game[.!]*\s*$", re.I)
_HEDGE = re.compile(r'\b(?:maybe|perhaps|might|what if|how about|possibly|could|if|unless|suppose|for example)\b', re.I)
_NUMBER = r'(?:\d+(?:\.\d+)?|zero|one|two|three|four|five|six|seven|eight|nine|ten)'
_NUMBERS = dict(zip('zero one two three four five six seven eight nine ten'.split(), range(11)))
_DAMAGE = re.compile(r'\b(?:each |every |a |the )?bullets?\s+(?:should\s+|will\s+|can\s+)?(?:do|does|deal|deals|inflict|inflicts)\s+(?P<n>' + _NUMBER + r')\s+(?:points?\s+of\s+)?damage\b', re.I)
_DAMAGE_ATTRIBUTE = re.compile(r'\b(?:bullet|projectile)\s+damage\s+(?:should\s+be|is|to|becomes?|=)\s+(?P<n>' + _NUMBER + r')\b', re.I)
_NEGATION = re.compile(r"\b(?:not|no|without|never|don't|dont|cannot|can't)\b", re.I)


_EDIT = re.compile(r'^\s*(?:please\s+)?(remove|delete|replace|change)\s+(?:game\s+)?(?:design\s+)?note(?:\s+(?:note-)?|-)(\d+)(?:\s+(?:with|to)\s+(.+))?\s*$', re.I | re.S)


def parse_note_edit(message: str) -> tuple[str, int, str | None] | None:
    match = _EDIT.fullmatch(message or '')
    if not match:
        return None
    return match.group(1).lower(), int(match.group(2)), match.group(3)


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

    def record(self, text: str, turn: int, reading: Mapping[str, Any] | None = None, *, game_context: bool = False, language: Mapping[str, Any] | None = None, explicit: bool = False) -> bool:
        text = (text or '').strip()
        if not text or (not explicit and _CONTROL.search(text)):
            return False
        if not explicit and _NEW.search(text):
            self.clear()
        # Never record a question, including suggestions phrased as questions,
        # as a requirement. Requests for code explanations are not designs.
        if not explicit and not _BUILD_REQUEST.search(text) and ('?' in text or re.match(r'^\s*(?:what|why|how|can|could|should|do|does|is|are|explain|describe|summarize|summarise)\b', text, re.I)):
            return False
        intent_detail = bool(_INTENT_GAME.search(text) and not _GENERIC_INTENT.fullmatch(text)
                             and re.search(r'\bgame\b\s*[,;:]?\s+\w+', text, re.I))
        if not explicit and not self.active and not (intent_detail or (_START.search(text) and
                                    (_GAME_CONTENT.search(text) or game_context or re.search(r'\bgame\b', text, re.I)))):
            return False
        if not explicit and re.search(r'\b(?:explain|describe|summarize|summarise)\b', text, re.I):
            return False
        if not explicit and self.active and not (_GAME_CONTENT.search(text) or _START.search(text) or
                                re.search(r'\b(?:upgrade|damage|speed|reload|instead|actually|change|add|remove|without|should|must|allow|win|lose)\b', text, re.I)):
            if len(text.split()) < 4 or re.match(r'^\s*(?:thanks|thank you|hello|hi|hey|bye|okay|ok)\b', text, re.I):
                return False
        if not explicit and any(n['text'] == text and not n.get('withdrawn') for n in self.notes):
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

    def edit_note(self, action: str, note_revision: int, replacement: str | None,
                  turn: int, *, reading: Mapping[str, Any] | None = None,
                  language: Mapping[str, Any] | None = None) -> str:
        """Withdraw or replace a source note explicitly, retaining an audit trail."""
        note = next((n for n in self.notes if n.get('revision') == note_revision
                     and not n.get('withdrawn')), None)
        if note is None:
            return f"I couldn't find an active note-{note_revision}; nothing changed."
        replacing = action in ('replace', 'change')
        if replacing and not (replacement and replacement.strip()):
            return 'Please provide the replacement after “with”; nothing changed.'
        if not replacing and replacement:
            return 'To remove a note, omit the replacement text; nothing changed.'
        new_revision = self.revision + 1
        note['withdrawn'] = True
        note['withdrawn_by'] = new_revision
        note['withdrawn_turn'] = turn
        if replacing:
            # Explicit replacement is a source statement, not inferred intent.
            self.record(replacement.strip(), turn, reading, language=language, explicit=True)
        else:
            self.revision = new_revision
            self.presented_revision = None
            self.confirmed_revision = None
        # Restore the most recent still-active recognized value, if any. Keep
        # withdrawn attribute evidence, but never present it as current.
        active_revisions = {n['revision'] for n in self.notes if not n.get('withdrawn')}
        for attribute in self.attributes:
            if attribute['revision'] not in active_revisions and not attribute.get('withdrawn'):
                attribute['withdrawn'] = True
                attribute['withdrawn_by'] = new_revision
            attribute['current'] = False
            attribute.pop('superseded_by', None)
        for key in {a['key'] for a in self.attributes}:
            valid = [a for a in self.attributes if a['key'] == key and not a.get('withdrawn')]
            for previous, following in zip(valid, valid[1:]):
                previous['superseded_by'] = following['revision']
            if valid:
                valid[-1]['current'] = True
        verb = 'Replaced' if replacing else 'Removed'
        return f"{verb} note-{note_revision}. The previous wording is retained in history; please review the updated notes. This does not verify the design or start a build."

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
