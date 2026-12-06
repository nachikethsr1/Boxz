"""PyTorch inference: is the KV cache actually correct, and is it the same model?

Three properties, each of which has a real failure mode behind it:

1. **Cache == no cache.**  The cached decode path must produce the *same token
   ids* as recomputing the whole prefix every step.  This test caught a real
   bug during development: ``cache.length`` was never advanced, so every step
   overwrote position 0 and the two paths diverged (max |logit diff| 12.3
   instead of 1e-5).
2. **Cache == full forward.**  Per-position logits must match the plain
   forward pass to float32 tolerance.
3. **Torch == NumPy.**  Same checkpoint, same sampler, same seed, same text.
   The sampler is imported from the NumPy side precisely so a difference here
   can only be the model, never a re-implemented top-p.
"""

from __future__ import annotations

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from boxz.config import GenerationConfig, ModelConfig          # noqa: E402
from boxz.inference.sampler import SamplingParams              # noqa: E402
from boxz.torch_engine.convert import numpy_state_to_torch      # noqa: E402
from boxz.torch_engine.generate import (TorchGenerator, TorchKVCache,  # noqa: E402
                                        _forward_one_step)
from boxz.torch_engine.model import build_torch_model           # noqa: E402

CKPT = "checkpoints/live-sft5m/best"
_needs_ckpt = pytest.mark.skipif(
    not __import__("pathlib").Path(CKPT).exists(),
    reason=f"{CKPT} not present in this checkout")


@pytest.fixture(scope="module")
def tiny():
    """A small random-weight pair of models: fast, deterministic, no checkpoint."""
    from boxz.model.transformer import build_model
    from boxz.tokenizer.bpe import BPETokenizer
    cfg = ModelConfig(vocab_size=64, n_layer=2, n_head=2, d_model=32, d_ff=64,
                      context_length=16)
    np_model = build_model(cfg, np.random.default_rng(0))
    t_model = build_torch_model(cfg, seed=0)
    t_model.load_state_dict(numpy_state_to_torch(
        {k: v.data for k, v in np_model.named_parameters()}), strict=True)
    t_model.eval()

    class Tok:
        """Byte-ish stub tokenizer: no vocabulary needed to test the cache."""
        vocab_size = 64
        special_to_id = {"<|end|>": 63}

        def encode(self, text):    # deterministic, any text -> 6 ids in [0, 62]
            return [(ord(c) * 7 + i) % 63 for i, c in enumerate(text[:6])] or [1]

        def decode(self, ids, skip_special_tokens=True):
            return " ".join(str(i) for i in ids)

    return np_model, t_model, Tok()


def test_cache_matches_full_forward_on_the_prompt(tiny):
    _np, t_model, tok = tiny
    ids = tok.encode("abcdef")
    with torch.no_grad():
        full = t_model(torch.tensor([ids]))[0]
        cache = TorchKVCache.for_model(t_model, 1)
        step = _forward_one_step(t_model, torch.tensor([ids]), cache)
    assert cache.length == len(ids)
    assert float((full - step).abs().max()) < 1e-4


def test_cache_logits_match_full_forward_at_every_decoding_step(tiny):
    """The property that actually matters: position i must not depend on the
    cache having been advanced wrongly."""
    _np, t_model, tok = tiny
    seq = list(tok.encode("abcdef"))
    with torch.no_grad():
        cache = TorchKVCache.for_model(t_model, 1)
        _forward_one_step(t_model, torch.tensor([seq]), cache)
        for nxt in (5, 17, 31, 2):
            seq.append(nxt)
            # Both must predict the *same* (next) position: the incremental
            # step writes position len(seq)-1, and the full forward's last
            # position is len(seq)-1. Comparing against the previous step's
            # logits would be an off-by-one in the test, not in the cache.
            inc = _forward_one_step(t_model, torch.tensor([[nxt]]), cache)
            ref = t_model(torch.tensor([seq]))[0][0, -1]
            diff = float((ref - inc[0, -1]).abs().max())
            assert diff < 1e-4, f"diverged at length {len(seq)}: {diff}"
    assert cache.length == len(seq)


def test_cached_and_uncached_generation_produce_identical_ids(tiny):
    _np, t_model, tok = tiny
    gen = TorchGenerator(t_model, tok, stop_ids=[63])
    params = SamplingParams(temperature=0.7, top_k=8, top_p=0.9)
    a = gen.generate("hello world", max_new_tokens=12, params=params, seed=3)
    b = gen.generate("hello world", max_new_tokens=12, params=params, seed=3,
                     use_cache=False)
    assert a.ids == b.ids, "cached decode diverged from the uncached path"
    assert a.used_cache and not b.used_cache


def test_greedy_and_sampling_do_not_crash_and_respect_stop(tiny):
    _np, t_model, tok = tiny
    gen = TorchGenerator(t_model, tok, stop_ids=[63])
    g = gen.generate("x", max_new_tokens=8, params=SamplingParams(greedy=True))
    assert g.finish_reason in ("length", "stop", "context")
    assert g.tokens_generated <= 8


