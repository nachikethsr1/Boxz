"""Pruning of intermediate step checkpoints.

An earlier version of the pilot wrote a full checkpoint (weights plus two Adam
moments, ~744 MB at 8.1M parameters) every 65 steps.  It filled a 21 GB disk at
step 880 and died with ``OSError: [Errno 28] No space left on device``, leaving a
half-written directory behind.  Retention is what makes a long run fit.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from boxz.training.sft import SFTConfig, InstructionTuner


def _fake_out(tmp_path: Path, steps) -> Path:
    out = tmp_path / "run"
    out.mkdir()
    for s in steps:
        (out / f"step_{s}").mkdir()
        (out / f"step_{s}" / "model.npz").write_bytes(b"x")
    for name in ("best", "final"):
        (out / name).mkdir()
        (out / name / "model.npz").write_bytes(b"x")
    return out


def _tuner(out: Path) -> InstructionTuner:
    t = InstructionTuner.__new__(InstructionTuner)   # no checkpoint load
    t.out = out
    return t


def test_default_keeps_no_step_checkpoints():
    assert SFTConfig().keep_step_checkpoints == 0


def test_prune_keeps_only_the_newest_n(tmp_path):
    out = _fake_out(tmp_path, [65, 130, 195, 260])
    _tuner(out)._prune_step_checkpoints(2)
    remaining = sorted(d.name for d in out.iterdir() if d.is_dir())
    assert remaining == ["best", "final", "step_195", "step_260"]


def test_prune_numeric_not_lexicographic(tmp_path):
    """``step_1000`` must count as newer than ``step_990``.

    Sorting the directory names as strings would put step_1000 first and delete
    the genuinely newest checkpoint.
    """
    out = _fake_out(tmp_path, [99, 990, 1000, 1010])
    _tuner(out)._prune_step_checkpoints(1)
    remaining = sorted(d.name for d in out.iterdir() if d.is_dir())
    assert "step_1010" in remaining
    assert "step_1000" not in remaining


def test_best_and_final_are_never_pruned(tmp_path):
    out = _fake_out(tmp_path, [10, 20, 30])
    _tuner(out)._prune_step_checkpoints(0)
    names = {d.name for d in out.iterdir() if d.is_dir()}
    assert "best" in names and "final" in names
    assert not any(n.startswith("step_") for n in names)


def test_prune_is_a_noop_when_under_limit(tmp_path):
    out = _fake_out(tmp_path, [10, 20])
    _tuner(out)._prune_step_checkpoints(5)
    assert len([d for d in out.iterdir() if d.name.startswith("step_")]) == 2


def test_prune_handles_empty_output_dir(tmp_path):
    out = tmp_path / "run"
    out.mkdir()
    _tuner(out)._prune_step_checkpoints(3)   # must not raise
    assert list(out.iterdir()) == []


def test_configurable_in_sft_config():
    assert SFTConfig(keep_step_checkpoints=2).keep_step_checkpoints == 2
