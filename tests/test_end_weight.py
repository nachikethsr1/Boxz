"""Patch 5: end-of-turn termination weighting.

Measured defect this addresses: on ``checkpoints/live-sft5m/best``, trained with
``end_weight=1.0``, **0 of 8** held-out prompts terminate naturally -- every
reply runs to the token cap and gets cut mid-sentence.  The end-of-turn marker
occurs once per example among ~170 ordinary targets, so at weight 1 it carries
1.47% of the loss and the model never learns when to stop.

These tests pin the three things that make up-weighting safe:

* the weight is applied **only** at end-of-turn target positions;
* the prompt remains fully masked, so the weight cannot train the model to emit
  an end token where a reply should begin;
* the function refuses a weight below 1.0, which would teach the opposite.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from boxz.data.instructions import (InstructionExample, end_share, make_sft_batch)
from boxz.training.sft import SFTConfig
from boxz.tokenizer.bpe import BPETokenizer

TRAIN_TEXT = ("<|user|>hi<|end|><|assistant|>hello there friend<|end|>" * 40)


@pytest.fixture(scope="module")
def tokenizer() -> BPETokenizer:
    return BPETokenizer().train(TRAIN_TEXT, vocab_size=320, verbose=False)


@pytest.fixture(scope="module")
def examples(tokenizer) -> list:
    return [
        InstructionExample([
            {"role": "user", "content": f"question number {i} please"},
            {"role": "assistant", "content": f"answer number {i} with some words"},
        ])
        for i in range(8)
    ]


def _batch(examples, tokenizer, end_weight, seed=0, batch_size=8, max_length=64):
    return make_sft_batch(examples, tokenizer, batch_size, max_length,
                          np.random.default_rng(seed), end_weight=end_weight)


# --------------------------------------------------------------------------
# the weight lands exactly on the end token
# --------------------------------------------------------------------------

def test_weights_are_one_except_at_end_tokens(examples, tokenizer):
    xs, ys, ws = _batch(examples, tokenizer, 3.0)
    assert ws is not None
    end_id = tokenizer.special_id("<|end|>")
    is_end = ys == end_id
    np.testing.assert_allclose(ws[is_end], 3.0)
    # every trained, non-end position carries exactly 1.0
    other = (ys != -1) & ~is_end
    np.testing.assert_allclose(ws[other], 1.0)


def test_ignored_positions_carry_zero_weight(examples, tokenizer):
    xs, ys, ws = _batch(examples, tokenizer, 3.0)
    assert (ws[ys == -1] == 0.0).all(), "padding must never contribute to the loss"


def test_unweighted_batch_returns_no_weights(examples, tokenizer):
    """end_weight == 1.0 must keep the original code path (ws is None)."""
    xs, ys, ws = _batch(examples, tokenizer, 1.0)
    assert ws is None


def test_exactly_one_end_token_per_example(examples, tokenizer):
    xs, ys, ws = _batch(examples, tokenizer, 3.0)
    end_id = tokenizer.special_id("<|end|>")
    per_row = (ys == end_id).sum(axis=1)
    assert (per_row == 1).all(), f"expected 1 end token per row, got {per_row}"


# --------------------------------------------------------------------------
# the prompt stays masked: weight cannot cause premature termination
# --------------------------------------------------------------------------

def test_prompt_targets_are_masked_even_when_weighted(examples, tokenizer):
    """If the user prompt were trainable, up-weighting could teach the model to
    emit <|end|> immediately.  It must stay ignored."""
    xs, ys, ws = _batch(examples, tokenizer, 3.0)
    user_id = tokenizer.special_id("<|user|>")
    # no <|user|> marker may appear as a target at all
    assert not (ys == user_id).any()
    # and no weight may be attached to an ignored position
    assert (ws[ys == -1] == 0.0).all()


def test_end_tokens_appear_only_at_the_end_of_the_trained_span(examples, tokenizer):
    """An end token followed by more trained tokens would mean the example keeps
    talking after claiming to stop -- which is what the weight would amplify."""
    xs, ys, ws = _batch(examples, tokenizer, 3.0)
    end_id = tokenizer.special_id("<|end|>")
    for row in range(ys.shape[0]):
        positions = np.nonzero(ys[row] == end_id)[0]
        assert len(positions) == 1
        after = ys[row][positions[0] + 1:]
        assert (after == -1).all(), "trained content continues after <|end|>"


def test_no_weight_is_greater_than_the_configured_value(examples, tokenizer):
    xs, ys, ws = _batch(examples, tokenizer, 3.0)
    assert float(ws.max()) == pytest.approx(3.0)


# --------------------------------------------------------------------------
# validation
# --------------------------------------------------------------------------

def test_end_weight_below_one_is_rejected(examples, tokenizer):
    """A weight < 1 down-weights the only token that teaches stopping."""
    with pytest.raises(ValueError, match="end_weight must be >= 1.0"):
        _batch(examples, tokenizer, 0.5)


def test_sft_config_rejects_end_weight_below_one():
    with pytest.raises(ValueError, match="end_weight must be >= 1.0"):
        SFTConfig(end_weight=0.5)


def test_sft_config_accepts_the_experiment_value():
    assert SFTConfig(end_weight=3.0).end_weight == 3.0


def test_end_weight_is_serialised_into_the_config():
    assert SFTConfig(end_weight=3.0).to_dict()["end_weight"] == 3.0


# --------------------------------------------------------------------------
# the trade-off is reported, not hidden
# --------------------------------------------------------------------------

def test_end_share_reports_the_cost_of_upweighting(examples, tokenizer):
    _, ys1, ws1 = _batch(examples, tokenizer, 1.0)
    _, ys3, ws3 = _batch(examples, tokenizer, 3.0)
    a = end_share(ws1, ys1, tokenizer)
    b = end_share(ws3, ys3, tokenizer)

    # the end token carries more of the loss at weight 3
    assert b["end_weight_fraction"] > a["end_weight_fraction"]
    # and every other token's gradient shrinks, by n / sum(w)
    assert b["effective_lr_scale"] < 1.0
    assert a["effective_lr_scale"] == pytest.approx(1.0)
    assert 0.9 < b["effective_lr_scale"] < 1.0


def test_end_share_on_unweighted_batch_is_identity(tokenizer):
    ex = [InstructionExample([
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "hello"},
    ])]
    # one example, but the batch still has 8 rows, each with one end token
    _, ys, ws = _batch(ex, tokenizer, 1.0, batch_size=8)
    d = end_share(ws, ys, tokenizer)
    assert d["effective_lr_scale"] == 1.0
    assert d["end_targets"] == 8


def test_end_share_handles_no_end_tokens(examples, tokenizer):
    _, ys, _ = _batch(examples, tokenizer, 1.0)
    stripped = np.where(ys == tokenizer.special_id("<|end|>"), -1, ys)
    d = end_share(None, stripped, tokenizer)
    assert d["end_targets"] == 0


# --------------------------------------------------------------------------
# gradient behaviour: the weighting is mathematically correct
# --------------------------------------------------------------------------

def test_weighted_loss_matches_manual_weighted_mean(tokenizer):
    """loss = sum(w_i * CE_i) / sum(w_i), differentiated correctly.

    A naive implementation divides by the token count instead of the weight
    sum, which silently rescales the whole objective.
    """
    from boxz.engine.ops import cross_entropy_with_logits
    from boxz.engine.tensor import Tensor

    rng = np.random.default_rng(0)
    v, t = 11, 5
    logits = rng.normal(size=(1, t, v)).astype(np.float32)
    targets = np.array([[1, 2, 3, 4, 5]])
    end_id = 5
    ws = np.ones((1, t), dtype=np.float32)
    ws[0, -1] = 3.0

    loss = cross_entropy_with_logits(Tensor(logits.copy()), targets, weights=ws)

    # manual reference
    z = logits[0] - logits[0].max(axis=-1, keepdims=True)
    p = np.exp(z) / np.exp(z).sum(axis=-1, keepdims=True)
    ce = -np.log(p[np.arange(t), targets[0]])
    expected = float((ce * ws[0]).sum() / ws[0].sum())
    assert float(loss.data) == pytest.approx(expected, rel=1e-5)


def test_upweighting_touches_only_the_end_position_gradient(tokenizer):
    """Raising end_weight must change the gradient at the end position and
    leave the *relative* structure of the others intact."""
    from boxz.engine.ops import cross_entropy_with_logits
    from boxz.engine.tensor import Tensor

    rng = np.random.default_rng(1)
    v, t = 9, 4
    logits = rng.normal(size=(1, t, v)).astype(np.float32)
    targets = np.array([[1, 2, 3, 7]])

    grads = {}
    for w in (1.0, 3.0):
        ws = np.ones((1, t), dtype=np.float32)
        ws[0, -1] = w
        L = Tensor(logits.copy())
        L.requires_grad = True
        cross_entropy_with_logits(L, targets, weights=ws).backward()
        grads[w] = L.grad[0]

    # normalised shapes of the non-end positions are unchanged
    g1 = grads[1.0][:3] / np.abs(grads[1.0][:3]).sum()
    g3 = grads[3.0][:3] / np.abs(grads[3.0][:3]).sum()
    np.testing.assert_allclose(g1, g3, atol=1e-6)

    # the end position gains relative mass
    share1 = np.abs(grads[1.0][-1]).sum() / np.abs(grads[1.0]).sum()
    share3 = np.abs(grads[3.0][-1]).sum() / np.abs(grads[3.0]).sum()
    assert share3 > share1
