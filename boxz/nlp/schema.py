"""The structured result the Language Understanding Engine returns.

Design rules that came from the brief and from how this repository already
works:

* **Versioned.**  ``SCHEMA_VERSION`` is on every result.  The planner consumes
  this, so a silent shape change is a production bug.
* **No fabricated confidence.**  Every field that carries a number also carries
  how that number was produced.  ``Confidence`` here is a *structured
  assessment* (component scores + reason codes), not one opaque float, because
  a single score cannot express "the words are certain but the entities are
  ambiguous".
* **Uncertainty is a first-class state, not a footnote.**  ``status`` is one of
  ``ready`` / ``needs_clarification`` / ``invalid``, and ``needs_clarification``
  is never representable as a successful plan.
* **Serialisable and diffable.**  ``to_dict`` is deterministic, so the same
  input always produces byte-identical JSON.  That is what makes it testable.

The confidence values below are heuristics, deliberately.  They are documented
as heuristics and are never presented to a user as probabilities -- see
``Confidence.is_calibrated``, which is ``False`` and must stay ``False`` until
someone actually measures them against labelled data.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

__all__ = [
    "SCHEMA_VERSION", "Entity", "Action", "Correction", "Ambiguity",
    "Clarification", "Confidence", "StructuredUnderstanding",
    "STATUS_READY", "STATUS_CLARIFY", "STATUS_INVALID",
]

SCHEMA_VERSION = "lue-1.0"

STATUS_READY = "ready"
STATUS_CLARIFY = "needs_clarification"
STATUS_INVALID = "invalid"


# --------------------------------------------------------------------- parts
@dataclass
class Confidence:
    """A structured confidence assessment, not a probability.

    Each component is scored 0..1 by a documented rule, and ``reasons`` carries
    the rule that fired.  The components exist separately because they fail
    separately: a request can have perfect spelling confidence and zero entity
    confidence, which is precisely the "quenn and qween" case.
    """

    spelling: float = 1.0
    entity: float = 1.0
    action: float = 1.0
    relationship: float = 1.0
    intent: float = 1.0
    context: float = 1.0
    reasons: List[str] = field(default_factory=list)

    #: Set to True only if these numbers have been measured against labelled
    #: data.  They have not, so this stays False and the engine never presents
    #: them as probabilities.
    is_calibrated: bool = False

    @property
    def overall(self) -> float:
        """The weakest component, not the mean.

        Averaging hides the failure that matters: five confident components and
        one unknown entity average to "fine", and "fine" is exactly the wrong
        answer for an ambiguous request.  The engine proceeds only if nothing is
        weak.
        """
        parts = [self.spelling, self.entity, self.action,
                 self.relationship, self.intent, self.context]
        return round(min(parts), 3)

    def to_dict(self) -> dict:
        return {
            "spelling": self.spelling, "entity": self.entity,
            "action": self.action, "relationship": self.relationship,
            "intent": self.intent, "context": self.context,
            "overall": self.overall, "is_calibrated": self.is_calibrated,
            "reasons": list(self.reasons),
        }


@dataclass
class Entity:
    """Something the user talked about: a game object, a name, a control."""

    name: str
    type: str = "game_entity"
    #: The surface form as typed, kept because "Qween" and "Queen" may be two
    #: different user-intended characters and the spelling alone cannot say.
    surface: str = ""
    mentions: int = 1
    #: Set when the entity came from resolving a pronoun against context.
    from_context: bool = False
    attributes: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"name": self.name, "type": self.type, "surface": self.surface,
                "mentions": self.mentions, "from_context": self.from_context,
                "attributes": dict(self.attributes)}


@dataclass
class Action:
    """Who does what to whom, with negation preserved.

    The relationship string is what keeps "jump over enemy" and "jump on enemy"
    from becoming the same plan -- they are different games.
    """

    subject: str
    action: str
    target: str = ""
    relationship: str = ""
    negated: bool = False
    subject_surface: str = ""
    target_surface: str = ""
    confidence: float = 1.0

    def to_dict(self) -> dict:
        return {"subject": self.subject, "action": self.action,
                "target": self.target, "relationship": self.relationship,
                "negated": self.negated,
                "subject_surface": self.subject_surface,
                "target_surface": self.target_surface,
                "confidence": self.confidence}


@dataclass
class Correction:
    """One spelling change, with the evidence and whether it was applied."""

    original: str
    corrected: str
    confidence: float
    applied: bool = True
    #: "word" if the change is safe at the word level.  A correction can be
    #: safe as a word and unsafe as a *meaning* -- that distinction is carried
    #: by the ambiguity list, not by this field.
    level: str = "word"
    reason: str = ""

    def to_dict(self) -> dict:
        return {"original": self.original, "corrected": self.corrected,
                "confidence": self.confidence, "applied": self.applied,
                "level": self.level, "reason": self.reason}


@dataclass
class Ambiguity:
    """One reason the engine will not proceed.

    ``possible_interpretations`` must be genuinely different *outcomes* -- two
    phrasings of the same behaviour are not an ambiguity, and treating them as
    one produces the "unnecessary clarification" failure the brief forbids.
    """

    type: str
    items: List[str] = field(default_factory=list)
    possible_interpretations: List[str] = field(default_factory=list)
    reason: str = ""
    #: Which confidence component failed, so the trace points at a cause.
    component: str = "entity"
    severity: str = "blocking"        # "blocking" | "advisory"

    def to_dict(self) -> dict:
        return {"type": self.type, "items": list(self.items),
                "possible_interpretations": list(self.possible_interpretations),
                "reason": self.reason, "component": self.component,
                "severity": self.severity}


@dataclass
class Clarification:
    """What to ask, and the state needed to interpret the answer."""

    question: str
    ambiguity_type: str = ""
    #: The raw request that could not be understood.  Kept so the answer can be
    #: applied to *the original request*, not treated as a fresh one.
    original_request: str = ""
    options: List[str] = field(default_factory=list)
    #: Machine-readable, so a caller can resolve the answer itself.
    kind: str = "choice"

    def to_dict(self) -> dict:
        return {"question": self.question, "ambiguity_type": self.ambiguity_type,
                "original_request": self.original_request,
                "options": list(self.options), "kind": self.kind}


# -------------------------------------------------------------------- result
@dataclass
class StructuredUnderstanding:
    """The engine's whole answer for one request."""

    status: str = STATUS_READY
    schema_version: str = SCHEMA_VERSION

    #: Never overwritten.  Everything else is derived from it.
    raw_input: str = ""
    normalized_text: str = ""
    #: The text with spellings resolved.  Derived; ``raw_input`` stays intact.
    corrected_text: str = ""

    task: str = "chat"
    genre: Optional[str] = None
    intent: str = ""

    entities: List[Entity] = field(default_factory=list)
    actions: List[Action] = field(default_factory=list)
    corrections: List[Correction] = field(default_factory=list)
    ambiguities: List[Ambiguity] = field(default_factory=list)
    clarification: Optional[Clarification] = None

    confidence: Confidence = field(default_factory=Confidence)
    #: Skills the *interpretation* implies.  The planner still decides; this is
    #: the engine's reading of what the words asked for.
    implied_skills: List[str] = field(default_factory=list)
    #: Requirements stated as negations, so the planner can honour "no enemies".
    negated_requirements: List[str] = field(default_factory=list)
    #: Explicit numbers the user gave, keyed by the concept they count
    #: ("health": 3, "enemies": 7).  Found missing by the held-out audit: the
    #: planner already extracted these, but the understanding result never
    #: exposed them, so a structured consumer could not see "five lives".
    counts: Dict[str, int] = field(default_factory=dict)
    #: Names and terms the engine chose to leave alone, and why.
    preserved_terms: List[str] = field(default_factory=list)
    #: Context that was used, quoted, so a context bug is visible.
    context_refs: List[Dict[str, str]] = field(default_factory=list)
    assumptions: List[str] = field(default_factory=list)
    #: Stage-by-stage trace for developer inspection.
    trace: List[str] = field(default_factory=list)
    #: Non-fatal problems worth surfacing to the response layer.
    warnings: List[str] = field(default_factory=list)

    # ------------------------------------------------------------- helpers
    @property
    def ready(self) -> bool:
        return self.status == STATUS_READY

    @property
    def needs_clarification(self) -> bool:
        return self.status == STATUS_CLARIFY

    @property
    def invalid(self) -> bool:
        return self.status == STATUS_INVALID

    def entity_names(self) -> List[str]:
        return [e.name for e in self.entities]

    def negated(self, thing: str) -> bool:
        return thing.lower() in {n.lower() for n in self.negated_requirements}

    def to_dict(self, include_trace: bool = True) -> dict:
        out: Dict[str, Any] = {
            "schema_version": self.schema_version,
            "status": self.status,
            "raw_input": self.raw_input,
            "normalized_text": self.normalized_text,
            "corrected_text": self.corrected_text,
            "task": self.task,
            "genre": self.genre,
            "intent": self.intent,
            "entities": [e.to_dict() for e in self.entities],
            "actions": [a.to_dict() for a in self.actions],
            "corrections": [c.to_dict() for c in self.corrections],
            "ambiguities": [a.to_dict() for a in self.ambiguities],
            "clarification": (self.clarification.to_dict()
                              if self.clarification else None),
            "confidence": self.confidence.to_dict(),
            "implied_skills": list(self.implied_skills),
            "negated_requirements": list(self.negated_requirements),
            "counts": dict(self.counts),
            "preserved_terms": list(self.preserved_terms),
            "context_refs": [dict(c) for c in self.context_refs],
            "assumptions": list(self.assumptions),
            "warnings": list(self.warnings),
        }
        if include_trace:
            out["trace"] = list(self.trace)
        return out

    # A short, user-facing sentence.  The response layer may rephrase it; it
    # must not have to invent the content.
    def summary(self) -> str:
        if self.status == STATUS_CLARIFY and self.clarification:
            return self.clarification.question
        if self.status == STATUS_INVALID:
            return ("I could not read that request. Could you put it another "
                    "way?")
        if self.ambiguities:
            return "I understood most of that, but: " + self.ambiguities[0].reason
        return f"Understood: {self.corrected_text or self.normalized_text}"

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StructuredUnderstanding":
        """Rebuild a result.  Used by clarification state persistence."""
        conf = data.get("confidence") or {}
        result = cls(
            status=data.get("status", STATUS_READY),
            schema_version=data.get("schema_version", SCHEMA_VERSION),
            raw_input=data.get("raw_input", ""),
            normalized_text=data.get("normalized_text", ""),
            corrected_text=data.get("corrected_text", ""),
            task=data.get("task", "chat"),
            genre=data.get("genre"),
            intent=data.get("intent", ""),
            implied_skills=list(data.get("implied_skills") or []),
            counts=dict(data.get("counts") or {}),
            negated_requirements=list(data.get("negated_requirements") or []),
            preserved_terms=list(data.get("preserved_terms") or []),
            assumptions=list(data.get("assumptions") or []),
            warnings=list(data.get("warnings") or []),
            trace=list(data.get("trace") or []),
            confidence=Confidence(
                spelling=conf.get("spelling", 1.0),
                entity=conf.get("entity", 1.0),
                action=conf.get("action", 1.0),
                relationship=conf.get("relationship", 1.0),
                intent=conf.get("intent", 1.0),
                context=conf.get("context", 1.0),
                reasons=list(conf.get("reasons") or [])),
        )
        for e in data.get("entities") or []:
            result.entities.append(Entity(**{k: e[k] for k in e
                                             if k in Entity.__dataclass_fields__}))
        for a in data.get("actions") or []:
            result.actions.append(Action(**{k: a[k] for k in a
                                            if k in Action.__dataclass_fields__}))
        for c in data.get("corrections") or []:
            result.corrections.append(Correction(
                **{k: c[k] for k in c if k in Correction.__dataclass_fields__}))
        for a in data.get("ambiguities") or []:
            result.ambiguities.append(Ambiguity(
                **{k: a[k] for k in a if k in Ambiguity.__dataclass_fields__}))
        clar = data.get("clarification")
        if clar:
            result.clarification = Clarification(
                **{k: clar[k] for k in clar
                   if k in Clarification.__dataclass_fields__})
        result.context_refs = list(data.get("context_refs") or [])
        return result
