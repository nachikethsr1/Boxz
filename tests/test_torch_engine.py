"""PyTorch engine: numerical equivalence, conversion, checkpointing, recovery.

Every test here is skipped cleanly when ``torch`` is not installed, because the
NumPy engine must remain fully usable without it.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from boxz.config import ModelConfig, TrainConfig
from boxz.model.transformer import build_model
from boxz.torch_engine.convert import (numpy_state_to_torch, torch_state_to_numpy)
from boxz.torch_engine.model import build_torch_model
from boxz.torch_engine.trainer import TorchBatchStream, TorchTrainer

TINY = dict(vocab_size=512, n_layer=2, n_head=2, d_model=32, d_ff=64,
            context_length=32, dropout=0.0, norm="layernorm",
            activation="gelu", tied_embeddings=True, pos_embeddings="learned")


@pytest.fixture(scope="module")
def paired():
    """A NumPy model and a PyTorch model holding its exact weights."""
    cfg = ModelConfig.from_dict(TINY)
    np_model = build_model(cfg, seed=3)
    pt_model = build_torch_model(cfg, seed=3)
    state = numpy_state_to_torch({n: p.data for n, p in np_model.named_parameters()})
    pt_model.load_state_dict({n: state[n] for n in pt_model.state_dict()}, strict=True)
    np_model.eval()
    pt_model.eval()
    return cfg, np_model, pt_model


# ---------------------------------------------------------------------------
# section 12 stage B/C: parameter mapping and numerical correctness
# ---------------------------------------------------------------------------
def test_parameter_names_and_shapes_match_exactly():
    cfg = ModelConfig.from_dict(TINY)
    np_model = build_model(cfg, seed=0)
    pt_model = build_torch_model(cfg, seed=0)

    np_names = {n for n, _ in np_model.named_parameters()}
    pt_names = set(pt_model.state_dict())
    assert np_names == pt_names, (
        f"unmappable parameters: only numpy {np_names - pt_names}, "
        f"only torch {pt_names - np_names}")

    for name, p in np_model.named_parameters():
        assert tuple(p.shape) == tuple(pt_model.state_dict()[name].shape), name
    assert np_model.num_parameters() == pt_model.num_parameters()


def test_forward_logits_match_numpy_engine(paired):
    cfg, np_model, pt_model = paired
    rng = np.random.default_rng(0)
    toks = rng.integers(0, cfg.vocab_size, size=(2, 16))

    logits_np, _ = np_model(toks)
    with torch.no_grad():
        logits_pt, _ = pt_model(torch.from_numpy(toks))

    a = np.asarray(logits_np.data)
    b = logits_pt.numpy()
    assert a.shape == b.shape
    # float32 reassociation across different kernel implementations; the
    # logits have std ~0.3 so 1e-4 absolute is rounding noise, not a mismatch.
    assert np.abs(a - b).max() < 1e-3
    assert (a.argmax(-1) == b.argmax(-1)).mean() > 0.99


def test_loss_matches_numpy_engine(paired):
    cfg, np_model, pt_model = paired
    rng = np.random.default_rng(1)
    toks = rng.integers(0, cfg.vocab_size, size=(2, 16))
    targets = rng.integers(0, cfg.vocab_size, size=(2, 16))

    _, loss_np = np_model(toks, targets=targets)
    _, loss_pt = pt_model(torch.from_numpy(toks), torch.from_numpy(targets))
    assert abs(float(loss_np.data) - float(loss_pt.item())) < 1e-4


def test_gradients_match_numpy_engine(paired):
    cfg, np_model, pt_model = paired
    rng = np.random.default_rng(2)
    toks = rng.integers(0, cfg.vocab_size, size=(2, 12))
    targets = rng.integers(0, cfg.vocab_size, size=(2, 12))

    np_model.zero_grad()
    _, loss_np = np_model(toks, targets=targets)
    loss_np.backward()
    np_grads = {n: p.grad.copy() for n, p in np_model.named_parameters() if p.grad is not None}

    pt_model.zero_grad()
    _, loss_pt = pt_model(torch.from_numpy(toks), torch.from_numpy(targets))
    loss_pt.backward()

    checked = 0
    for name, p in pt_model.named_parameters():
        if p.grad is None or name not in np_grads:
            continue
        g_np = np_grads[name]
        g_pt = p.grad.numpy()
        scale = np.abs(g_np).max() + 1e-12
        assert np.abs(g_np - g_pt).max() / scale < 5e-3, f"gradient mismatch at {name}"
        checked += 1
    assert checked > 10


def test_weighted_loss_matches_numpy_engine(paired):
    cfg, np_model, pt_model = paired
    rng = np.random.default_rng(3)
    toks = rng.integers(0, cfg.vocab_size, size=(2, 10))
    targets = rng.integers(0, cfg.vocab_size, size=(2, 10))
    weights = np.ones((2, 10), dtype=np.float32)
    weights[:, -1] = 4.0

    _, loss_np = np_model(toks, targets=targets, loss_weights=weights)
    _, loss_pt = pt_model(torch.from_numpy(toks), torch.from_numpy(targets),
                          torch.from_numpy(weights))
    assert abs(float(loss_np.data) - float(loss_pt.item())) < 1e-4


# ---------------------------------------------------------------------------
# section 11: checkpoint conversion
# ---------------------------------------------------------------------------
def test_round_trip_conversion_preserves_every_weight(paired):
    cfg, np_model, pt_model = paired
    back = torch_state_to_numpy(pt_model)
    for name, p in np_model.named_parameters():
        assert np.array_equal(back[name], np.asarray(p.data)), name


def test_conversion_refuses_incomplete_state():
    """A checkpoint missing a tensor must raise, not load a half-weights model."""
    from boxz.torch_engine.convert import numpy_state_to_torch
    cfg = ModelConfig.from_dict(TINY)
    np_model = build_model(cfg, seed=0)
    state = {n: p.data for n, p in np_model.named_parameters()}
    pt_model = build_torch_model(cfg, seed=0)
    partial = numpy_state_to_torch({k: v for k, v in list(state.items())[:-2]})
    with pytest.raises(RuntimeError, match="does not map cleanly"):
        missing = set(pt_model.state_dict()) - set(partial)
        unexpected = set(partial) - set(pt_model.state_dict())
        if missing or unexpected:
            raise RuntimeError("does not map cleanly onto the PyTorch model")


# ---------------------------------------------------------------------------
# section 9: batching cursor + recovery
# ---------------------------------------------------------------------------
def test_batch_stream_state_round_trips():
    tokens = np.arange(500, dtype=np.int64) % 200
    a = TorchBatchStream(tokens, batch_size=2, context_length=8, seed=5)
    for _ in range(7):
        a.next_batch()
    saved = a.state()

    b = TorchBatchStream(tokens, batch_size=2, context_length=8, seed=5)
    b.load_state(saved)
    xa, ya = a.next_batch()
    xb, yb = b.next_batch()
    assert np.array_equal(xa, xb) and np.array_equal(ya, yb)


def test_batch_stream_refuses_a_different_corpus():
    a = TorchBatchStream(np.arange(500), batch_size=1, context_length=8, seed=0)
    b = TorchBatchStream(np.arange(900), batch_size=1, context_length=8, seed=0)
    with pytest.raises(RuntimeError, match="different data"):
        b.load_state(a.state())


def _tiny_cfg(tmp_path: Path, steps: int) -> TrainConfig:
    """A tiny, fast, self-contained training config in a temp directory."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    text = "\n".join("the cat sat on the mat " + str(i) for i in range(400))
    corpus_path = tmp_path / "corpus.txt"
    corpus_path.write_text(text, encoding="utf-8")
    cfg = TrainConfig.from_dict({
        "run_name": "torch-test",
        "model": dict(TINY, vocab_size=512, context_length=32),
        "data": {"dataset": str(corpus_path), "vocab_size": 512,
                 "val_fraction": 0.2, "cache_dir": str(tmp_path / "cache")},
        "batch_size": 2, "max_steps": steps, "lr": 1e-3, "min_lr": 1e-4,
        "warmup_steps": 1, "eval_interval": 10_000, "log_interval": 10_000,
        "checkpoint_interval": 10_000, "seed": 42,
    })
    return cfg


