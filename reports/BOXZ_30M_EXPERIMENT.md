# Boxz-30M — first 30M+ parameter experiment

**Branch:** `arena/982f5844-boxz` · **Date:** 2026-12-01
**Hardware actually used: 2 vCPU, 3 GB RAM, no GPU (`torch.cuda.is_available() == False`).**
The Kaggle GPU run is configured and ready but **has not been executed** — see §7.

---

## 1. Exact architecture

| component | value |
|---|---|
| type | decoder-only Transformer, pre-norm, causal MHA |
| **parameters** | **32,835,584** (verified in both engines: NumPy 32,835,584 = PyTorch 32,835,584) |
| `vocab_size` | **2048** (the fixed, committed tokenizer — unchanged) |
| `d_model` | 512 |
| `n_layer` | 10 |
| `n_head` | 8 → `head_dim = 64`, `512 % 8 == 0` |
| `d_ff` | 2048 |
| `context_length` | 512 |
| activation | GELU (tanh approximation, matching the NumPy reference) |
| normalisation | LayerNorm, pre-norm |
| positional | learned, 512 × 512 |
| embeddings | **tied** (`lm_head is None`; logits = `x @ tok_emb.weight.T`) |
| dropout | 0.0 |
| config file | `configs/boxz-30m.json` |

### Parameter breakdown (from the built model, not a formula)

| piece | params |
|---|---|
| token embedding (tied, used twice) | 1,048,576 |
| positional embedding | 262,144 |
| × 10 blocks | 31,477,760 |
| · attention qkv + out projection | 1,048,576 per block |
| · MLP 512→2048→512 | 2,097,152 per block |
| · 4 LayerNorms + biases | 2,048 per block |
| final LayerNorm | 1,024 |
| biases (all layers) | 41,984 |
| **total** | **32,835,584** |

Verified by `test_30m_config_is_at_least_30m_params_and_uses_the_fixed_tokenizer`,
which asserts the exact number **32,835,584** from the built model.

## 2. Why this shape

* **Tokenizer is fixed at vocab 2048**, so the old 26.2 M config (vocab 4096)
  could not be reused — it would require a tokenizer that does not exist here.
* **10 blocks × 512 wide** was the smallest option over 30 M that keeps the
  context at 512 and the ratio `d_ff/d_model = 4`.
* Alternatives measured and rejected: 512×9×8 = 29,683,200 (under target),
  576×8×8×2304 = 33,386,112 (+1.7 %, wider but shallower — worse for code),
  640×8×8 = 41 M (more VRAM for no clear gain at this data scale).

## 3. Dataset

| property | value |
|---|---|
| file | `data/processed/live_corpus.txt` (the verified corpus, unchanged) |
| sha256 | `7f761dfdaac9f76f7344f57e25d2546b507f54ac309512980ae3b4dc7710f0c7` |
| tokens | **1,643,060 train / 50,817 val** (3.00 %) |
| tokenizer | `data/tokenizers/live-2048/tokenizer.json`, sha `a75f6d73…`, byte-identical to the 8 M checkpoints |
| tokens/step | batch 4 × accum 4 × ctx 512 = **8,192** |
| budget | 20,000 steps → 163,840,000 tokens ≈ **100 epochs** over 1.64 M unique tokens |

**Data/parameter honesty:** 32.8 M parameters against 1.64 M unique tokens is
~0.05 tokens per parameter. This is a **massively over-parameterised** regime and
will overfit well before 20k steps. That is a property of the dataset, not the
code — the corpus has not changed and no new data was downloaded.

## 4. What was run (measured, on CPU)

Batch 4 × ctx 512 × accum 4 = 8,192 tokens/step, FP32, 2 vCPU. Fits in 3 GB.

| run | steps | train loss | val loss | ppl | tok/s |
|---|---|---|---|---|---|
| initial test | 20 | 7.67 → 7.33 | 7.539 → 7.336 | 1880 → 1535 | 414 |
| extended (resumed at 20) | 100 | 7.20 → 6.25 | 6.596 (s110) | 732 | 415 |
| experiment (resumed at 100) | **400** | **6.32 → 4.39** | **6.596 → 4.860** | **732 → 129** | **418** |

Validation curve (every 10 steps, full log in `reports/boxz_30m_history.json`):

