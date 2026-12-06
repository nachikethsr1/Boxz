"""Generate a plan under the grammar, one character at a time.

The decoder is deliberately simple and slow: it re-evaluates the model at each
character position and masks the logits to the legal set.  Speed is not the
point at 500-character plans on a 30M model; *correctness* is.  If a plan can be
emitted that the parser rejects, the whole exercise was pointless.

Choosing between characters
---------------------------
At each step several token ids may spell the same next character with different
lengths.  The decoder scores a *character* by the best token that appends it
(preferring the longest token, so multi-character tokens such as ``platform``
are used when they are legal and degrade gracefully to single characters when
the grammar narrows).  That keeps decoding correct without requiring the
tokenizer to contain a token for every skill id.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

from .grammar import GrammarState, PlanGrammar

try:                                            # optional, for speed only
    from ..inference.kv_cache import KVCache, _forward_one_step
except Exception:                               # pragma: no cover
    KVCache = None                              # type: ignore
    _forward_one_step = None                    # type: ignore

__all__ = ["ConstrainedResult", "generate_plan"]


@dataclass
class ConstrainedResult:
    text: str
    steps: int
    seconds: float
    choices: int = 0              # how many legal options there were, summed
    #: Mean entropy (nats) over the legal set at each step.  A model that has
    #: learned the format concentrates; an untrained one stays near ln(N).
    mean_entropy: float = 0.0
    stopped: str = ""             # "grammar" | "budget" | "error"

    def to_dict(self) -> dict:
        return {"text": self.text, "steps": self.steps,
                "seconds": round(self.seconds, 2), "choices": self.choices,
                "mean_entropy": round(self.mean_entropy, 3),
                "stopped": self.stopped}


def _logits_for(model: Any, tokens: List[int]) -> np.ndarray:
    """Last-position logits for a full prefix (no cache)."""
    out = model.forward(np.asarray([tokens], dtype=np.int64))
    logits = out[0] if isinstance(out, tuple) else out
    logits = np.asarray(logits)
    if logits.ndim == 3:
        logits = logits[0, -1]
    elif logits.ndim == 2:
        logits = logits[-1]
    return logits


def _make_stepper(model: Any, prompt_ids: List[int]):
    """Return ``next_logits(token_id) -> logits`` with KV reuse when possible.

    Re-running the whole prefix for every character is O(n^2) attention work and
    makes a 200-character plan take minutes.  The cache makes each step O(n).
    Falls back to full forward passes if the cache API is unavailable, which
    keeps the decoder correct but slow rather than correct-but-broken.
    """
    if KVCache is None or not hasattr(model, "cfg"):        # pragma: no cover
        def slow(tokens: List[int]) -> np.ndarray:
            return _logits_for(model, tokens)
        seen: List[int] = []
        return lambda tok, _s=seen: _logits_for(model, _s + [tok]) if _s.append(tok) or True else None

    cache = KVCache(model.cfg.n_layer, model.cfg.n_head,
                    model.cfg.head_dim, model.cfg.context_length)
    state = {"primed": False}

    def step(token_id: Optional[int] = None) -> np.ndarray:
        """Prime from the prompt on the first call, then advance one token."""
        if not state["primed"]:
            out = _forward_one_step(model, np.asarray([prompt_ids], dtype=np.int64),
                                    cache)
            state["primed"] = True
        else:
            out = _forward_one_step(model, np.asarray([[int(token_id)]], dtype=np.int64),
                                    cache)
        return np.asarray(out)[0, -1]

    return step


def generate_plan(model: Any, tokenizer: Any, prompt: str,
                  grammar: PlanGrammar, max_chars: int = 500,
                  temperature: float = 0.0,
                  rng: Optional[np.random.Generator] = None,
                  max_tokens: Optional[int] = None) -> ConstrainedResult:
    """Decode a plan character by character under ``grammar``.

    ``prompt`` is the *context* (instruction + request + vocabulary).  The
    grammar supplies the rest.

    ``max_tokens`` caps the *generated token* count against the context window,
    which is the constraint that actually binds.  A character budget cannot do
    this job: 4.5 chars/token is an average, and any estimate overruns the KV
    cache on the runs where the model is verbose.  When the window fills, the
    decoder stops and reports ``stopped="context"`` rather than throwing away
    the partial plan.
    """
    started = time.time()
    state = grammar.initial()
    prompt_ids = tokenizer.encode(prompt)
    ctx = int(getattr(getattr(model, "cfg", None), "context_length", 0)) or 512
    if max_tokens is None:
        max_tokens = max(16, ctx - len(prompt_ids) - 4)
    budget = len(prompt_ids) + max_tokens
    #: The cache grows by exactly the tokens we feed it, which is the sum of
    #: ``encode(piece)`` -- *not* ``encode(text)``.  BPE boundaries move when a
    #: piece is appended to a different context, so counting re-encoded text
    #: under-counts and overruns the window.
    fed = 0
    step_logits = _make_stepper(model, prompt_ids)
    logits = step_logits()                       # prime on the prompt
    text = ""
    entropies: List[float] = []
    choices_total = 0
    rng = rng or np.random.default_rng(0)
    steps = 0

    for _ in range(max_chars):
        allowed = grammar.allowed(state)
        if not allowed:
            return ConstrainedResult(text, steps, time.time() - started,
                                     choices_total,
                                     float(np.mean(entropies)) if entropies else 0.0,
                                     "grammar")
        # Score each allowed character by its best-scoring legal token.
        #
        # "Legal" means the grammar accepts the piece *as a whole*: feeding its
        # characters one by one, every step must stay inside ``allowed()``.  Both
        # weaker tests are wrong in opposite directions:
        #   * every character in ``allowed`` -> let "platfoo" through, because
        #     'p','l','a','t' are each legal while the id is still a prefix;
        #   * only the first character -> rejected every long token and the
        #     decoder stalled on 't'.
        # Walking the piece is the only test that matches what the plan parses to.
        def legal_piece(piece: str) -> bool:
            st = GrammarState(text=text)
            for ch in piece:
                if ch not in grammar.allowed(st):
                    return False
                st.text += ch
            return True

        best: Dict[str, Tuple[float, int, str]] = {}
        for tid in range(tokenizer.vocab_size):
            piece = tokenizer.decode([tid])
            if not piece or piece[0] not in allowed:
                continue
            if len(piece) > 1 and not legal_piece(piece):
                continue
            char = piece[0]
            score = float(logits[tid])
            prev = best.get(char)
            # Prefer the highest-scoring token for the character.  Preferring
            # the *longest* token silently discarded the model's choice: at the
            # first step only "t" is legal, but a longer "task..."-spanning
            # token could also start with 't' and would win on length alone.
            if prev is None or score > prev[0]:
                best[char] = (score, tid, piece)
        if not best:                     # pragma: no cover - grammar/decoder mismatch
            return ConstrainedResult(text, steps, time.time() - started,
                                     choices_total,
                                     float(np.mean(entropies)) if entropies else 0.0,
                                     "error")

        chars = sorted(best)
        scores = np.array([best[c][0] for c in chars], dtype=np.float64)
        choices_total += len(chars)
        z = scores - scores.max()
        p = np.exp(z)
        p /= p.sum()
        entropies.append(float(-(p * np.log(p + 1e-12)).sum()))

        if temperature <= 0:
            pick = chars[int(np.argmax(scores))]
        else:
            p = np.power(p, 1.0 / max(temperature, 1e-6))
            p /= p.sum()
            pick = chars[int(rng.choice(len(chars), p=p))]

        piece = best[pick][2]
        toks = tokenizer.encode(piece)
        if len(prompt_ids) + fed + len(toks) > budget:
            return ConstrainedResult(text, steps, time.time() - started,
                                     choices_total,
                                     float(np.mean(entropies)) if entropies else 0.0,
                                     "context")
        for t in toks:
            logits = step_logits(t)
        fed += len(toks)
        text += piece
        state.text = text
        steps += 1

    return ConstrainedResult(text, steps, time.time() - started, choices_total,
                             float(np.mean(entropies)) if entropies else 0.0,
                             "budget")