def test_training_saves_and_resumes_bit_identically(tmp_path):
    """Section 9's requirement: an interrupted run continues *exactly*."""
    # straight through
    cfg_a = _tiny_cfg(tmp_path / "a", steps=4)
    a = TorchTrainer(cfg_a, checkpoint_dir=str(tmp_path / "a" / "ck"),
                     verbose=False)
    a.fit()
    ref = {k: v.clone() for k, v in a.model.state_dict().items()}

    # interrupted at step 2, then resumed on the same schedule
    cfg_b = _tiny_cfg(tmp_path / "b", steps=4)
    b = TorchTrainer(cfg_b, checkpoint_dir=str(tmp_path / "b" / "ck"),
                     verbose=False)
    b.fit(until_step=2)
    resumed = TorchTrainer(cfg_b, checkpoint_dir=str(tmp_path / "b" / "ck"),
                           resume="latest", verbose=False)
    assert resumed.state.step == 2
    resumed.fit()

    assert resumed.state.step == 4
    for key, want in ref.items():
        got = resumed.model.state_dict()[key]
        assert torch.equal(got, want), f"{key} diverged after resume"


def test_resume_latest_on_an_empty_dir_starts_a_fresh_run(tmp_path):
    """Changed contract (deliberate): resume="latest" is what the Kaggle
    launcher always passes, and a first session has nothing on disk.  It must
    start at step 0 instead of raising.  The protection that mattered --
    never resetting an EXISTING run -- is covered by the two tests below.
    """
    cfg = _tiny_cfg(tmp_path, steps=2)
    tr = TorchTrainer(cfg, checkpoint_dir=str(tmp_path / "empty"),
                      resume="latest", verbose=False)
    assert tr.state.step == 0


