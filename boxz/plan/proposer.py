"""The neural proposer: a real model, asked for a real plan.

This module is the *only* place where model weights meet the engine.  It exists
so that the seam cannot be faked: :class:`NeuralProposer` loads an actual
checkpoint, builds an actual prompt, runs actual generation, and returns actual
model text.  What it never does is substitute a deterministic answer when the
model fails -- a failed proposal must surface as a failure, or the engine's
"validated model proposal" claim means nothing.

Why the prompt is built here and not by ``DecisionEngine.schema_prompt``
---------------------------------------------------------------------
The schema prompt is written for a human/tool reader and is ~930 tokens.  The
context is 512.  A proposer that cannot fit its own prompt in the window is not
a proposer, it is a crash waiting for a call site.  So the prompt is *budgeted
against the real tokenizer* and the budget is enforced with an exception, not a
truncation: silently truncating the skill list would make the model propose
skills it was never shown, and the validator would then (correctly) reject a
plan the harness itself made impossible.

The format is the compact blueprint form (``task=...`` / ``skills=...``), because
that is what fits: ~134 tokens for the full skill vocabulary and ~148 for a
platformer plan, versus 640 for the equivalent JSON.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

__all__ = [
    "PromptBudgetError",
    "ProposalResult",
    "NeuralProposer",
    "build_proposer_prompt",
    "DEFAULT_INSTRUCTION",
]

#: The instruction line.  Short because every token is taken from the skill
#: list, and the skill list is what makes a valid plan possible.
DEFAULT_INSTRUCTION = "Plan a game. Use only listed skills."


class PromptBudgetError(ValueError):
    """The prompt does not fit the model's context window.

    Raised rather than truncated: see the module docstring.
    """


@dataclass
class ProposalResult:
    """Everything that happened, including when nothing useful did."""

    text: str
    prompt: str
    prompt_tokens: int
    generated_tokens: int
    seconds: float
    checkpoint: str
    truncated: bool = False
    error: str = ""

    @property
    def ok(self) -> bool:
        return not self.error and bool(self.text.strip())

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "prompt_tokens": self.prompt_tokens,
            "generated_tokens": self.generated_tokens,
            "seconds": round(self.seconds, 2),
            "checkpoint": self.checkpoint,
            "truncated": self.truncated,
            "error": self.error,
            "ok": self.ok,
        }


def _lean_skills(registry: Any) -> str:
    """The skill vocabulary at ~1.5 tokens per token of value.

    Ids grouped by category, no descriptions.  Descriptions are for humans and
    for the *trained* model's future; an untrained one cannot use them and they
    cost 800 tokens.
    """
    groups: Dict[str, List[str]] = {}
    for skill in registry.all():
        if skill.id.startswith("_"):
            continue
        groups.setdefault(skill.category, []).append(skill.id)
    return ";".join(f"{cat}:{','.join(sorted(ids))}"
                    for cat, ids in sorted(groups.items()))


def build_proposer_prompt(request: str, registry: Any,
                          instruction: str = DEFAULT_INSTRUCTION) -> str:
    """The prompt actually sent to the model.

    Deliberately boring: a short instruction, the request, the vocabulary, and
    an open ``skills=`` for the model to continue.  Structure is carried by the
    continuation, not by a long schema lecture.
    """
    return (f"{instruction}\n"
            f"request: {request.strip()}\n"
            f"skills: {_lean_skills(registry)}\n"
            f"plan: task=build_game\nskills=")


class NeuralProposer:
    """Callable ``(request, schema) -> dict`` backed by real weights.

    Constructed with a checkpoint path; loading is lazy so a test that only
    checks the budget does not pay for 131 MB of weights.

    The returned dict is the parsed compact plan.  If the model's text cannot be
    parsed, :class:`ProposalResult.error` says so and the caller sees an empty
    plan -- it does *not* get a deterministic plan wearing the model's name.
    """

    def __init__(self, checkpoint: str | Path,
                 constrained: bool = True,
                 max_new_tokens: int = 192,
                 temperature: float = 0.0,
                 top_k: int = 1,
                 context_margin: int = 8,
                 instruction: str = DEFAULT_INSTRUCTION,
                 loader: Optional[Callable[[Path], tuple]] = None,
                 runner: Optional[Callable[..., str]] = None) -> None:
        self.checkpoint = Path(checkpoint)
        #: Constrained decoding is the default because it makes the output
        #: *parseable by construction*.  It does not make it *sensible*; that is
        #: measured separately, and an untrained model still plans badly.
        self.constrained = constrained
        self.max_new_tokens = max_new_tokens
        self.temperature = temperature
        self.top_k = top_k
        self.context_margin = context_margin
        self.instruction = instruction
        self._loader = loader or _default_loader
        self._runner = runner
        self._loaded: Optional[tuple] = None
        #: Filled by the most recent call; never cleared, so a caller can
        #: inspect what happened even after an exception elsewhere.
        self.last: Optional[ProposalResult] = None
        self.calls: List[ProposalResult] = []
        #: The last low-level generation, so entropy/steps can be inspected.
        self.last_generation: Any = None

    # -- loading ---------------------------------------------------------
    def _ensure(self) -> tuple:
        if self._loaded is None:
            self._loaded = self._loader(self.checkpoint)
        return self._loaded

    @property
    def context_length(self) -> int:
        model, tokenizer, cfg = self._ensure()
        return int(getattr(cfg, "context_length", 0))

    # -- the seam --------------------------------------------------------
    def __call__(self, request: str, schema: str = "") -> Mapping[str, Any]:
        """Propose a plan for ``request``.  Raises only on budget violations.

        A parse failure is *recorded* and surfaces as an empty mapping, which
        the decision engine's ``parse_blueprint`` then rejects -- so the failure
        is visible in the trace instead of being papered over.
        """
        result = self.propose(request, self._registry_for_parse())
        self.last = result
        self.calls.append(result)
        if not result.ok:
            # A generation failure is not a plan.  Raising here is what makes
            # the failure visible in the engine's trace instead of letting a
            # deterministic plan inherit the model's name.
            raise ValueError(f"model proposal failed: {result.error}")
        from .blueprint import from_compact
        # Structural parse only.  The seam's job is to hand back what the model
        # *said*; deciding whether that plan is complete is the engine's, and
        # it cannot do that if this call raises first.
        bp = from_compact(result.text, None)
        # The seam's contract is "a mapping parse_blueprint accepts", so return
        # the blueprint's own dict rather than the object: passing the object
        # back made every proposal fail with "must be a JSON object", which
        # looked exactly like a model failure and was a harness bug.
        return bp.to_dict()

    def propose(self, request: str, registry: Any = None) -> ProposalResult:
        """Run generation and report exactly what happened.

        ``registry`` is optional and only used to parse; pass the engine's own
        registry so the parse gate is the same one execution uses.
        """
        model, tokenizer, cfg = self._ensure()
        reg = registry if registry is not None else self._registry
        prompt = build_proposer_prompt(request, reg, self.instruction)
        n_prompt = len(tokenizer.encode(prompt))
        ctx = int(getattr(cfg, "context_length", 512))
        allowed_gen = min(self.max_new_tokens, ctx - n_prompt - self.context_margin)
        if n_prompt + self.context_margin >= ctx:
            raise PromptBudgetError(
                f"prompt is {n_prompt} tokens but the context is {ctx}: the "
                f"model cannot be given its own instructions. Shorten the "
                f"instruction or the skill vocabulary; do not truncate, or the "
                f"model will be asked to plan with skills it never saw.")
        if allowed_gen < 16:
            raise PromptBudgetError(
                f"only {allowed_gen} tokens left for the answer after a "
                f"{n_prompt}-token prompt (context {ctx}); a plan needs more.")

        started = time.time()
        try:
            text = self._run(model, tokenizer, prompt, allowed_gen, reg)
        except Exception as exc:                 # pragma: no cover - device err
            return ProposalResult(text="", prompt=prompt, prompt_tokens=n_prompt,
                                  generated_tokens=0,
                                  seconds=time.time() - started,
                                  checkpoint=str(self.checkpoint),
                                  error=f"{type(exc).__name__}: {exc}")
        return ProposalResult(
            text=text, prompt=prompt, prompt_tokens=n_prompt,
            generated_tokens=len(tokenizer.encode(text)) if text else 0,
            seconds=time.time() - started, checkpoint=str(self.checkpoint))

    # -- wiring ----------------------------------------------------------
    _registry: Any = None

    def bind(self, registry: Any) -> "NeuralProposer":
        """Attach the registry used for the vocabulary and the parse gate."""
        self._registry = registry
        return self

    def _registry_for_parse(self) -> Any:
        if self._registry is None:
            from ..skills.registry import SkillRegistry
            self._registry = SkillRegistry.from_directory()
        return self._registry

    def _run(self, model, tokenizer, prompt: str, allowed: int,
             registry: Any = None) -> str:
        if self._runner is not None:
            return self._runner(model, tokenizer, prompt, allowed)
        if self.constrained and registry is not None:
            from .constrained import generate_plan
            from .grammar import PlanGrammar
            skill_ids = [s for s in registry.ids() if not s.startswith("_")]
            grammar = PlanGrammar(skill_ids)
            # ~4.5 characters per token is the observed ratio for plan text on
            # this tokenizer; use it to size the character budget from the
            # token budget we already validated against the context window.
            result = generate_plan(model, tokenizer, prompt, grammar,
                                   max_chars=int(allowed * 4.5),
                                   temperature=self.temperature)
            self.last_generation = result
            return result.text
        from ..inference.generator import generate_text, GenerationConfig
        cfg = GenerationConfig(max_new_tokens=allowed,
                               temperature=self.temperature, top_k=self.top_k)
        return generate_text(model, tokenizer, prompt, cfg).text


def _default_loader(path: Path) -> tuple:
    """Load a real checkpoint directory through the project's own loader."""
    from ..training.checkpoint import load_checkpoint
    ck = load_checkpoint(str(path))
    return ck.model, ck.tokenizer, ck.model_config
