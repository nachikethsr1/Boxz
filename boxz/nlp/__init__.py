"""Boxz Language Understanding Engine (LUE).

Reads a user's request -- correct or not, complete or not, clear or not -- and
produces a *structured meaning* with explicit, machine-readable uncertainty.

The engine never invents intent.  When the words admit readings that would
produce different software, it says so and asks, rather than picking one.

Pipeline (each stage a separate module, so each is testable alone):

    raw input -> normalize -> correct spelling -> analyse sentences
              -> interpret intent -> detect ambiguity -> validate meaning
                                                    |
              +-- clear ---------> StructuredUnderstanding (status="ready")
              +-- uncertain -----> ... (status="needs_clarification")
              +-- unusable ------> ... (status="invalid")
"""
from .schema import (Ambiguity, Action, Clarification, Correction, Entity,
                     StructuredUnderstanding, SCHEMA_VERSION)
from .clarification import ClarificationStore, PendingClarification
from .engine import LanguageUnderstandingEngine, DEFAULT_POLICY, ConfidencePolicy
from .lexicon import Vocabulary

__all__ = [
    "LanguageUnderstandingEngine", "StructuredUnderstanding", "Ambiguity",
    "Action", "Clarification", "Correction", "Entity", "SCHEMA_VERSION",
    "ConfidencePolicy", "DEFAULT_POLICY", "ClarificationStore",
    "PendingClarification", "Vocabulary",
]