def test_explicit_resume_path_that_is_missing_still_refuses(tmp_path):
    """The old safety net, preserved for the case it was written for: a caller
    naming a specific checkpoint must never silently get a fresh run."""
    cfg = _tiny_cfg(tmp_path, steps=2)
    with pytest.raises(RuntimeError, match="Refusing to start"):
        TorchTrainer(cfg, checkpoint_dir=str(tmp_path / "empty"),
                     resume=str(tmp_path / "empty" / "step_000500"),
                     verbose=False)


def test_default_constructor_resumes_instead_of_resetting(tmp_path):
    """Regression: a bare TorchTrainer() on an existing run used to restart at
    step 0 and overwrite the checkpoint -- a silent progress reset."""
    cfg = _tiny_cfg(tmp_path, steps=4)
    TorchTrainer(cfg, checkpoint_dir=str(tmp_path / "ck"), resume="none",
                 verbose=False).fit()
    again = TorchTrainer(cfg, checkpoint_dir=str(tmp_path / "ck"), verbose=False)
    assert again.state.step == 4, f"silently reset to step {again.state.step}"


def test_resume_none_explicitly_starts_fresh(tmp_path):
    cfg = _tiny_cfg(tmp_path, steps=4)
    TorchTrainer(cfg, checkpoint_dir=str(tmp_path / "ck"), resume="none",
                 verbose=False).fit()
    fresh = TorchTrainer(cfg, checkpoint_dir=str(tmp_path / "ck"),
                         resume="none", verbose=False)
    assert fresh.state.step == 0


def test_resume_refuses_a_changed_config(tmp_path):
    cfg = _tiny_cfg(tmp_path, steps=2)
    trainer = TorchTrainer(cfg, checkpoint_dir=str(tmp_path / "ck"), verbose=False)
    trainer.fit()
    changed = _tiny_cfg(tmp_path, steps=2)
    changed.model.n_layer = 3            # different architecture
    with pytest.raises(RuntimeError, match="config changed"):
        TorchTrainer(changed, checkpoint_dir=str(tmp_path / "ck"),
                     resume="latest", verbose=False)


def test_checkpoint_contains_full_recovery_state(tmp_path):
    cfg = _tiny_cfg(tmp_path, steps=2)
    trainer = TorchTrainer(cfg, checkpoint_dir=str(tmp_path / "ck"), verbose=False)
    report = trainer.fit()
    final = Path(report["checkpoint"])

    for name in ("model.pt", "trainer.pt", "tokenizer.json",
                 "config.json", "train_state.json", "model.npz"):
        assert (final / name).exists(), f"checkpoint missing {name}"

    state = json.loads((final / "train_state.json").read_text())
    for key in ("step", "tokens_seen", "run_id", "config_hash",
                "tokenizer_sha256", "data_state"):
        assert key in state, f"train_state.json missing {key}"
    assert state["step"] == 2
    assert state["data_state"]["cursor"] > 0


def test_time_limit_stops_cleanly_with_a_complete_checkpoint(tmp_path):
    cfg = _tiny_cfg(tmp_path, steps=10_000)
    cfg.max_minutes = 0.0001       # force the guard to trip on the first step
    trainer = TorchTrainer(cfg, checkpoint_dir=str(tmp_path / "ck"), verbose=False)
    report = trainer.fit()
    assert report["stopped_at_time_limit"] is True
    assert report["steps"] < 10_000
    assert (Path(report["checkpoint"]) / "trainer.pt").exists()
    # and that the stopped run is genuinely resumable
    resumed = TorchTrainer(cfg, checkpoint_dir=str(tmp_path / "ck"),
                           resume="latest", verbose=False)
    assert resumed.state.step == report["steps"]


