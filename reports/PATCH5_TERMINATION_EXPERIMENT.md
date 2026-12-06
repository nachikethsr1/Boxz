# Patch 5 — End-of-turn termination experiment

**Result: the planned `end_weight=3.0` change did not fix termination. Neither did `10.0`.**
This is a negative result, and the reason it failed is measurable and more informative
than the change itself would have been.

## What was measured before changing anything

`checkpoints/live-sft5m/best` was trained with `end_weight=1.0`. On 8 held-out prompts it
terminates **0 of 8** times: every reply runs to the token cap and is cut mid-sentence.

## What was changed

`end_weight` was made an explicit, validated knob rather than a hard-coded default:

- `make_sft_batch(..., end_weight=)` rejects any value `< 1.0`; a value below 1 would
  down-weight the only token that teaches stopping.
- `SFTConfig(end_weight=)` validates the same rule.
- `boxz sft --end-weight N` exposes it. Default stays `1.0`, so no historical behaviour moves.
- `end_share()` reports the trade-off that is otherwise invisible: the weighted mean
  divides by `sum(weights)`, so raising `end_weight` *reduces* the gradient on every other
  token by `n / (n - 1 + end_weight)`.

Measured at the real SFT shape (543 targets, 8 end tokens per batch):

| end_weight | end token share of loss | effective lr scale on other tokens |
|---|---|---|
| 1.0 | 1.47% | 1.0000 |
| 3.0 | 4.29% | 0.9714 |

## What was run

Two runs, identical to the baseline in every respect except `end_weight`
(`live-5m/best`, 125 examples, 150 steps, batch 8, lr 1e-4, max_length 192, seed 3):

| run | end_weight | seconds | final train loss | best holdout loss | stopped naturally |
|---|---|---|---|---|---|
| baseline (existing) | 1.0 | — | 1.2976 (at step 150) | 2.3619 | **0 / 8** |
| `checkpoints/term3-5m` | 3.0 | 383 | 2.6036 | 3.5990 | **0 / 8** |
| `checkpoints/term10-5m` | 10.0 | 373 | 2.5575 | 3.6237 | **0 / 8** |

## Why it failed — verified

After the `end_weight=3.0` run, the model still assigns the end token almost no
probability, and ranks it near the bottom of the vocabulary:

```
'hi'              P(<|end|>) = 4.752e-06   rank 1800 / 2048
'who are you?'    P(<|end|>) = 3.958e-06   rank 1694 / 2048
```

The cause is upstream of the SFT stage. The pretraining corpus that `live-5m` was trained
on contained the end-of-turn marker **exactly once**:

| corpus | `<|end|>` | `<|user|>` |
|---|---|---|
| old pipeline (what `live-5m` saw) | **1** | **1** |
| Patch 4 pipeline | 232 | 116 |

The base model never learned that the token exists as a plausible continuation, so no
amount of re-weighting during a 150-step instruction-tuning run on 125 examples can
resurrect it. Weighting changes *how much a token's error counts*; it cannot create
probability mass that the pretraining distribution does not contain.

The SFT set contributes only 125 end-token targets in total (one per example), drawn
~9.6 times each over the run. Against a 2,048-token vocabulary where the token ranked
~1,750th before the run, that is far too little signal.

## Conclusion and consequence

Termination is **not** an `end_weight` problem. It is a pretraining-data problem, and it is
the same problem Patch 4 fixed: the old corpus had one conversation in it. The correct
next step is the Patch 7 pilot, which trains from scratch on the Patch 4 corpus where
`<|end|>` occurs 232 times and 116 complete turns are preserved.

`end_weight` remains a legitimate, now-validated knob for that run, but it must not be
presented as the fix. The value used by the pilot is recorded in the Patch 7 config.

## Artifacts

- Code: `boxz/data/instructions.py`, `boxz/training/sft.py`, `boxz/cli.py`
- Config: `configs/term3-5m-sft.json` (new; no historical config modified)
- Checkpoints: `checkpoints/term3-5m/`, `checkpoints/term10-5m/` (gitignored, local only)
- Tests: `tests/test_end_weight.py` (16 tests)
