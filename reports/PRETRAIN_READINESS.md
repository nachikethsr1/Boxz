# Pre-training readiness report — Boxz, first Kaggle run

**Branch:** `arena/982f5844-boxz` · **Start commit:** `14bd9ae`
**Date:** 2026-12-01 · **Environment:** Python 3.11, torch 2.15.0+cu132, **no CUDA device**, 2 vCPU, 3 GB RAM
**Nothing was trained to completion, no dataset was downloaded, no production checkpoint was touched, no Git history was rewritten.**

Every number below was produced by a command in this session.

---

## 1. Repository & migration state — **VERIFIED**

| item | value |
|---|---|
| branch | `arena/982f5844-boxz` |
| latest commit | `14bd9ae` "Audit the torch migration, fix corrupt-checkpoint resume, add PyTorch inference" |
| working tree | clean at start (0 uncommitted files) |
| history | 3 commits, linear, nothing force-pushed |

## 2. Test suite — **VERIFIED**

```
python -m pytest tests -m "not slow"   →  786 passed, 56 skipped, 3 deselected, 62 s
python -m pytest tests -m "slow"       →  3 passed
```

* **0 failures.**
* 56 skips are all `Rust extension not built` (no toolchain) plus CUDA-gated tests.
* Suite grew 778 → **786** with the pre-training gates added below. No existing
  test was weakened; **one test's contract was changed on purpose** — see §6.1.

## 3. Dataset audit (read-only, nothing modified or deleted) — **VERIFIED**

| property | value |
|---|---|
| file | `data/processed/live_corpus.txt` |
| bytes / chars / lines | 5,558,271 / 5,476,664 / 174,228 |
| sha256 | `7f761dfdaac9f76f7344f57e25d2546b507f54ac309512980ae3b4dc7710f0c7` |
| documents | 37,185 total, **29,408 unique**, **7,777 exact duplicates (20.9 %)** |
| most repeated "documents" | `}` ×1654, `//` ×356, `} );` ×264, `---` ×203 — parse debris from the builder's blank-line split, not meaningful duplication |

