"""Module G -- intent classification and context resolution.

Two jobs, both deliberately conservative.

*Intent* is a small closed set.  A request is a build, a modification, an
explanation, a math question, a conversation, or something Boxz cannot do.  The
classification reuses the planner's own regexes where they exist
(``boxz.plan.understanding._BUILD``/``_MODIFY``) rather than inventing a second,
divergent definition of "this is a build request" -- two definitions of the same
concept is how a system starts disagreeing with itself.

*Context* resolves pronouns and definite references ("it", "them", "that
character", "the enemy", "those controls") against the current project.  The
rule the brief insists on is that context may inform but never override: a
request that names something new is not a reference to the old project.

The resolver returns ``None`` when a reference is genuinely unresolvable or when
two referents are equally good -- the ambiguity detector turns that into a
question.  It never invents history that was not supplied.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

__all__ = ["Intent", "resolve_reference", "classify_intent", "PRONOUNS",
           "ContextRef"]

#: Pronouns and definite references that need an antecedent.
PRONOUNS: Dict[str, str] = {
    "it": "thing", "its": "thing", "they": "plural", "them": "plural",
    "those": "plural", "these": "plural", "that": "thing", "this": "thing",
    "he": "character", "she": "character", "him": "character", "her": "character",
}
#: Parsed forms for the definite references above, so a *detected* reference can
#: also be *resolved*.  Detection without resolution turned every one of them
#: into a question.
_NAMED_REF = re.compile(r"\bthat\s+(character|enemy|player|object|guy|one)\b",
                        re.I)
_THOSE_REF = re.compile(r"\bthose\s+(controls|keys|buttons)\b", re.I)

#: Ordinal references ("the second one", "the second enemy").  The ordinal is
#: positional, so it only means something when the project's parts have an
#: order -- see ``resolve_reference``.
_ORDINAL_REF = re.compile(
    r"\bthe\s+(first|second|third|fourth|fifth|last|other)\s+"
    r"(one|thing|character|enemy|player|object|item|coin|level)\b", re.I)

_DEFINITE_REFERENCES = (
    (re.compile(r"\bthat (character|enemy|player|object|guy|one)\b", re.I),
     "entity"),
    (re.compile(r"\bthe (?:same|previous|existing) "
                r"(character|enemy|player|game|project|object)\b", re.I),
     "entity"),
    (re.compile(r"\bthe (?:previous|last) (?:game|project)\b", re.I), "project"),
    (re.compile(r"\bthose (controls|keys|buttons)\b", re.I), "controls"),
    (re.compile(r"\bthe (?:second|first|third) (character|enemy|object)\b", re.I),
     "ordinal"),
)

#: Words that make a request a *new* request rather than a reference.  When one
#: of these introduces a fresh object, context must not be applied.
_NEW_REQUEST_MARKERS = (
    r"\b(?:new|another|instead|different|from scratch|fresh|start over)\b",
)


@dataclass
class ContextRef:
    """A pronoun resolution, with its evidence."""

    surface: str
    resolved: str
    kind: str
    confidence: float
    reason: str = ""

    def to_dict(self) -> dict:
        return {"surface": self.surface, "resolved": self.resolved,
                "kind": self.kind, "confidence": round(self.confidence, 3),
                "reason": self.reason}


@dataclass
class Intent:
    """What kind of request this is, and how sure the reading is."""

    name: str
    confidence: float = 1.0
    reason: str = ""
    #: Set when the request is about an existing project.
    targets_project: bool = False

    def to_dict(self) -> dict:
        return {"name": self.name, "confidence": round(self.confidence, 3),
                "reason": self.reason, "targets_project": self.targets_project}


def classify_intent(text: str, has_project: bool = False) -> Intent:
    """Classify the request into the closed intent set.

    Reuses the planner's regexes so there is exactly one definition of a build
    request in the codebase.
    """
    from ..plan.understanding import _BUILD, _EXPLAIN, _MATH, _MODIFY

    raw = text or ""
    if not raw.strip():
        return Intent("empty", 1.0, "no text")

    if _MATH.search(raw) and not _BUILD.search(raw):
        return Intent("math", 0.95, "arithmetic/quantity question")
    # A question about how to do something is an explanation, not a request to
    # build it: "how do I make a platformer in javascript" asks how, and
    # answering by building would be a different act.  Checked before _BUILD
    # because the question contains a build verb.
    if _EXPLAIN.match(raw) and _BUILD.search(raw):
        return Intent("explain", 0.9, "question about a build")
    # With a project in context, "make it dark" and "also make the enemies
    # faster" change the project they refer to; they do not start a new one.
    # A request that asks for a *game* still does ("give me a game where ..."),
    # which is why this requires the absence of one.
    if has_project and _INTENT_MODIFY.match(raw) and not _asks_for_a_game(raw) \
            and not _asks_for_a_build(raw):
        return Intent("modify_project", 0.9,
                      "modification of the project in context",
                      targets_project=True)
    if _INTENT_MODIFY.match(raw) and not _BUILD.search(raw):
        return Intent("modify_project", 0.9 if has_project else 0.6,
                      "starts with a modification verb",
                      targets_project=True)
    if _BUILD.search(raw):
        return Intent("create_game", 0.95, "starts with or contains a build verb")
    if _EXPLAIN.match(raw):
        return Intent("explain", 0.9, "question form")
    # A request that is only a noun phrase ("coins.") is a modification if a
    # project exists and a question otherwise.  It is never assumed to be a new
    # build: creating a game from the word "coins" would be invention.
    if has_project and len(raw.split()) <= 5:
        return Intent("modify_project", 0.55,
                      "short fragment with a project in context",
                      targets_project=True)
    return Intent("chat", 0.6, "no build, modify or question signal")


#: Which turns are modifications, for the purpose of routing a request to an
#: engine.  Wider than the planner's ``_MODIFY`` on purpose: the planner uses
#: its pattern to decide *how* to change a project, and "make platfomer" must
#: stay a build for it, while for routing "also make it dark" is a change.
_INTENT_MODIFY = re.compile(
    r"^\s*(?:(?:also|now|and|then|but|ok|okay|so|please|"
    r"is\s+there\s+a\s+way\s+to|do\s+you\s+think\s+you\s+could|"
    r"could\s+you\s+possibly|would\s+you\s+be\s+able\s+to|"
    r"can\s+you\s+just|i'?d\s+like\s+you\s+to|can\s+you|could\s+you|"
    r"one\s+more\s+thing|while\s+you'?re\s+at\s+it)\s+)*"
    r"(?:add|change|make|set|remove|delete|rename|move|increase|decrease|"
    r"reduce|speed|slow|turn|switch|use|put|give|update|fix|improve|polish|"
    r"restyle|take|drop|swap|hide|show|darken|brighten|bigger|smaller|"
    r"faster|slower|darker|brighter|more|less)\b", re.I)

#: Phrases that ask for a game rather than for a change to the current one.
_ASKS_FOR_A_GAME = re.compile(
    r"\b(?:a|an|another|new|different)\s+(?:\w+\s+)?game\b|\bgame\s+where\b",
    re.I)


#: Phrases that introduce a *new* build even when a project exists.
_ASKS_FOR_A_BUILD = re.compile(
    r"\b(?:build|create|make|start|begin)\s+(?:me\s+)?(?:a|an|another)\s+"
    r"(?:\w+\s+)?(?:game|platformer|shooter|runner|puzzle|snake)\b", re.I)


def _asks_for_a_game(text: str) -> bool:
    return bool(_ASKS_FOR_A_GAME.search(text or ""))


def _asks_for_a_build(text: str) -> bool:
    return bool(_ASKS_FOR_A_BUILD.search(text or ""))


def _looks_like_new_request(text: str) -> bool:
    return any(re.search(pattern, text, re.I) for pattern in _NEW_REQUEST_MARKERS)


def resolve_reference(surface: str, text: str,
                      context: Optional[Mapping[str, Any]]
                      ) -> Optional[ContextRef]:
    """Resolve one pronoun/definite reference against the project context.

    Returns ``None`` when there is no antecedent or when the context offers more
    than one equally plausible one.  ``None`` is the honest answer; the
    ambiguity detector decides whether it blocks.
    """
    if not context:
        return None
    word = surface.lower().strip()

    # plural references need a known set, and "them" with three candidates is
    # not resolvable without asking
    if word in ("they", "them", "those", "these"):
        candidates = _plural_candidates(context)
        if len(candidates) == 1:
            return ContextRef(surface, candidates[0], "plural", 0.75,
                              "only one plural noun in the project")
        if len(candidates) > 1:
            return None            # genuinely ambiguous -> caller asks
        return None

    if word in ("it", "its", "that", "this"):
        target = context.get("target") or context.get("last_object")
        if isinstance(target, str) and target:
            return ContextRef(surface, target, "thing", 0.8,
                              "the project's current target")
        skills = list(context.get("skills") or [])
        if len(skills) == 1:
            return ContextRef(surface, skills[0], "thing", 0.7,
                              "only one skill in the project")
        if len(skills) > 1:
            return None
        return None

    if word in ("he", "she", "him", "her"):
        characters = _characters(context)
        if len(characters) == 1:
            return ContextRef(surface, characters[0], "character", 0.8,
                              "only one character in the project")
        return None

    # ---- ordinal references --------------------------------------------
    # "make the second one bigger": which part is "second" depends on the
    # order the project lists its parts in, and the request does not say.
    ordinal = _ORDINAL_REF.match(surface.strip())
    if ordinal:
        return None

    # ---- definite references -------------------------------------------
    # "those controls", "that character", "the second enemy" were *detected*
    # but never resolved here, so every one of them became an unresolved-
    # reference ambiguity.  Found by the held-out audit: 10 of 10
    # context_reference cases asked a question when the project had exactly
    # one possible referent.
    match = _NAMED_REF.match(surface.strip()) or _THOSE_REF.match(surface.strip())
    if match:
        noun = match.group(1).lower()
        if noun in ("controls", "keys", "buttons"):
            skills = list(context.get("skills") or [])
            control_skills = [s for s in skills if "control" in s.lower()]
            if len(control_skills) == 1:
                return ContextRef(surface, control_skills[0], "controls", 0.8,
                                  "the project has one control scheme")
            if control_skills:
                return None
            return None
        if noun in ("character", "enemy", "player", "object", "guy", "one"):
            characters = _characters(context)
            if len(characters) == 1:
                return ContextRef(surface, characters[0], "entity", 0.8,
                                  "the project has one character")
            target = context.get("target")
            if isinstance(target, str) and target:
                return ContextRef(surface, target, "entity", 0.7,
                                  "the project's current target")
            return None
    return None


def _plural_candidates(context: Mapping[str, Any]) -> List[str]:
    skills = list(context.get("skills") or [])
    return [s for s in skills if not s.startswith("_")]


def _characters(context: Mapping[str, Any]) -> List[str]:
    named = context.get("characters")
    if isinstance(named, Sequence) and not isinstance(named, str):
        return [str(c) for c in named]
    return []


def find_references(text: str) -> List[Tuple[str, str, int, int]]:
    """Find pronoun/definite references in the text.

    Returns ``(surface, kind, start, end)``.  Definite references are checked
    before bare pronouns so "that character" is not read as "that".
    """
    found: List[Tuple[str, str, int, int]] = []
    consumed: List[Tuple[int, int]] = []

    for match in _ORDINAL_REF.finditer(text):
        if any(a <= match.start() < b for a, b in consumed):
            continue
        found.append((match.group(0), "ordinal", match.start(), match.end()))
        consumed.append((match.start(), match.end()))

    for pattern, kind in _DEFINITE_REFERENCES:
        for match in pattern.finditer(text):
            if any(a <= match.start() < b for a, b in consumed):
                continue
            found.append((match.group(0), kind, match.start(), match.end()))
            consumed.append((match.start(), match.end()))

    for match in re.finditer(r"\b(?:it|its|they|them|those|these|that|this|he|she|him|her)\b",
                             text, re.I):
        if any(a <= match.start() < b for a, b in consumed):
            continue
        found.append((match.group(0), PRONOUNS.get(match.group(0).lower(), "thing"),
                      match.start(), match.end()))

    found.sort(key=lambda item: item[2])
    return found


def is_new_request(text: str) -> bool:
    """Public wrapper so the engine can state the rule it applied."""
    return _looks_like_new_request(text)
