"""Patch 7: run the controlled conversational pilot with a hard preflight gate.

Usage:
    python tools/run_pilot.py --dry-run     # preflight only
    python tools/run_pilot.py               # preflight, then train

The runner refuses to train when :func:`boxz.training.preflight.check_pilot`
reports any failure.  A pilot that starts on a broken premise costs an hour and
produces a number nobody should believe.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/pilot-conv-5m.json")
    ap.add_argument("--dry-run", action="store_true", help="preflight only, do not train")
    ap.add_argument("--steps", type=int, default=None, help="override step count")
    ap.add_argument("--resume-from", default=None,
                    help="continue from an existing checkpoint instead of the base")
    args = ap.parse_args()

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    steps = int(args.steps or cfg["steps"])

    from boxz.training.preflight import check_pilot

    print(f"[pilot] preflight for {cfg['run_name']}")
    completed = 0
    if args.resume_from:
        state = Path(args.resume_from) / "train_state.json"
        if state.exists():
            completed = int(json.loads(state.read_text(encoding="utf-8")).get("step", 0))
        print(f"[pilot] resuming from {args.resume_from} at step {completed}")
    result = check_pilot({**cfg, "steps": steps, "completed_steps": completed})
    for c in result.checks:
        print(f"  [{'ok  ' if c.ok else 'FAIL'}] {c.name:24} {c.detail}")
    if not result.ok:
        print("\n[pilot] PREFLIGHT FAILED -- not training:", file=sys.stderr)
        for p in result.problems:
            print(f"  - {p}", file=sys.stderr)
        return 2
    print("[pilot] preflight passed")

    budget = int(cfg["batch_size"]) * int(cfg["context_length"]) * (completed + steps)
    print(f"[pilot] budget: {cfg['batch_size']} x {cfg['context_length']} x {steps} "
          f"= {budget:,} sequence tokens")
    if args.dry_run:
        return 0

    from boxz.training.sft import InstructionTuner, SFTConfig

    sft = SFTConfig(
        dataset=cfg["dataset"],
        steps=steps,
        batch_size=cfg["batch_size"],
        lr=cfg["lr"],
        min_lr=cfg["min_lr"],
        warmup_steps=cfg["warmup_steps"],
        max_length=cfg["max_length"],
        weight_decay=cfg["weight_decay"],
        grad_clip=cfg["grad_clip"],
        eval_interval=cfg["eval_interval"],
        holdout=cfg["holdout"],
        patience=cfg["patience"],
        replay_ratio=cfg["replay_ratio"],
        replay_batches=cfg["replay_batches"],
        end_weight=cfg["end_weight"],
        keep_step_checkpoints=cfg.get("keep_step_checkpoints", 0),
        seed=cfg["seed"],
        out_dir=cfg["out_dir"],
    )
    t0 = time.time()
    report = InstructionTuner(args.resume_from or cfg["base_checkpoint"], sft).fit()
    elapsed = time.time() - t0

    out = {
        "run_name": cfg["run_name"],
        "steps": report["steps"],
        "sequence_tokens": budget,
        "seconds": round(elapsed, 1),
        "tokens_per_second": round(budget / max(elapsed, 1e-9), 2),
        "final_train_loss": report["final_train_loss"],
        "final_holdout_loss": report["final_holdout_loss"],
        "best_holdout_loss": report["best_holdout_loss"],
        "checkpoint": report["best"],
        "config": {k: v for k, v in cfg.items() if k != "protocol"},
    }
    p = Path(cfg["out_dir"]) / "pilot_result.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