def test_context_overflow_is_reported_not_silently_truncated(tiny):
    _np, t_model, tok = tiny
    gen = TorchGenerator(t_model, tok, stop_ids=[])
    out = gen.generate("abcdef", max_new_tokens=40)   # ctx is only 16
    assert out.finish_reason == "context"
    assert out.tokens_generated <= 16


def test_cache_reports_its_real_memory_footprint(tiny):
    _np, t_model, _tok = tiny
    c = TorchKVCache.for_model(t_model, 1)
    # 2 * layers * B * H * ctx * Dh * 4 bytes
    expect = 2 * 2 * 1 * 2 * 16 * 16 * 4
    assert c.nbytes() == expect, (c.nbytes(), expect)


@_needs_ckpt
def test_torch_generation_matches_the_numpy_engine_on_a_real_checkpoint():
    """Cross-engine equivalence on trained weights, not random ones."""
    from boxz.inference.generator import generate_with_kv_cache
    from boxz.training.checkpoint import load_checkpoint

    ck = load_checkpoint(CKPT)
    gen = TorchGenerator.from_checkpoint(CKPT)
    cfg = GenerationConfig(max_new_tokens=24, temperature=0.5, top_k=20,
                           top_p=0.95, seed=7)
    params = SamplingParams(temperature=0.5, top_k=20, top_p=0.95)
    for prompt in ("<|user|>hi<|assistant|>", "<|user|>who are you?<|assistant|>"):
        n = generate_with_kv_cache(ck.model, ck.tokenizer, prompt, cfg)
        t = gen.generate(prompt, max_new_tokens=24, params=params, seed=7)
        assert n.text == t.text, (prompt, n.text[:60], t.text[:60])


# --------------------------------------------------------------------------
# Pre-training gate: the tokenizer must be the ONE the checkpoints were trained
# with.  A fresh Kaggle clone has no data/processed cache; without a committed
# tokenizer, prepare_dataset silently RETRAINS one with the same vocab size and
# different ids (verified: sha a75f6d73 vs bc28e7e4), so the corpus is encoded
# with a vocabulary the model has never seen.
# --------------------------------------------------------------------------
TOKENIZER = "data/tokenizers/live-2048/tokenizer.json"


def test_committed_tokenizer_exists():
    from pathlib import Path
    assert Path(TOKENIZER).exists(), (
        f"{TOKENIZER} is missing. It is committed deliberately: a retrained 2048-token "
        "BPE produces different ids for the same text.")


def test_committed_tokenizer_matches_its_manifest():
    import hashlib
    import json
    from pathlib import Path
    man = json.loads(Path("data/tokenizers/live-2048/manifest.json").read_text())
    got = hashlib.sha256(Path(TOKENIZER).read_bytes()).hexdigest()
    assert got == man["sha256"], "tokenizer.json changed without updating the manifest"


def test_committed_tokenizer_special_ids_are_frozen():
    from boxz.tokenizer.bpe import BPETokenizer
    tok = BPETokenizer.load(TOKENIZER)
    assert tok.vocab_size == 2048
    for name, idx in {"<pad>": 0, "<bos>": 2, "<eos>": 3, "<|user|>": 4,
                      "<|assistant|>": 5, "<|system|>": 6, "<|end|>": 7}.items():
        assert tok.special_id(name) == idx, name


def test_every_live_config_points_at_the_committed_tokenizer():
    """The exact bug this fixes: boxz-live-8m.json shipped tokenizer_path=None."""
    import json
    from pathlib import Path
    for name in ("boxz-live-8m.json", "boxz-live-5m.json", "kaggle-8m.json"):
        cfg = json.loads((Path("configs") / name).read_text())
        assert cfg["data"]["tokenizer_path"] == TOKENIZER, name


def test_committed_tokenizer_reproduces_the_recorded_corpus():
    """The committed tokenizer is unchanged; the corpus it encodes is not.

    This test used to pin ``1,643,060 / 50,817`` train/val tokens.  Those
    numbers were an artefact of the pre-Patch-4 pipeline, which collapsed
    indentation and de-duplicated lines corpus-wide before tokenising.  Pinning
    them would pin the corruption, so the assertion is now on the invariant
    that actually matters: the *tokenizer* reproduces a tokenisation
    deterministically, and the corpus it is given is the pipeline's own output.

    The historical figures remain reproducible with
    ``clean_text(..., line_dedupe=True)`` plus ``document_split=False``.
    """
    from boxz.config import DataConfig
    from boxz.data.corpus import prepare_dataset
    cfg = DataConfig(dataset="data/processed/live_corpus.txt", vocab_size=2048,
                     val_fraction=0.03, cache_dir="/tmp/boxz_tokenizer_gate",
                     tokenizer_path=TOKENIZER)
    corpus, tok = prepare_dataset(cfg, verbose=False)
    # Same tokenizer, same result on a re-run.
    again, _ = prepare_dataset(cfg, tokenizer=tok, verbose=False)
    assert corpus.n_tokens("train") == again.n_tokens("train")
    assert corpus.n_tokens("val") == again.n_tokens("val")
    # Both sides are non-empty and the documented split method was used.
    assert corpus.n_tokens("train") > 0
    assert corpus.n_tokens("val") > 0
    assert corpus.stats.split_method == "document"
    assert corpus.stats.split_version == 2
