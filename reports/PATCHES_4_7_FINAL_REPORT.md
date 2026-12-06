# Patches 4–7 — Final report

Branch `arena/982f5844-boxz` · HEAD `3f48e67` · PR #1 **OPEN** (unmerged) · working tree clean
Full suite: **1,559 passed, 57 skipped, 0 failed**.

| patch | commit | status |
|---|---|---|
| 4 — data preprocessing & splitting | `5897e76` | complete |
| 5 — termination experiment | `915ca35` | complete, **negative result reported honestly** |
| 6 — multi-turn conversation dataset | `2744f0a` | complete |
| 7 — controlled pilot | `3f48e67` | complete, **partial success** |
| Patches 1–3 | `eb3cd0e`, `d55ac56`, `e31f7c8`, `9238080` | unchanged |

## Patch 4 — the pipeline was destroying its own data

`normalise_whitespace` applied `[ \t]+` across the whole corpus, collapsing line-leading
indentation. `clean_text(dedupe=True)` then removed repeated **lines** corpus-wide.

| | before | after |
|---|---|---|
| indented lines | **0** | 78,580 |
| `}` count | 2,922 | **11,595** (== raw) |
| `<|user|>` in training text | **1** | **116** |
| train/val document overlap | (bisected word) | **0** |
| code files byte-identical to source | — | **162/182** (other 20 differ only by an inner double-space) |

Final corpus: 7,833 train / 241 val documents, 2,395,493 / 98,510 tokens, document split v2,
116 conversation turns intact. Rebuilt into a new `_clean_v2` cache; the corrupted v1 cache is
preserved untouched.

## Patch 5 — the experiment failed, and saying so is the deliverable

`end_weight` 3.0 was implemented, run, and measured. It did not work. Neither did 10.0.
**0/8 prompts terminated in all three cases.** Cause, verified: the base model assigned
`P(<|end|>) = 4.8e-06` at rank 1800/2048, because the pretraining corpus it had seen contained
the end marker **exactly once**. Weighting cannot create probability mass that was never there.

Kept: `end_weight` validation (rejects `<1.0`), the CLI flag (default 1.0, no historical
behaviour moved), and `end_share()` which reports the hidden cost — raising the weight shrinks
every other token's gradient by `n/(n-1+w)`.

## Patch 6 — 1,950 conversations, 41% multi-turn

Built to the project's own format verdict: follow-ups unanswerable alone, corrections, context
references, casual phrasing, and project conversations returning the whole file again rather
than a diff. Zero duplicates, 90/5/5 split over whole conversations (1754/98/98), no leakage.
0.3% exceed the 192-token context, so **the existing tokenizer needed no change**.

## Patch 7 — the pilot: real gains, and an honest miss

Budget was arithmetic, not step count: `8 × 192 × 1302 = 1,999,872` tokens.

| metric | baseline | pilot |
|---|---|---|
| held-out SFT loss | 2.3619 | **1.0881** |
| pretrain val loss | 5.6506 | **3.8431** |
| perplexity | 284.46 | **46.67** |
| **terminated naturally** | 0/8 | **0/10** |
| **coherent answers** | — | **0/10** |

It learned to terminate almost perfectly — at the true `<|end|>` position the token is
**rank 1 of 2,048 in 144/144 cases at p=0.9983** — but it never reaches a position where
stopping is correct, because its content is incoherent. **Both success criteria I set before
the run failed.** The cause is traceable: every checkpoint predates Patch 4, so the base was
pretrained on the corrupted corpus, and 2M tokens of tuning cannot overwrite that.

**Incident:** the first attempt died at step 880 with `ENOSPC`. Each checkpoint is 744 MB and
one was written every 65 steps. Fixed with `keep_step_checkpoints` (default 0, `best`/`final`
never pruned), 7 tests, resume from step 845 instead of a restart, and a cumulative budget
check. No historical checkpoint was lost.

## Remaining limitations

- **No from-scratch model has yet been trained on the repaired corpus.** This is the single
  most important gap and the exact next action.
- The pilot is 10 held-out prompts — a smoke test, not a capability claim. No comparison with
  any other model is made or implied.
- 3 of 10 outputs were empty (immediate stop). Real defect, consistent with the diagnosis.
- Per-package licence status for the npm corpus remains unrecorded.

## Preserved / not touched

`checkpoints/live-5m`, `live-sft5m`, `boxz-30m-step400`, `term3-5m`, the v1 corpus cache,
and all Patch 1–3 commits. `checkpoints/term10-5m` was deleted after its result was recorded
in the Patch 5 report, because it existed only as a diagnostic probe and the disk was full.