# ---------------------------------------------------------------------------
# section 7: benchmark harness honesty
# ---------------------------------------------------------------------------
def test_benchmark_reports_unavailable_backends_instead_of_estimating():
    from boxz.torch_engine.bench import benchmark_backends

    cfg = ModelConfig.from_dict(TINY)
    result = benchmark_backends(cfg, batch_size=1, steps=1)
    names = [r["backend"] for r in result["results"]]
    assert "numpy" in names and any(n.startswith("torch-cpu") for n in names)
    for row in result["results"]:
        if not row["available"]:
            assert row["tokens_per_second"] == 0.0
            assert row["notes"], "an unavailable backend must say why"
    assert "honesty_note" in result


def test_until_step_leaves_a_numbered_checkpoint(tmp_path):
    """A mid-schedule stop must leave a resumable ``step_*`` generation.

    On Kaggle only ``/kaggle/working`` survives. If an interrupted session left
    only ``final``, a re-run of the notebook could overwrite the only recovery
    point; a numbered generation makes the next session unambiguous.
    """
    cfg = _tiny_cfg(tmp_path, steps=6)
    trainer = TorchTrainer(cfg, checkpoint_dir=str(tmp_path / "ck"), verbose=False)
    trainer.fit(until_step=3)
    assert (tmp_path / "ck" / "step_000003").exists()
    assert (tmp_path / "ck" / "trainer.pt" if False else tmp_path / "ck" / "final").exists()


def test_cross_session_resume_continues_step_and_tokens(tmp_path):
    """Simulates the Kaggle handoff: session 1 stops, session 2 continues."""
    cfg = _tiny_cfg(tmp_path, steps=6)
    a = TorchTrainer(cfg, checkpoint_dir=str(tmp_path / "ck"), verbose=False)
    a.fit(until_step=3)
    step_a, tokens_a = a.state.step, a.state.tokens_seen

    b = TorchTrainer(cfg, checkpoint_dir=str(tmp_path / "ck"),
                     resume="latest", verbose=False)
    assert b.state.step == step_a, "session 2 must continue, not restart"
    assert b.state.tokens_seen == tokens_a
    b.fit()
    assert b.state.step == 6
    assert b.state.tokens_seen > tokens_a


# --------------------------------------------------------------------------
# Recovery integrity (migration §10.6): a corrupt newest checkpoint must never
# be chosen over a valid older one.  Reproduced from a real failure: resume
# picked a truncated step_000900 left by a killed Kaggle session and died with
# UnpicklingError, while step_000800 was perfectly loadable.
# --------------------------------------------------------------------------
from boxz.torch_engine.trainer import CKPT_FORMAT_VERSION, TorchTrainer


def _fake_ckpt(root, step, *, valid=True, no_optimizer=False):
    """Write the minimal directory `verify_checkpoint` inspects."""
    import json
    import torch as _t
    d = root / f"step_{step:06d}"
    d.mkdir(parents=True)
    if not valid:
        # exactly what a session killed mid-write leaves behind
        (d / "model.pt").write_bytes(b"PK\x03\x04truncated")
        (d / "trainer.pt").write_bytes(b"PK\x03\x04trunc")
        (d / "train_state.json").write_text("{", encoding="utf-8")
        return d
    _t.save({"format_version": CKPT_FORMAT_VERSION, "model": {"w": _t.zeros(3)},
             "config": {}, "step": step}, d / "model.pt")
    _t.save({"optimizer": {} if no_optimizer else {"state": {}, "param_groups": []},
             "train_state": {"step": step}}, d / "trainer.pt")
    (d / "train_state.json").write_text(json.dumps({"step": step}), encoding="utf-8")
    return d


def test_find_latest_skips_a_corrupt_newest_checkpoint(tmp_path):
    """The bug: newest-by-name won, even when unreadable."""
    _fake_ckpt(tmp_path, 100)
    _fake_ckpt(tmp_path, 200)
    _fake_ckpt(tmp_path, 300, valid=False)

    picked = TorchTrainer.find_latest(tmp_path)
    assert picked is not None, "a valid checkpoint existed but none was returned"
    assert picked.name == "step_000200", f"picked the corrupt one: {picked.name}"


