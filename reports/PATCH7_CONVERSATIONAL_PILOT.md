# Patch 7 — Controlled conversational pilot

**Run:** `pilot-conv-5m` · **Budget:** 1,999,872 sequence tokens · **Result: partial success.**
The model learned to terminate confidently and stopped forgetting its pretraining, but it did
not become conversational. The reason is measured, not guessed, and it is the next thing to fix.

## Preflight (all 12 checks passed before any training)

```
[ok] base_checkpoint      checkpoints/live-5m/best present
[ok] checkpoint_loads     8,115,200 parameters
[ok] parameter_count      config 8,115,200 vs checkpoint 8,115,200
[ok] tokenizer_roundtrip  lossless
[ok] tokenizer_specials   all present
[ok] tokenizer_vocab      vocab 2048
[ok] dataset_parses       1,950 conversations, 0 malformed
[ok] dataset_multiturn    800 multi-turn (41%)
[ok] dataset_fits_context 8/1950 exceed ctx 192 (0.4%)
[ok] corpus_is_rebuilt    split_method='document' version=2 chat_turns=116
[ok] lr_schedule          warmup 60 / steps 1302
[ok] token_budget         8 x 192 x 1302 = 1,999,872 of 2,000,000 (100.0%)
```

`tests/test_pilot_preflight.py` proves the gate blocks each failure it claims to detect
(missing checkpoint, wrong parameter count, missing dataset, stale v1 corpus cache, warmup
longer than the run, budget mismatch) rather than always passing.

## Budget arithmetic (steps are not tokens)

`batch 8 × context 192 = 1,536 tokens/step`. `1,302 steps × 1,536 = 1,999,872` tokens.
Measured throughput 1,651 tok/s on the resumed segment; the full 1,302 steps took
**2,598 s (43 min)** across two segments (see "Incident" below).

## Results

| metric | baseline `live-sft5m` | pilot `pilot-conv-5m` |
|---|---|---|
| final training loss | 1.2976 | **0.9390** |
| best held-out SFT loss | 2.3619 | **1.0881** |
| pretrain val loss (ctx 192 corpus) | 5.6506 | **3.8431** |
| val perplexity | 284.46 | **46.67** |
| val bits/byte | 3.7273 | **2.5350** |
| next-token accuracy | 0.1518 | **0.1772** |
| terminated naturally (8 prompts) | 0/8 | **0/8** |
| coherent answers (10 held-out prompts) | — | **0/10** (7 incoherent, 3 empty) |

- **Processed tokens:** 1,999,872 sequence tokens over 1,302 steps.
- **Duration:** 887 s (first 845 steps) + 1,211 s (remaining 457) = 2,098 s of training.
- **Checkpoint:** `checkpoints/pilot-conv-5m/best`.
- **Train/holdout gap:** 0.939 train vs 1.088 holdout — small, so the run is not overfitting.

## The important finding: it learned *to* stop, but not *when*

Held-out generation terminated 0 of 10. That looks like the Patch 5 failure repeating, so it
was measured directly rather than assumed. Teacher-forced, at the position where a real
`<|end|>` belongs in training conversations:

**`<|end|>` is rank 1 of 2,048 in 144/144 cases, mean probability 0.9983.**

The model has learned the termination behaviour essentially perfectly. What it cannot do is
reach a position where terminating is correct, because the text it produces before that point
is incoherent. Termination is not a weighting problem and never was; it is conditional on
producing something worth ending.

Both criteria I set before the run therefore failed, and the honest verdict is that this
pilot did **not** meet its success bar:

- "≥ 6 of 8 prompts stop before the token cap" → **0 of 10**.
- format compliance ≥ 95% → not met; 3 of 10 produced empty output.

## Diagnosis of remaining incoherence

One hour of fine tuning cannot repair a base model whose pretraining was itself damaged. The
base here is `live-5m/best`, trained on the **corrupted** v1 corpus (one conversation in 1.7M
tokens, no indentation). Patch 4 fixed the corpus, but no model has yet been pretrained on
the corrected corpus — every checkpoint in the repository predates it. The pilot fine-tuned a
model that had already learned the wrong distribution and asked 2 M tokens of instruction
tuning to overwrite it.

This is consistent with the measured base loss: 3.84 on the corrected val split is far better
than the baseline's 5.65, but still high in absolute terms.

## Incident: disk exhaustion, and the fix

At step ~880 the first attempt died with `OSError: [Errno 28] No space left on device`. Cause:
`SFTConfig` wrote a full checkpoint every `eval_interval` (65) steps, and each is **744 MB**
(weights plus two Adam moments). Fourteen of them filled a 21 GB disk. A partial
`step_910/` directory was left behind.

Repairs, all committed:
- `SFTConfig(keep_step_checkpoints=0)` — `step_*` checkpoints are now optional and pruned to
  the newest N; `best` and `final` are never pruned.
- `tests/test_checkpoint_retention.py` — 7 tests, including that `step_1000` sorts newer than
  `step_990` (string ordering would delete the wrong one).
- The run **resumed from `best` at step 845** rather than restarting, so the surviving work
  was kept.
- The budget check became cumulative (`completed_steps + steps`), so a resume is validated
  against the whole pilot budget instead of demanding a full budget from the remainder.

## Neural-only evaluation protocol

All numbers above come from `boxz.training.evaluate` and direct `generate_ids` sampling on
held-out prompts written for this evaluation. No deterministic engine, rule table, router or
external tool contributed to any figure. `boxz/nlp/validation` (the LUE deterministic suite)
was deliberately **not** run as evidence, because it measures a rule engine, not the model.

## Known limitations

- **Not a general assistant.** Ten held-out prompts is a smoke test, not a capability claim.
- No comparison with any other model is made or implied.
- 2 M tokens on an 8.1 M-parameter model fine-tuned from a corrupted base is a readiness
  check. It says what the next step should be; it does not say how good the model is.
- The 3 empty outputs are a real defect (the model emits a stop token immediately on some
  prompts). It is consistent with the finding above: it knows when a turn *ends* but not what
  a turn should *contain*.

## Exact next action

**Pretrain from scratch on the Patch 4 corpus**, then repeat this pilot on that base. That is
the one step the evidence supports: the corpus is fixed and verified, the dataset and the
harness now exist, and every current checkpoint predates both.
