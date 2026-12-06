"""The learning-rate schedule must complete the shape it claims.

The defect this file exists for is in `checkpoints/boxz-30m-step400/config.json`:

    max_steps     = 400
    warmup_steps  = 500

The run stopped at step 399 -- ``step < max_steps``, so the last step taken was
399 -- while still inside warmup.  The learning rate at that point was
``400/500 = 80%`` of the peak, so:

* the learning rate never reached its intended peak (4e-4),
* cosine decay never began,
* ``min_lr`` (4e-5) was never reached.

Nothing raised.  The history in the checkpoint proves it: the logged lr climbs
linearly ``4e-06, 8e-06, ... 3.2e-04`` and stops there.

These tests pin the schedule's shape, the validation that now rejects that
combination, and the arithmetic of resume.  They never start training.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from boxz.config import TrainConfig
from boxz.engine.optim import DECAYING_MODES, LRSchedule
from boxz.training.preflight import check_lr_schedule

ROOT = Path(__file__).resolve().parents[1]
CONFIGS = ROOT / "configs"
#: The historical run whose schedule is broken.  Read, never written.
DEFECTIVE_RUN = ROOT / "checkpoints" / "boxz-30m-step400" / "config.json"
#: The corrected replacement for that run.
CORRECTED = CONFIGS / "boxz-30m-step400-corrected.json"


# --------------------------------------------------------------- helpers
def _schedule(**kw) -> LRSchedule:
    base = dict(mode="cosine", lr=4e-4, min_lr=4e-5, warmup_steps=50, max_steps=1000)
    base.update(kw)
    return LRSchedule(**base)


def _all_configs() -> list:
    paths = sorted(CONFIGS.glob("*.json"))
    return [(p, json.loads(p.read_text())) for p in paths
            if "max_steps" in json.loads(p.read_text())]


# ------------------------------------------------- 1. warmup reaches its peak
def test_warmup_reaches_the_peak_learning_rate():
    """The rate at the last warmup step is the configured peak, and no lower."""
    s = _schedule(warmup_steps=50, max_steps=1000)
    # Warmup covers steps 0..warmup_steps-1; the peak is reached at the last one.
    assert s.get(49) == pytest.approx(4e-4), "warmup did not reach the peak"
    assert s.get(50) == pytest.approx(4e-4), "the first post-warmup step dropped off peak"


def test_warmup_is_monotonic_and_starts_small():
    s = _schedule(warmup_steps=50, max_steps=1000)
    rates = [s.get(i) for i in range(50)]
    assert rates == sorted(rates), "warmup is not monotonically increasing"
    assert rates[0] < rates[-1]
    assert rates[0] == pytest.approx(4e-4 * 1 / 50)


def test_the_defective_schedule_never_reached_its_peak():
    """The measured numbers from the broken run, so the bug cannot come back."""
    # Constructed directly rather than through __post_init__, because that now
    # rejects it -- the *arithmetic* is what this test pins.
    s = LRSchedule.__new__(LRSchedule)
    s.mode, s.lr, s.min_lr, s.warmup_steps, s.max_steps = "cosine", 4e-4, 4e-5, 500, 400
    last_step_taken = s.max_steps - 1            # the loop is `while step < max_steps`
    assert s.get(last_step_taken) == pytest.approx(3.2e-4)
    assert s.get(last_step_taken) < s.at_peak(), \
        "the run ended below the peak, which is the whole defect"
    assert s.get(last_step_taken) != pytest.approx(s.min_lr)


# ------------------------------------------------------- 2. cosine decay begins
def test_cosine_decay_begins_after_warmup():
    s = _schedule(warmup_steps=50, max_steps=1000)
    peak = s.get(50)
    first_decay = s.get(51)
    assert first_decay < peak, "the rate did not fall on the first decay step"
    # ...and it keeps falling, all the way to the end.
    tail = [s.get(i) for i in range(50, 1000, 50)]
    assert tail == sorted(tail, reverse=True), "cosine decay is not monotonic"
    assert s.get(999) < s.get(600) < s.get(500)


def test_cosine_shape_matches_the_formula():
    s = _schedule(warmup_steps=50, max_steps=1000)
    for step in (51, 200, 500, 700, 999):
        progress = (step - 50) / (1000 - 50)
        expected = 4e-5 + 0.5 * (4e-4 - 4e-5) * (1.0 + math.cos(math.pi * progress))
        assert s.get(step) == pytest.approx(expected, rel=1e-12), step


# --------------------------------------- 3. the final learning rate is correct
def test_the_final_lr_matches_the_documented_schedule():
    """The documented end-of-run rate for a decaying schedule is ``min_lr``.

    The last *update* is one decay increment above it -- ``get`` is read before
    the step is taken, so ``get(max_steps)`` never runs.  That is stated in the
    class docstring and asserted here rather than glossed over.
    """
    s = _schedule(warmup_steps=50, max_steps=1000)
    assert s.at_end_of_run() == pytest.approx(4e-5)
    assert s.get(1000) == pytest.approx(4e-5), "the schedule at max_steps is min_lr"
    last_update = s.get(999)
    assert last_update > s.at_end_of_run()
    # The gap is one increment, not a meaningful shortfall.
    assert last_update - s.at_end_of_run() < 1e-6


def test_a_flat_schedule_documents_lr_as_its_final_rate():
    s = LRSchedule(mode="constant", lr=1e-3, min_lr=1e-4,
                   warmup_steps=10, max_steps=100)
    assert s.at_end_of_run() == pytest.approx(1e-3)
    assert s.get(50) == pytest.approx(1e-3)


# ------------------------------------------------ 4. short runs are still valid
@pytest.mark.parametrize("warmup,max_steps", [(1, 2), (1, 3), (2, 3), (0, 1), (5, 10)])
def test_a_short_run_has_a_valid_schedule(warmup, max_steps):
    s = _schedule(warmup_steps=warmup, max_steps=max_steps)
    assert s.problems() == []
    rates = [s.get(i) for i in range(max_steps)]
    assert all(r > 0 for r in rates), rates
    # Warmup finishes inside the run and decay still has room.
    assert s.get(max_steps - 1) <= s.at_peak()


def test_zero_warmup_starts_at_the_peak():
    s = _schedule(warmup_steps=0, max_steps=100)
    assert s.get(0) == pytest.approx(4e-4)
    assert s.problems() == []


# ------------------------------------------------- 5. resume uses the global step
def test_resume_uses_the_global_step_not_a_local_one():
    """A resumed run must continue the schedule where it stopped."""
    s = _schedule(warmup_steps=50, max_steps=1000)
    # What the trainer does: restore the global step, then index the schedule.
    resumed_at = 400
    assert s.get(resumed_at) == pytest.approx(
        4e-5 + 0.5 * (4e-4 - 4e-5) * (1.0 + math.cos(math.pi * (400 - 50) / 950)))
    # A run restarted from step 0 would redo warmup and take a rate ~35x too
    # small; continuing on the global step is what avoids that.
    assert s.get(resumed_at) > s.get(0) * 30
    assert s.get(resumed_at) > s.get(s.max_steps - 1)


def test_resume_restores_max_steps_from_the_checkpoint():
    s = _schedule(warmup_steps=50, max_steps=1000)
    s.set_max_steps(2000)
    assert s.max_steps == 2000
    # Longer run, same warmup: the decay span stretched with it.
    assert s.get(1000) > 4e-5


def test_resume_rejects_a_checkpoint_that_would_break_the_schedule():
    s = _schedule(warmup_steps=500, max_steps=1000)
    with pytest.raises(ValueError, match="warmup_steps"):
        s.set_max_steps(400)
    assert s.max_steps == 1000, "a rejected change must not be applied"


def test_trainer_restore_goes_through_the_validated_setter():
    """The trainer must not assign schedule.max_steps directly."""
    source = (ROOT / "boxz" / "training" / "trainer.py").read_text()
    assert "schedule.set_max_steps(" in source
    assert "schedule.max_steps =" not in source, \
        "a direct assignment would bypass validation"


# ------------------------------------------- 6. invalid configurations fail clearly
@pytest.mark.parametrize("kwargs,needle", [
    (dict(warmup_steps=500, max_steps=400), "exceeds max_steps"),
    (dict(warmup_steps=-1), "warmup_steps must be a non-negative integer"),
    (dict(max_steps=0), "max_steps must be a positive integer"),
    (dict(max_steps=-5), "max_steps must be a positive integer"),
    (dict(lr=0.0), "lr must be finite and > 0"),
    (dict(lr=-1e-4), "lr must be finite and > 0"),
    (dict(lr=float("nan")), "lr must be finite and > 0"),
    (dict(lr=float("inf")), "lr must be finite and > 0"),
    (dict(min_lr=-1e-5), "min_lr must be finite and >= 0"),
    (dict(min_lr=1e-3), "must not exceed lr"),
    (dict(min_lr=4e-4), "would not decay at all"),
    (dict(mode="exponential"), "unknown schedule mode"),
    (dict(warmup_steps=2.5), "warmup_steps must be a non-negative integer"),
    (dict(max_steps=True), "max_steps must be a positive integer"),
])
def test_an_invalid_schedule_fails_with_a_useful_message(kwargs, needle):
    with pytest.raises(ValueError) as exc:
        _schedule(**kwargs)
    assert needle in str(exc.value), str(exc.value)


def test_every_problem_is_reported_at_once():
    """A config with several faults names them all, not just the first."""
    with pytest.raises(ValueError) as exc:
        LRSchedule(mode="cosine", lr=-1.0, min_lr=5.0,
                   warmup_steps=900, max_steps=100)
    text = str(exc.value)
    assert "lr must be finite and > 0" in text
    assert "warmup_steps (900) exceeds max_steps (100)" in text
    assert text.count(";") >= 2


def test_warmup_using_the_whole_run_is_fatal_even_without_decay():
    """`warmup == max_steps` is allowed; `warmup > max_steps` never is."""
    # Equal is degenerate but coherent: the peak is reached on the last step.
    s = _schedule(warmup_steps=1000, max_steps=1000)
    assert s.problems() == []
    assert s.warnings(), "a run with no decay phase must say so"
    assert s.get(999) == pytest.approx(4e-4)
    # One step more of warmup and the run ends before the peak.
    with pytest.raises(ValueError, match="exceeds max_steps"):
        _schedule(warmup_steps=1001, max_steps=1000)


def test_a_constant_schedule_may_hold_lr_and_min_lr_equal():
    """Documented exception: `constant` never uses min_lr, so equality is fine."""
    s = LRSchedule(mode="constant", lr=1e-3, min_lr=1e-3,
                   warmup_steps=10, max_steps=100)
    assert s.problems() == []
    assert s.get(50) == pytest.approx(1e-3)


def test_preflight_rejects_the_historical_defect():
    cfg = json.loads(DEFECTIVE_RUN.read_text())
    check = check_lr_schedule(cfg)
    assert not check.ok
    assert "warmup_steps (500) exceeds max_steps (400)" in check.detail


def test_preflight_accepts_the_corrected_config():
    cfg = json.loads(CORRECTED.read_text())
    check = check_lr_schedule(cfg)
    assert check.ok, check.detail
    assert "warmup 50 of 1000" in check.detail


# ------------------------------------- 7. existing valid schedules are unchanged
def test_every_shipped_config_has_a_coherent_schedule():
    configs = _all_configs()
    assert len(configs) >= 15, "the config set shrank unexpectedly"
    for path, cfg in configs:
        s = LRSchedule(mode=cfg.get("schedule") or "cosine", lr=cfg["lr"],
                       min_lr=cfg["min_lr"], warmup_steps=cfg["warmup_steps"],
                       max_steps=cfg["max_steps"])
        assert s.problems() == [], f"{path.name}: {s.problems()}"
        assert s.at_peak() == pytest.approx(cfg["lr"])


def test_the_lr_arithmetic_is_unchanged_for_an_existing_config():
    """The 30M full-run config keeps the exact curve it always had."""
    cfg = json.loads((CONFIGS / "boxz-30m.json").read_text())
    s = LRSchedule(mode=cfg["schedule"], lr=cfg["lr"], min_lr=cfg["min_lr"],
                   warmup_steps=cfg["warmup_steps"], max_steps=cfg["max_steps"])
    # Reference values computed by hand from the cosine formula.
    assert s.get(0) == pytest.approx(8e-7)
    assert s.get(499) == pytest.approx(4e-4)
    assert s.get(10250) == pytest.approx(
        4e-5 + 0.5 * 3.6e-4 * (1 + math.cos(math.pi * (10250 - 500) / 19500)))
    assert s.get(19999) < s.get(15000) < s.get(10000)
    assert s.get(20000) == pytest.approx(4e-5)


def test_the_corrected_config_replaces_the_broken_one_coherently():
    cfg = json.loads(CORRECTED.read_text())
    s = LRSchedule(mode=cfg["schedule"], lr=cfg["lr"], min_lr=cfg["min_lr"],
                   warmup_steps=cfg["warmup_steps"], max_steps=cfg["max_steps"])
    assert cfg["max_steps"] == 1000, "the corrected run must outlast its warmup"
    assert cfg["warmup_steps"] < cfg["max_steps"]
    assert s.get(cfg["warmup_steps"] - 1) == pytest.approx(s.at_peak())
    assert s.get(cfg["max_steps"] - 1) < s.get(cfg["warmup_steps"] + 100)
    # Peak to min is the documented 10x, matching the rest of the 30M family.
    assert s.at_peak() / s.at_end_of_run() == pytest.approx(10.0)


def test_the_historical_checkpoint_is_preserved_untouched():
    """The broken run is evidence; the fix must not rewrite it."""
    cfg = json.loads(DEFECTIVE_RUN.read_text())
    assert cfg["max_steps"] == 400
    assert cfg["warmup_steps"] == 500
    state = json.loads((DEFECTIVE_RUN.parent / "train_state.json").read_text())
    assert state["step"] == 400
    lrs = [h["lr"] for h in state["history"] if "lr" in h]
    assert lrs and max(lrs) == pytest.approx(3.2e-4), \
        "the recorded history must still show the run ending below peak"


def test_config_round_trips_through_train_config():
    cfg = TrainConfig.load(CORRECTED)
    assert cfg.max_steps == 1000
    assert cfg.warmup_steps == 50
    s = LRSchedule(mode=cfg.schedule, lr=cfg.lr, min_lr=cfg.min_lr,
                   warmup_steps=cfg.warmup_steps, max_steps=cfg.max_steps)
    assert s.problems() == []


def test_declining_modes_are_the_ones_that_use_min_lr():
    for mode in DECAYING_MODES:
        s = LRSchedule(mode=mode, lr=1e-3, min_lr=1e-4,
                       warmup_steps=10, max_steps=100)
        assert s.decays
        assert s.get(100) == pytest.approx(1e-4)
