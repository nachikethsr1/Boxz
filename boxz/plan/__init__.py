"""Planning: understand a request, decide, and emit a checkable blueprint."""

from .blueprint import (
    Blueprint, BlueprintError, SkillChoice, TASK_TYPES, RESEARCH_MODES,
    parse_blueprint, blueprint_schema_text,
)
from .understanding import Understood, understand, CONCEPTS, GENRES
from .decision import Decision, DecisionEngine
from .research import (ResearchEngine, ResearchResult, Finding, Specification,
                       build_queries, extract_text, summarise, default_provider,
                       available_providers, SearchProvider, NullProvider,
                       WikipediaProvider, HttpProvider)
from .orchestrator import Orchestrator, RunResult, RepairAttempt
from .integration import PlannerAdapter, PlannerReply
from .task_state import (
    TaskState, Goal, Subgoal, EntityRef, Requirement, Constraint, Unknown,
    DependencyGraph, CapabilityReport, build_task_state, decompose,
)
from .reasoning import ReasonedPlanner, ReasonedTurn, PlanComparison, Correction

__all__ = [
    "Blueprint", "BlueprintError", "SkillChoice", "TASK_TYPES", "RESEARCH_MODES",
    "parse_blueprint", "blueprint_schema_text",
    "Understood", "understand", "CONCEPTS", "GENRES",
    "Decision", "DecisionEngine",
    "ResearchEngine", "ResearchResult", "Finding", "Specification",
    "build_queries", "extract_text", "summarise", "default_provider",
    "available_providers", "SearchProvider", "NullProvider",
    "WikipediaProvider", "HttpProvider",
    "Orchestrator", "RunResult", "RepairAttempt",
    "PlannerAdapter", "PlannerReply",
    "TaskState", "Goal", "Subgoal", "EntityRef", "Requirement", "Constraint",
    "Unknown", "DependencyGraph", "CapabilityReport",
    "build_task_state", "decompose",
    "ReasonedPlanner", "ReasonedTurn", "PlanComparison", "Correction",
]