Source attribution (counted from the builder's own headers): **182** web-code
docs (three.js/jQuery), **554** p2b docs (Python/JS/HTML/CSS/docs), **116**
instruction turns, plus Shakespeare.

### Tokeniser & token accounting — **VERIFIED**

| property | value |
|---|---|
| tokeniser | `data/tokenizers/live-2048/tokenizer.json` (now committed) |
| sha256 | `a75f6d7383c0394da40e4e6e5a478d879bc50ab6be548ee2eebc5c2aee2cb474` |
| vocab | 2048 |
| special ids | `<pad>`0 `<unk>`1 `<bos>`2 `<eos>`3 `<|user|>`4 `<|assistant|>`5 `<|system|>`6 `<|end|>`7 |
| bytes/token | 2.209 (measured over the whole corpus) |
| **tokens (via `prepare_dataset`)** | **1,643,060 train / 50,817 val** (3.00 %) |
| matches the recorded run | **exactly** |
| matches `checkpoints/live-sft5m/best/tokenizer.json` | **byte-identical** |

Note: a naive `tokenizer.encode(corpus)` gives 2,516,649 tokens; `prepare_dataset`
applies `clean_text` first, which yields the 1,693,877 the run used. Both are
correct — they are different pipelines — and the run used the latter.

### Train/val separation — **VERIFIED CLEAN**

* Split is contiguous (`split_index = 1,643,060`), so no document straddles it.
* **40/40** long val chunks are absent from train verbatim (an earlier naive probe
  that decoded with a *different* tokeniser reported 2 false positives; it was a
  tokeniser mismatch in the probe, not leakage).
* 13-gram token overlap: **410 / 48,939 = 0.838 %** of val.
  Inspected: URL fragments (`developer.mozilla.org/en-US/docs`), CSS
  `:hover { transform: translateY`, Markdown table borders, `{category}/{concept}`.
* **Longest contiguous shared token run: 36 tokens (~98 chars).** There is **no
  verbatim run >200 chars** between train and val.
* **Verdict: no document-level leakage.** 0.84 % cross-source boilerplate is
  inherent to a corpus that is mostly code; it cannot inflate val loss materially.

### Data mixture — **VERIFIED**

`configs/kaggle-8m.json` → `data.dataset` is a **single file**
(`live_corpus.txt`), not a list, so `DataConfig` concatenation semantics do not
apply and no silent mixing occurs. `val_fraction 0.03`, `dedupe: false`.

## 4. Checkpoint availability — **VERIFIED**

| path | present | note |
|---|---|---|
| `checkpoints/live-5m/best` | yes | 8.1 M base, val 3.9330 |
| `checkpoints/live-sft5m/best` | yes | SFT, holdout 2.3619 |
| `backups/live-sft5m/` | yes | 3 shards, 86 MB, versioned in git |
| `boxz-26m*`, `v3-sft` | **ABSENT** | historical, not recoverable here — no claim made |

**Corpus, tokeniser cache and checkpoints are NOT in git** (`git ls-files` shows
only `.gitkeep`). This is by design, but it is blocker #2 for Kaggle.

## 5. Checkpoint save / recovery / resume — **VERIFIED (with one contract change)**

Measured, using a scratch checkpoint dir under `/tmp`:

| check | result |
|---|---|
| save → `verify_checkpoint` | **PASS** (`ok`) |
| interrupted run (stop at 210) → resume | **PASS**, continues at 210, `resumed_from_step=210` |
| data-stream cursor restored | **PASS** (`epoch=0 cursor=3680`) |
| optimiser/scheduler/RNG restored | **PASS** (existing `test_training_saves_and_resumes_bit_identically`) |
| corrupt newest checkpoint skipped | **PASS** (fixed previous session, `step_000200` chosen over corrupt `step_000300`) |
| explicit resume path missing → refuses | **PASS** (clear message, no silent fresh run) |

### 5.1 Two real defects found and fixed this session

**(a) Silent progress reset.** A bare `TorchTrainer(cfg, checkpoint_dir=...)` on an
existing run started at **step 0** (`resumed_from=0`) and overwrote it. The
Kaggle launcher happened to pass `resume="latest"`, so the notebook was safe —
but any other entry point silently reset. **Fixed:** resuming is now the default;
`resume="none"` is required to start over, and it logs the step it is discarding.

**(b) `resume="latest"` raised on an empty directory**, which would have made the
launcher's *first* Kaggle session fail. **Fixed:** `latest`/`auto` on an empty dir
starts a fresh run at step 0; an *explicit* missing path still refuses.

Because (a) changes intended behaviour, `test_resume_refuses_when_nothing_exists`
was **rewritten deliberately** into three tests: empty-dir starts fresh, explicit
missing path still refuses, default constructor resumes. The safety the original
protected is still covered — and now there are two more guards than before.

## 6. Training data / tokeniser gate — **VERIFIED FIX**

**This was the most dangerous defect found.**

`configs/boxz-live-8m.json` shipped `"tokenizer_path": null`, and **no tokeniser
is committed**. On a fresh Kaggle clone `prepare_dataset` therefore silently
**retrains** a 2048-token BPE. Measured consequence:

```
original tokenizer  sha256 a75f6d7383c0394da40e4e6e5a478d879bc50ab6be548ee2eebc5c2aee2cb474
retrained tokenizer sha256 bc28e7e4d8cd4aa4e504b80933a52e19ef2e4f51f3daa820743ca1d9e074ddbc
same text → same ids?   NO   (3/3 probes differ, incl. "function go() { return 1; }")
```

Same vocab size, **different vocabulary** — every weight would be trained on a
different token id space than the existing checkpoints, with no error and no
warning. Fixes:

1. `data/tokenizers/live-2048/tokenizer.json` + `.vocab.txt` + `manifest.json`
   are now **committed** (21 KB), with the sha256 and special ids pinned.
2. All three live configs point at it (8m was `null`, 5m pointed at a
   non-existent `data/processed/live-5m/` path).
3. `tools/train_gpu.py` **refuses to start** when no tokeniser is configured:
   ```
   exit: 1
   refusing to start: no tokenizer_path in the config and none passed with --tokenizer.
   A retrained 2048-token BPE does not match the existing weights.
   ```
4. Five tests pin it, including one that re-derives the corpus and asserts
   **1,643,060 / 50,817** tokens.

## 7. Kaggle environment — **IMPLEMENTED, PARTIALLY TESTED**

`tools/preflight_kaggle.py` (new) runs 12 checks and returns GO/NO-GO:

```
[PASS] corpus_present      5,558,271 bytes
[PASS] corpus_sha256       7f761dfdaac9f76f… == manifest
[PASS] tokenizer_present   data/tokenizers/live-2048/tokenizer.json
[PASS] tokenizer_sha256    a75f6d7383c0394d… == manifest
[PASS] token_counts        1,643,060 train / 50,817 val
[PASS] vocab_matches_config / heads_divide_d_model / val_split_nonempty
[PASS] checkpoint_dir_writable
[PASS] does_not_write_production
[PASS] torch_available     torch 2.15.0+cu132 device=cpu
GO: every required check passed.
```

`tools/preflight_kaggle.py kaggle-dataset` writes the exact upload folder:

```
/tmp/kaggle_upload/boxz-corpus: 5.61 MB ready to upload as a Kaggle Dataset
  live_corpus.txt, tokenizer.json, tokenizer.vocab.txt, + 2 manifests
```

`configs/kaggle-8m.json` (new): same architecture as the trained 8.1 M model,
`max_steps 20000`, `checkpoint_interval 250`, `eval_interval 250`,
`checkpoint_dir /kaggle/working/checkpoints-gpu`, `cache_dir /kaggle/working/...`.
The 29-cell notebook now uses it and has a **preflight gate cell** that aborts
the notebook if any check fails.

## 8. Bounded benchmark — **VERIFIED (measured, not extrapolated)**

Model 8,115,200 params · ctx 192 · batch 16 (3,072 tokens/step) · 2 vCPU · FP32.

| run | tokens | steps | tok/s | s/step | steps/h |
|---|---|---|---|---|---|
| torch-CPU, 200 steps | 614,400 | 200 | **1,623.9** | 1.89 | 1,903 |
| torch-CPU, 100 steps, final config | 307,200 | 100 | **1,592.1** | 1.93 | 1,866 |
| *NumPy (recorded last session, same box)* | 6,144,000 | 2000 | 1,168.8 | 2.63 | 1,370 |

**torch is 1.39× NumPy for training on this CPU** — measured, matching the
inference result (1.13–1.34×). Loss fell 7.3463 → 5.9802 in 100 steps, val
6.7858 → 6.2053: the pipeline learns, checkpoints and evaluates correctly.

*Extrapolation, clearly not measured:* a Kaggle T4/P100 at ~20× this CPU gives
~1 h per 2,000 steps, so the 20k-step budget is roughly 10–11 GPU-hours.

**Inference (measured, CPU):** NumPy+KV 138.4 tok/s → torch+KV 156.1 tok/s
(1.13×) → torch no-cache 80.9 tok/s (0.58×, the control proving the cache works).

## 9. Status table

| capability | status |
|---|---|
| Repo state, history preserved | **VERIFIED** |
| Full test suite, 0 failures | **VERIFIED** |
| Corpus integrity (sha256, counts) | **VERIFIED** |
| Tokenizer compatibility + gate | **VERIFIED** (was broken — see §6) |
| Train/val separation, no leakage | **VERIFIED** (0.84 % boilerplate, max run 36 tok) |
| Data mixture is a single file, unchanged | **VERIFIED** |
| Checkpoint save / verify / corrupt-skip | **VERIFIED** |
| Interrupted-session resume | **VERIFIED** |
| Resume defaults to continuation | **VERIFIED** (was a silent reset — §5.1) |
| Bounded 200-step training benchmark | **VERIFIED** |
| Kaggle preflight script | **VERIFIED** locally |
| Kaggle notebook run on real GPU | **BLOCKED** — no GPU here |
| GPU speed / CUDA correctness | **BLOCKED** — `torch.cuda.is_available() == False` |
| AMP bf16/fp16 | **BLOCKED** — CUDA-only |
| Rust extension | **BLOCKED** — no `cargo`/`rustc`/`maturin` |
| Corpus in git | **NOT APPLICABLE by design** — must be a Kaggle Dataset |
| 26 M / 3 M historical checkpoints | **NOT IMPLEMENTED** — absent from this checkout |
| Full 20k-step run | **NOT STARTED** — awaiting authorization |

## 10. GO / NO-GO

# **GO** — conditional on three uploads you must do once, by hand

The code, data, tokeniser, configs, gates and recovery are verified on this box.
The remaining work is **not code** — it is moving two artifacts into Kaggle:

| # | remaining blocker | what you do | why it cannot be automated here |
|---|---|---|---|
| 1 | **Corpus is not in git** | upload `/tmp/kaggle_upload/boxz-corpus` (or regenerate with `python tools/preflight_kaggle.py kaggle-dataset`) as a Kaggle Dataset, attach it to the notebook | 5.5 MB derived data; repo policy keeps `data/processed/` out of git |
| 2 | **GPU never exercised** | run notebook cell 5a (`boxz torch verify`); it must print `GPU VERIFIED` | this sandbox has no CUDA device; claiming otherwise would be fabrication |
| 3 | **`configs/kaggle-8m.json` arch choice is unconfirmed** | confirm 8.1 M / 2048 vocab / ctx 192 is what you want for run #1 (vs reviving the 26.2 M, which needs a corpus **and** a 4096 tokeniser that do not exist here) | architecture changes are forbidden without your approval |

**Recommended first-session order** (each is a gate; stop if one fails):
`5a GPU verify` → `5b profile` → `5c precision bench` → `5d 50-step smoke` →
`5e interrupt/resume` → `6 checkpoint verify` → **then** the full run.

If step 5a does not print `GPU VERIFIED`, the run is a CPU run: it will still be
*correct*, just ~20× slower — say so in the report rather than calling it a GPU run.