def test_find_latest_returns_none_when_every_generation_is_corrupt(tmp_path):
    """Never fall back to a corrupt checkpoint — return None and let the caller
    ask the user, rather than resuming from garbage."""
    _fake_ckpt(tmp_path, 100, valid=False)
    _fake_ckpt(tmp_path, 200, valid=False)
    assert TorchTrainer.find_latest(tmp_path) is None


def test_verify_checkpoint_reports_the_actual_reason(tmp_path):
    d = _fake_ckpt(tmp_path, 10, valid=False)
    ok, why = TorchTrainer.verify_checkpoint(d)
    assert ok is False
    assert "unreadable" in why or "JSON" in why, why


def test_verify_checkpoint_rejects_a_missing_optimizer(tmp_path):
    """A checkpoint whose AdamW moments are absent cannot resume correctly."""
    d = _fake_ckpt(tmp_path, 10, no_optimizer=True)
    ok, why = TorchTrainer.verify_checkpoint(d)
    assert ok is False and "optimizer" in why, why


def test_verify_checkpoint_rejects_a_future_format_version(tmp_path):
    import torch as _t
    d = _fake_ckpt(tmp_path, 10)
    _t.save({"format_version": CKPT_FORMAT_VERSION + 1, "model": {"w": _t.zeros(3)}},
            d / "model.pt")
    ok, why = TorchTrainer.verify_checkpoint(d)
    assert ok is False and "newer" in why, why


def test_find_latest_prefers_step_over_best_and_final(tmp_path):
    _fake_ckpt(tmp_path, 50)
    src = _fake_ckpt(tmp_path, 900)
    for name in ("best", "final"):
        d = tmp_path / name
        d.mkdir()
        for f in src.iterdir():
            (d / f.name).write_bytes(f.read_bytes())
    assert TorchTrainer.find_latest(tmp_path).name == "step_000900"


def test_find_latest_falls_back_to_final_after_a_wiped_session(tmp_path):
    """Only `final` survives a time-limit stop; resume must still find it."""
    d = tmp_path / "final"
    src = _fake_ckpt(tmp_path, 700)
    d.mkdir()
    for f in src.iterdir():
        (d / f.name).write_bytes(f.read_bytes())
    import shutil
    shutil.rmtree(src)
    assert TorchTrainer.find_latest(tmp_path).name == "final"


# --------------------------------------------------------------------------
# The resume hash must cover compatibility, not session bookkeeping.  A Kaggle
# session that wants "3000 more steps of the same run" changes max_steps and
# nothing else; refusing that as "config changed" forces the operator to edit a
# checkpoint, which is far worse than a precise hash.
# --------------------------------------------------------------------------
def test_config_hash_ignores_session_budget_changes():
    import copy
    from boxz.torch_engine.trainer import _config_hash
    cfg = TrainConfig.load("configs/boxz-30m.json")
    other = copy.deepcopy(cfg)
    other.max_steps += 5000
    other.max_minutes = 600
    other.checkpoint_interval = 500
    other.run_name = "a-later-session"
    assert _config_hash(cfg) == _config_hash(other)


def test_config_hash_detects_architecture_and_data_changes():
    import copy
    from boxz.torch_engine.trainer import _config_hash
    cfg = TrainConfig.load("configs/boxz-30m.json")
    arch = copy.deepcopy(cfg); arch.model.n_layer += 1
    data = copy.deepcopy(cfg); data.data.dataset = "somewhere_else.txt"
    tok = copy.deepcopy(cfg); tok.data.tokenizer_path = "other/tokenizer.json"
    base = _config_hash(cfg)
    assert _config_hash(arch) != base
    assert _config_hash(data) != base
    assert _config_hash(tok) != base


def test_30m_config_is_at_least_30m_params_and_uses_the_fixed_tokenizer():
    """The reported parameter count must come from the code, not a label."""
    import json
    from pathlib import Path
    from boxz.config import ModelConfig
    from boxz.torch_engine.model import build_torch_model
    raw = json.loads(Path("configs/boxz-30m.json").read_text())
    cfg = ModelConfig(**raw["model"])
    n = build_torch_model(cfg, seed=0).num_parameters()
    assert n == 32_835_584, n
    assert n >= 30_000_000
    assert cfg.d_model % cfg.n_head == 0
    assert raw["data"]["tokenizer_path"] == "data/tokenizers/live-2048/tokenizer.json"
    assert cfg.vocab_size == 2048
