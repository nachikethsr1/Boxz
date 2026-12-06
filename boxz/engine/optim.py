"""Optimisers and learning-rate schedules (implemented from scratch)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from .layers import Parameter

__all__ = [
    "Optimizer",
    "SGD",
    "AdamW",
    "clip_grad_norm_",
    "LRSchedule",
]


class Optimizer:
    def __init__(self, parameters: Sequence[Parameter]) -> None:
        self.params: List[Parameter] = list(parameters)
        self.step_count = 0
        self.lr = 0.0

    def zero_grad(self) -> None:
        for p in self.params:
            p.grad = None

    def step(self) -> None:  # pragma: no cover
        raise NotImplementedError

    def state_dict(self) -> Dict[str, object]:  # pragma: no cover
        raise NotImplementedError

    def load_state_dict(self, state: Dict[str, object]) -> None:  # pragma: no cover
        raise NotImplementedError


def clip_grad_norm_(params: Sequence[Parameter], max_norm: float) -> float:
    """Clip gradients by global L2 norm in place.  Returns the pre-clip norm."""
    total = 0.0
    for p in params:
        g = p.grad
        if g is None:
            continue
        total += float(np.sum(np.square(g.astype(np.float64))))
    norm = math.sqrt(total)
    if max_norm > 0 and norm > max_norm:
        scale = np.float32(max_norm / (norm + 1e-6))
        for p in params:
            g = p.grad
            if g is not None:
                g *= scale
    return norm


class SGD(Optimizer):
    def __init__(self, parameters: Sequence[Parameter], lr: float = 1e-3, momentum: float = 0.9) -> None:
        super().__init__(parameters)
        self.lr = lr
        self.momentum = momentum
        self.velocity = [np.zeros_like(p.data) for p in self.params]

    def step(self) -> None:
        for p, v in zip(self.params, self.velocity):
            g = p.grad
            if g is None:
                continue
            v *= self.momentum
            v += g
            p.data -= np.float32(self.lr) * v
        self.step_count += 1

    def state_dict(self) -> Dict[str, object]:
        return {"lr": self.lr, "momentum": self.momentum, "step": self.step_count,
                "velocity": [v.copy() for v in self.velocity]}

    def load_state_dict(self, state: Dict[str, object]) -> None:
        self.lr = state["lr"]  # type: ignore[assignment]
        self.momentum = state["momentum"]  # type: ignore[assignment]
        self.step_count = state["step"]  # type: ignore[assignment]
        self.velocity = [np.array(v, copy=True) for v in state["velocity"]]  # type: ignore[arg-type]


class AdamW(Optimizer):
    """Adam with decoupled weight decay (Loshchilov & Hutter, 2019).

    Matches the reference formulation used by most modern transformer trainers:
    m, v are bias-corrected, the update is lr * m_hat / (sqrt(v_hat) + eps),
    and weight decay is applied directly to the parameter (``p -= lr * wd * p``).
    """

    def __init__(
        self,
        parameters: Sequence[Parameter],
        lr: float = 3e-4,
        betas: Tuple[float, float] = (0.9, 0.95),
        eps: float = 1e-8,
        weight_decay: float = 0.1,
        grad_clip: Optional[float] = 1.0,
    ) -> None:
        super().__init__(parameters)
        self.lr = lr
        self.betas = betas
        self.eps = eps
        self.weight_decay = weight_decay
        self.grad_clip = grad_clip
        self.m = [np.zeros_like(p.data) for p in self.params]
        self.v = [np.zeros_like(p.data) for p in self.params]
        self.last_grad_norm: Optional[float] = None

    def step(self) -> None:
        if self.grad_clip:
            self.last_grad_norm = clip_grad_norm_(self.params, self.grad_clip)
        self.step_count += 1
        b1, b2 = self.betas
        lr = np.float32(self.lr)
        bc1 = np.float32(1.0 - b1 ** self.step_count)
        bc2 = np.float32(1.0 - b2 ** self.step_count)
        wd = np.float32(self.weight_decay)
        one_minus_b1 = np.float32(1.0 - b1)
        one_minus_b2 = np.float32(1.0 - b2)
        eps = np.float32(self.eps)
        for p, m, v in zip(self.params, self.m, self.v):
            g = p.grad
            if g is None:
                continue
            # Written with in-place updates: Adam touches every parameter twice
            # per step, so temporaries here cost real milliseconds.
            m *= np.float32(b1)
            m += one_minus_b1 * g
            v *= np.float32(b2)
            g2 = g * g
            v += one_minus_b2 * g2
            m_hat = m / bc1
            v_hat = v / bc2
            upd = m_hat / (np.sqrt(v_hat) + eps)
            if wd > 0:
                upd += wd * p.data
            p.data -= lr * upd

    def state_dict(self) -> Dict[str, object]:
        return {
            "lr": self.lr,
            "betas": self.betas,
            "eps": self.eps,
            "weight_decay": self.weight_decay,
            "grad_clip": self.grad_clip,
            "step": self.step_count,
            "m": [a.copy() for a in self.m],
            "v": [a.copy() for a in self.v],
        }

    def load_state_dict(self, state: Dict[str, object]) -> None:
        self.lr = state["lr"]  # type: ignore[assignment]
        self.betas = tuple(state["betas"])  # type: ignore[assignment]
        self.eps = state["eps"]  # type: ignore[assignment]
        self.weight_decay = state["weight_decay"]  # type: ignore[assignment]
        self.grad_clip = state["grad_clip"]  # type: ignore[assignment]
        self.step_count = state["step"]  # type: ignore[assignment]
        self.m = [np.array(a, copy=True) for a in state["m"]]  # type: ignore[arg-type]
        self.v = [np.array(a, copy=True) for a in state["v"]]  # type: ignore[arg-type]


#: Schedule modes that decay to ``min_lr`` after warmup.
DECAYING_MODES = ("cosine", "linear")
#: Schedule modes that warm up and then hold ``lr``.  These are the only modes
#: for which ``min_lr`` is not used, so they are the only ones allowed to leave
#: it equal to ``lr``.
FLAT_MODES = ("constant",)
SCHEDULE_MODES = DECAYING_MODES + FLAT_MODES


def _is_int(value: object) -> bool:
    """True for a genuine integer, excluding bool (which is an int in Python)."""
    return isinstance(value, int) and not isinstance(value, bool)


@dataclass
class LRSchedule:
    """Learning-rate schedule shared by all training runs.

    Modes
    -----
    ``cosine``  : linear warmup, then cosine decay to ``min_lr``.
    ``linear``  : linear warmup, then linear decay to ``min_lr``.
    ``constant``: linear warmup, then flat ``lr``.

    Step counting
    -------------
    ``get(step)`` is called *before* the step is taken, with ``step`` counting
    from 0 (``Trainer.train_step`` reads ``self.step`` and increments it after
    the update).  The final step of a run is therefore ``max_steps - 1``, and
    the loop runs while ``step < max_steps``.

    This matters more than it looks.  A ``cosine``/``linear`` schedule reaches
    exactly ``min_lr`` only at ``step == max_steps``, which is one step past the
    last one taken -- so the final *update* uses a rate slightly above
    ``min_lr``.  That gap is deliberate and bounded: it is one decay increment,
    and it is why ``test_the_final_lr_matches_the_documented_schedule`` asserts
    the documented value from ``at_end_of_run()`` rather than pretending the
    last update hits ``min_lr`` exactly.

    Validation
    ----------
    A schedule that cannot complete its own shape is rejected here rather than
    trained for hours.  The defect this validation was added for:
    ``warmup_steps=500`` with ``max_steps=400`` -- the run stopped while still
    warming up, so the learning rate never reached its peak and decay never
    began.  Nothing raised; the run simply behaved unlike its config.
    """

    mode: str = "cosine"
    lr: float = 3e-4
    min_lr: float = 3e-5
    warmup_steps: int = 100
    max_steps: int = 1000

    def __post_init__(self) -> None:
        problems = self.problems()
        if problems:
            raise ValueError("incoherent learning-rate schedule: "
                             + "; ".join(problems))

    # -- validation ------------------------------------------------------
    def problems(self) -> List[str]:
        """Every reason this schedule is incoherent, as readable sentences.

        A list rather than a raise so a config checker can report *all* the
        faults in one pass instead of one per run.
        """
        out: List[str] = []
        if self.mode not in SCHEDULE_MODES:
            out.append(f"unknown schedule mode {self.mode!r}; "
                       f"expected one of {', '.join(SCHEDULE_MODES)}")
        if not _is_int(self.max_steps) or self.max_steps < 1:
            out.append(f"max_steps must be a positive integer, got {self.max_steps!r}")
        if not _is_int(self.warmup_steps) or self.warmup_steps < 0:
            out.append(f"warmup_steps must be a non-negative integer, "
                       f"got {self.warmup_steps!r}")
        if not isinstance(self.lr, (int, float)) or isinstance(self.lr, bool):
            out.append(f"lr must be a number, got {self.lr!r}")
        elif not math.isfinite(float(self.lr)) or float(self.lr) <= 0.0:
            out.append(f"lr must be finite and > 0, got {self.lr!r}")
        if not isinstance(self.min_lr, (int, float)) or isinstance(self.min_lr, bool):
            out.append(f"min_lr must be a number, got {self.min_lr!r}")
        elif not math.isfinite(float(self.min_lr)) or float(self.min_lr) < 0.0:
            out.append(f"min_lr must be finite and >= 0, got {self.min_lr!r}")
        elif float(self.min_lr) > float(self.lr):
            out.append(f"min_lr ({self.min_lr!r}) must not exceed lr ({self.lr!r})")
        elif self.mode in DECAYING_MODES and float(self.min_lr) == float(self.lr):
            out.append(f"min_lr equals lr ({self.lr!r}), so a {self.mode} schedule "
                       f"would not decay at all")

        # The boundary fault only makes sense once the numbers above are sane.
        # ``warmup_steps > max_steps`` is fatal: the run ends inside warmup, so
        # the peak is never reached and decay never runs.  That is the defect.
        if _is_int(self.max_steps) and _is_int(self.warmup_steps) \
                and self.max_steps >= 1 and self.warmup_steps > self.max_steps:
            out.append(
                f"warmup_steps ({self.warmup_steps}) exceeds max_steps "
                f"({self.max_steps}): the run ends during warmup, so the "
                f"peak lr is never reached and decay never begins")
        return out

    def warnings(self) -> List[str]:
        """Incoherences that are allowed but worth saying out loud.

        ``warmup_steps == max_steps`` is *not* an error.  A two-step smoke test
        that warms up for its whole life is a legitimate thing to ask for, and
        it reaches the peak on its final step -- the schedule does exactly what
        it was told.  It is still degenerate (no decay phase at all), so it is
        reported rather than assumed.  Anything in :meth:`problems` is fatal;
        anything here is advisory.
        """
        out: List[str] = []
        if _is_int(self.max_steps) and _is_int(self.warmup_steps) \
                and self.max_steps >= 1 and self.warmup_steps == self.max_steps \
                and self.mode in DECAYING_MODES:
            out.append(
                f"warmup_steps equals max_steps ({self.max_steps}): the run ends "
                f"exactly at the peak, so {self.mode} decay never occurs")
        return out

    def set_max_steps(self, max_steps: int) -> None:
        """Change the run length, re-validating against the rest of the schedule.

        ``resume`` restores ``max_steps`` from the checkpoint because a run must
        continue on the schedule it started on.  Assigning the field directly
        would skip :meth:`__post_init__` and let a bad checkpoint reproduce the
        very defect this class now rejects, so the assignment goes through here.
        """
        if not _is_int(max_steps) or max_steps < 1:
            raise ValueError(f"max_steps must be a positive integer, got {max_steps!r}")
        previous, self.max_steps = self.max_steps, max_steps
        problems = self.problems()
        if problems:
            self.max_steps = previous
            raise ValueError("incoherent learning-rate schedule: "
                             + "; ".join(problems))

    @property
    def decays(self) -> bool:
        """True when the schedule is meant to fall to ``min_lr``."""
        return self.mode in DECAYING_MODES

    def at_end_of_run(self) -> float:
        """The documented final learning rate for a completed run.

        ``min_lr`` for a decaying schedule, ``lr`` for a flat one -- stated as a
        method so a report and a test read the same definition.
        """
        return float(self.min_lr) if self.decays else float(self.lr)

    def at_peak(self) -> float:
        """The rate warmup is aiming at."""
        return float(self.lr)

    # -- the schedule ----------------------------------------------------
    def get(self, step: int) -> float:
        if step < self.warmup_steps:
            return self.lr * (step + 1) / max(1, self.warmup_steps)
        if step >= self.max_steps:
            return self.min_lr if self.mode != "constant" else self.lr
        progress = (step - self.warmup_steps) / max(1, self.max_steps - self.warmup_steps)
        if self.mode == "cosine":
            return self.min_lr + 0.5 * (self.lr - self.min_lr) * (1.0 + math.cos(math.pi * progress))
        if self.mode == "linear":
            return self.lr + (self.min_lr - self.lr) * progress
        return self.lr

    def at(self, step: int) -> float:
        return self.get(step)

    def state_dict(self) -> Dict[str, object]:
        return {"mode": self.mode, "lr": self.lr, "min_lr": self.min_lr,
                "warmup_steps": self.warmup_steps, "max_steps": self.max_steps}
