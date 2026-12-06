"""PyTorch inference for Boxz: generation with a real, verified KV cache.

Why this module exists
----------------------
Before it, PyTorch was *training-only*: every way a user actually talks to Boxz
(CLI ``sample``/``chat``, the web app, the SSE stream) ran the NumPy engine.  A
faster trainer is useless if chatting still costs the same.  This closes that
gap without touching the reference implementation.

Equivalence contract
--------------------
The sampler is **imported from the NumPy side** (``boxz.inference.sampler``)
rather than reimplemented.  Same logits + same sampler + same seed must give the
same tokens, so any difference in output is a bug in the model or the cache,
never in "a second copy of top-p that drifted".

The cache is tested against the full (uncached) forward pass:
:func:`boxz.torch_engine.generate` is compared token-by-token with
:func:`generate_no_cache` in ``tests/test_torch_generate.py``.

    >>> from boxz.torch_engine.generate import TorchGenerator
    >>> gen = TorchGenerator.from_checkpoint("checkpoints/live-sft5m/best")
    >>> out = gen.generate("<|user|>hi<|assistant|>", max_new_tokens=40)
    >>> out.text, out.tokens_per_second
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

import numpy as np
import torch

from ..inference.sampler import SamplingParams, sample_token
from .model import TorchBoxzLM

__all__ = ["TorchKVCache", "GenerationOut", "TorchGenerator", "generate"]


@dataclass
class TorchKVCache:
    """Per-layer K/V buffers living on the model's device.

    Shape is ``(layers, B, H, ctx, Dh)``, allocated once and filled in place, so
    a long generation does not re-allocate a tensor per token.  It is pre-sized
    to the model's context length, which is exact (`ctx` tokens max) and costs
    ``2 * layers * B * H * ctx * Dh * itemsize`` bytes -- for the 8.1 M model that
    is 2 * 6 * 1 * 8 * 192 * 40 * 4 = 2.95 MB.
    """

    k: List[torch.Tensor] = field(default_factory=list)
    v: List[torch.Tensor] = field(default_factory=list)
    length: int = 0

    @classmethod
    def for_model(cls, model: TorchBoxzLM, batch_size: int = 1) -> "TorchKVCache":
        cfg = model.cfg
        dh = cfg.d_model // cfg.n_head
        p = next(model.parameters())
        def _buf() -> torch.Tensor:
            return torch.zeros(batch_size, cfg.n_head, cfg.context_length, dh,
                               dtype=p.dtype, device=p.device)

        return cls(k=[_buf() for _ in range(cfg.n_layer)],
                   v=[_buf() for _ in range(cfg.n_layer)])

    def reset(self) -> None:
        self.length = 0

    def truncate(self, new_len: int) -> None:
        self.length = min(self.length, int(new_len))

    def nbytes(self) -> int:
        return sum(t.numel() * t.element_size() for t in self.k + self.v)


@dataclass
class GenerationOut:
    text: str
    ids: List[int]
    tokens_generated: int
    seconds: float
    finish_reason: str
    per_token_seconds: List[float] = field(default_factory=list)
    used_cache: bool = True
    device: str = "cpu"

    @property
    def tokens_per_second(self) -> float:
        return self.tokens_generated / max(self.seconds, 1e-9)


def _forward_one_step(model: TorchBoxzLM, tokens: torch.Tensor,
                      cache: TorchKVCache) -> torch.Tensor:
    """Run ``tokens`` (B, T) appending to ``cache``; return logits of last pos.

    Mirrors ``boxz.inference.kv_cache._forward_one_step`` operation for
    operation: fused qkv projection, head split, write new K/V into the cache at
    ``cache.length``, attend over ``[:length+T]``, causal mask only when more
    than one new query arrives at once.
    """
    cfg = model.cfg
    B, T = tokens.shape
    H, Dh = cfg.n_head, cfg.d_model // cfg.n_head
    pos0 = cache.length
    if pos0 + T > cfg.context_length:
        raise ValueError(f"KV cache overflow: {pos0}+{T} > context_length {cfg.context_length}")

    x = model.tok_emb(tokens)
    if model.pos_emb is not None:
        x = x + model.pos_emb[pos0:pos0 + T].to(x.dtype)
    x = torch.nn.functional.dropout(x, model.dropout_p, training=False)

    for li, blk in enumerate(model.blocks):
        attn = blk.attn
        h = blk.ln_attn(x)
        qkv = attn.qkv_proj(h).reshape(B, T, 3, H, Dh)
        q = qkv[:, :, 0].transpose(1, 2)                 # (B,H,T,Dh)
        k = qkv[:, :, 1].transpose(1, 2)
        v = qkv[:, :, 2].transpose(1, 2)

        cache.k[li][:, :, pos0:pos0 + T] = k
        cache.v[li][:, :, pos0:pos0 + T] = v

        kk = cache.k[li][:, :, :pos0 + T]
        vv = cache.v[li][:, :, :pos0 + T]
        scores = (q * (1.0 / np.sqrt(Dh))) @ kk.transpose(-2, -1)
        if T > 1:
            mask = torch.ones(T, pos0 + T, dtype=torch.bool, device=scores.device)
            for i in range(T):
                mask[i, pos0 + i + 1:] = False
            scores = scores.masked_fill(~mask, float("-inf"))
        probs = torch.softmax(scores.float(), dim=-1).to(vv.dtype)
        y = probs @ vv                                    # (B,H,T,Dh)
        y = y.transpose(1, 2).reshape(B, T, cfg.d_model)
        x = x + attn.o_proj(y)

        x = x + blk.mlp(blk.ln_mlp(x))

    # Advance the shared cursor *once*, after every layer has written these
    # positions.  Leaving it at 0 was a real bug in the first version of this
    # module: each decoding step overwrote position 0, so the cache contained
    # one token and the output diverged from the uncached path (measured
    # max|logit diff| 12.3 instead of 1e-5).
    cache.length = pos0 + T

    x = model.ln_final(x)
    if model.lm_head is not None:
        return model.lm_head(x)
    return torch.nn.functional.linear(x, model.tok_emb.weight)


class TorchGenerator:
    """Stateful generator: owns a model, a device and (optionally) a cache."""

    def __init__(self, model: TorchBoxzLM, tokenizer, device: Optional[str] = None,
                 stop_ids: Optional[Sequence[int]] = None,
                 forbidden_ids: Optional[Sequence[int]] = None) -> None:
        self.model = model
        self.tokenizer = tokenizer
        self.device = torch.device(device or next(model.parameters()).device)
        self.stop_ids = set(int(i) for i in (stop_ids or ()))
        self.forbidden = (torch.tensor(sorted(set(int(i) for i in forbidden_ids)),
                                       dtype=torch.long, device=self.device)
                          if forbidden_ids else None)

    @classmethod
    def from_checkpoint(cls, path: str, device: Optional[str] = None,
                        stop_tokens: Sequence[str] = ("<|end|>",),
                        forbidden_tokens: Sequence[str] = ()) -> "TorchGenerator":
        from ..training.checkpoint import load_checkpoint
        from .convert import convert_checkpoint

        ck = load_checkpoint(path)
        model, _report = convert_checkpoint(path, device=device or "cpu")
        model.eval()
        stop = [ck.tokenizer.special_id(t) for t in stop_tokens
                if t in ck.tokenizer.special_to_id]
        forbid = [ck.tokenizer.special_id(t) for t in forbidden_tokens
                  if t in ck.tokenizer.special_to_id]
        return cls(model, ck.tokenizer, device=device, stop_ids=stop,
                   forbidden_ids=forbid)

    # -- sampling --------------------------------------------------------
    def _pick(self, logits: torch.Tensor, params: SamplingParams,
              recent: List[int], rng: np.random.Generator) -> int:
        """Hand the last-position logits to the *NumPy* sampler.

        One sampler, two engines: identical logits must produce identical
        tokens, and this is the only way to guarantee it.
        """
        row = logits.detach().float().cpu().numpy().astype(np.float32).reshape(-1)
        if self.forbidden is not None:
            row[self.forbidden.cpu().numpy()] = -np.inf
        return int(sample_token(row, params, recent, rng))

    # -- generation ------------------------------------------------------
    def generate(
        self,
        prompt: str,
        max_new_tokens: int = 80,
        params: Optional[SamplingParams] = None,
        seed: int = 0,
        use_cache: bool = True,
        echo_prompt: bool = False,
    ) -> GenerationOut:
        params = (params or SamplingParams()).validate()
        rng = np.random.default_rng(seed)
        prompt_ids = self.tokenizer.encode(prompt)
        if not prompt_ids:
            raise ValueError("prompt encoded to zero tokens")
        ctx = self.model.cfg.context_length
        if len(prompt_ids) > ctx:
            prompt_ids = prompt_ids[-ctx:]

        t0 = time.perf_counter()
        ids = list(prompt_ids)
        generated: List[int] = []
        per_token: List[float] = []
        finish = "length"

        with torch.no_grad():
            cache = TorchKVCache.for_model(self.model, 1) if use_cache else None
            if cache is not None:
                logits = _forward_one_step(
                    self.model, torch.tensor([prompt_ids], device=self.device), cache)
            else:                       # full recompute each step (reference path)
                logits = self.model(
                    torch.tensor([prompt_ids], device=self.device))[0]

            for _ in range(int(max_new_tokens)):
                if len(ids) >= ctx:
                    finish = "context"
                    break
                tt = time.perf_counter()
                nxt = self._pick(logits[0, -1], params, ids[-64:], rng)
                per_token.append(time.perf_counter() - tt)
                if nxt in self.stop_ids:
                    finish = "stop"
                    break
                generated.append(nxt)
                ids.append(nxt)
                if cache is not None:
                    logits = _forward_one_step(
                        self.model,
                        torch.tensor([[nxt]], device=self.device), cache)
                else:
                    logits = self.model(torch.tensor([ids], device=self.device))[0]

        seconds = time.perf_counter() - t0
        text = self.tokenizer.decode(
            ids if echo_prompt else generated, skip_special_tokens=True)
        return GenerationOut(
            text=text, ids=ids, tokens_generated=len(generated), seconds=seconds,
            finish_reason=finish, per_token_seconds=per_token,
            used_cache=use_cache, device=str(self.device))


def generate(model: TorchBoxzLM, tokenizer, prompt: str, **kwargs) -> GenerationOut:
    """One-shot convenience wrapper around :class:`TorchGenerator`."""
    return TorchGenerator(model, tokenizer).generate(prompt, **kwargs)
