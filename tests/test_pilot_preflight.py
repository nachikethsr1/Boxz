"""Patch 7: the pilot must not start on a broken premise.

A preflight that always passes is worse than none, because it manufactures
confidence.  These tests prove the gate actually blocks each failure it claims
to detect.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from boxz.training.preflight import check_pilot

CFG_PATH = Path("configs/pilot-conv-5m.json")


def _cfg() -> dict:
    return json.loads(CFG_PATH.read_text(encoding="utf-8"))


def _failed(result) -> set:
    return {c.name for c in result.checks if not c.ok}


def test_the_real_pilot_config_passes():
    r = check_pilot(_cfg())
    assert r.ok, f"the shipped pilot config fails its own preflight: {r.problems}"


def test_missing_checkpoint_is_caught():
    cfg = {**_cfg(), "base_checkpoint": "checkpoints/does-not-exist/best"}
    r = check_pilot(cfg)
    assert not r.ok
    assert "base_checkpoint" in _failed(r)


def test_wrong_parameter_count_is_caught():
    """A config claiming a different model size must not silently train."""
    cfg = {**_cfg(), "expected_parameters": 1}
    r = check_pilot(cfg)
    assert not r.ok
    assert "parameter_count" in _failed(r)


def test_missing_dataset_is_caught():
    cfg = {**_cfg(), "dataset": "data/sources/nope.jsonl"}
    r = check_pilot(cfg)
    assert not r.ok
    assert "dataset_parses" in _failed(r)


def test_stale_corpus_cache_is_caught():
    """The v1 cache is the corrupted one; a pilot must refuse it."""
    cfg = {**_cfg(),
           "corpus_stats": "data/processed/live_corpus_v2048_4130426/corpus_stats.json"}
    r = check_pilot(cfg)
    assert not r.ok
    assert "corpus_is_rebuilt" in _failed(r)


def test_missing_corpus_stats_is_caught():
    cfg = {**_cfg(), "corpus_stats": "data/processed/none.jsonl"}
    r = check_pilot(cfg)
    assert not r.ok
    assert "corpus_is_rebuilt" in _failed(r)


def test_warmup_longer_than_run_is_caught():
    cfg = {**_cfg(), "warmup_steps": 99999}
    r = check_pilot(cfg)
    assert not r.ok
    assert "lr_schedule" in _failed(r)


def test_budget_mismatch_is_caught():
    """Steps must agree with the token budget; the two are easy to desync."""
    cfg = {**_cfg(), "steps": 10}
    r = check_pilot(cfg)
    assert not r.ok
    assert "token_budget" in _failed(r)


def test_budget_arithmetic_is_the_documented_one():
    cfg = _cfg()
    expected = cfg["batch_size"] * cfg["context_length"] * cfg["steps"]
    assert abs(expected - cfg["token_budget"]) / cfg["token_budget"] < 0.05


def test_context_is_the_model_context():
    """Training at a longer sequence than the checkpoint learned would index
    past its positional table."""
    cfg = _cfg()
    assert cfg["context_length"] == 192
    assert cfg["max_length"] == cfg["context_length"]


def test_end_weight_is_the_experimental_value_not_the_default():
    cfg = _cfg()
    assert cfg["end_weight"] >= 1.0


def test_protocol_declares_success_and_failure_criteria():
    """A pilot with no stated failure condition cannot fail, which is useless."""
    p = _cfg()["protocol"]
    assert p["success_criteria"] and p["failure_criteria"]
    assert any("termination" in c for c in p["success_criteria"])
    assert p["non_claims"], "the pilot must state what it does not claim"


def test_pilot_does_not_target_a_historical_checkpoint():
    cfg = _cfg()
    out = cfg["out_dir"]
    for protected in ("checkpoints/live-5m", "checkpoints/live-sft5m",
                      "checkpoints/boxz-30m-step400", "checkpoints/term3-5m"):
        assert not out.startswith(protected), f"pilot would overwrite {protected}"