| step | val | ppl |
|---|---|---|
| 110 | 6.5958 | 732.0 |
| 150 | 6.3164 | 553.6 |
| 200 | 5.8874 | 360.5 |
| 250 | 5.5491 | 257.0 |
| 300 | 5.3492 | 210.4 |
| 350 | 5.0797 | 160.7 |
| 400 | **4.8597** | **129.0** |

Train and validation fall together, no divergence, grad-norm stable 0.95–1.6,
LR still in warmup (3.2e-4 of 4e-4) at step 400 — this model was stopped by
*time*, not by convergence. Total compute: 5,885 s (98 min) for 300 steps.

## 5. Resume / checkpoint verification (all measured)

| check | result |
|---|---|
| resume after session 1 (step 20 → 100) | **PASS**, `resumed_from_step=20`, cursor restored |
| resume after session 2 (step 100 → 400) | **PASS**, `resumed_from_step=100`, cursor restored |
| config hash with only `max_steps` changed | **equal** — a later session is not refused (this was a real blocker: previously any budget change looked like a config change) |
| config hash with architecture/data change | **differs** — still refuses |
| no silent restart | resuming is the default; `resume="none"` is explicit and logs what it discards |
| corrupt newest checkpoint | skipped, older valid one chosen (fixed earlier, still covered) |
| checkpoint generations kept | `keep_last=3` (`step_000380/390/400`) |
| **shard backup + restore** | packed 117 MB → 4 shards, `verify ok`, unpacked, **`model.npz` bit-identical**, restores as a 32,835,584-param model |
| 8 M production checkpoints | **untouched** — `live-sft5m/best/model.npz` sha `8f9bde1c…` unchanged |

## 6. Preserved

* The 8 M base (`checkpoints/live-5m/best`) and SFT (`checkpoints/live-sft5m/best`)
  are untouched; nothing was overwritten.
* Tokenizer unchanged (same sha).
* Corpus unchanged (same sha).
* 30 M weights saved to `backups/boxz-30m-step400/` (4 shards, git-tracked).
* Full test suite: **789 passed, 56 skipped, 0 failed** (+3 new 30 M/hash tests).

## 7. Kaggle GPU configuration — READY, NOT EXECUTED

`configs/boxz-30m.json` targets `/kaggle/working/checkpoints-30m`; the 29-cell
notebook now points at it and gates on `tools/preflight_kaggle.py`.

**No GPU has been used.** The GPU model cannot be reported because none was
available; claiming one would be fabrication. What is known:

* The config fits comfortably in the smallest Kaggle accelerator (16 GB) at
  batch 4 × ctx 512 FP32; AMP is available on CUDA and will be benchmarked by
  notebook cell 5c before the full run.
* Measured CPU throughput is 418 tok/s. A T4 at a conservative 15× gives
  ~6,300 tok/s → ~46 min per 1,000 steps → the 20k-step budget is roughly
  **15 GPU-hours** (two Kaggle sessions). This is an extrapolation, labelled as
  such, not a measurement.

### Before the full run, two things need your decision

1. **100 epochs is far too many for 1.64 M unique tokens.** Recommend
   `max_steps 4000–6000` with early stopping on val loss, or accepting overfit
   and reporting the best checkpoint. The config is currently 20,000.
2. **Upload the corpus** (`python tools/preflight_kaggle.py kaggle-dataset`) as a
   Kaggle Dataset — it is not in git.

## 8. Status

| item | status |
|---|---|
| ≥30 M decoder-only Transformer designed | **VERIFIED** (32,835,584) |
| Exact parameter count programmatically verified | **VERIFIED** (both engines agree) |
| 8 M model + all checkpoints preserved | **VERIFIED** |
| Tokenizer fixed & compatible | **VERIFIED** (same sha as 8 M) |
| Verified dataset reused, unchanged | **VERIFIED** (1,643,060 / 50,817) |
| Kaggle GPU training configured | **IMPLEMENTED, NOT EXECUTED** |
| Checkpoint save + automatic resume | **VERIFIED** (3 sessions, correct steps) |
| Short initial test | **VERIFIED** (20 steps) |
| Training experiment | **VERIFIED** (400 steps on CPU) |
| Loss/val monitoring | **VERIFIED** (90 logged points) |
| Never silently restart/overwrite | **VERIFIED** |
| GPU model + GPU throughput | **BLOCKED** — no GPU in this environment |
