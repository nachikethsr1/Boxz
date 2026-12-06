# Migration audit — Boxz: NumPy → PyTorch/Rust/Python hybrid

**Starting commit:** `add455c` (branch `arena/982f5844-boxz`)
**Audit date:** 2026-12-01
**Environment:** Python 3.11, NumPy 2.4.6, **torch 2.15.0+cu132 installed during this audit**,
**no CUDA device** (`torch.cuda.is_available() == False`), **no Rust toolchain** (`cargo`/`rustc`/`maturin` absent).

This report separates **verified** facts (a command was run, output quoted) from
**assumptions**. Nothing here is copied from README claims without checking.

---

## 0. Headline finding — the premise of the directive is partly outdated

The directive says the project is a "custom NumPy transformer" and asks me to
build PyTorch from scratch as Part 4. **That work already exists in the repo**
and is better than the directive assumes:

| component | file | lines | status |
|---|---|---|---|
| PyTorch Transformer | `boxz/torch_engine/model.py` | 240 | **VERIFIED** — logits match NumPy to 1.9e-05 |
| PyTorch training engine | `boxz/torch_engine/trainer.py` | 517 | **VERIFIED** — resume bit-identical test passes |
| NumPy→torch converter | `boxz/torch_engine/convert.py` | 183 | **VERIFIED** — 76/76 tensors bitwise identical |
| GPU verify + bench harness | `boxz/torch_engine/gpu.py` | 445 | IMPLEMENTED, CUDA **unmeasurable here** |
| Backend bench | `boxz/torch_engine/bench.py` | 222 | IMPLEMENTED |
| Kaggle notebook | `kaggle/boxz_train.ipynb` | 28 cells | IMPLEMENTED, not executed (no GPU) |
| Rust crate | `rust/boxz_rust/src/lib.rs` | 274 | **NOT BUILDABLE HERE** — no toolchain |

So the correct strategy is **not** "rewrite in PyTorch". It is: **verify, fix the
real defects, close the real gaps, and measure**. Writing a second PyTorch model
would be the superficial rewrite the directive explicitly forbids.

---

## 1. What currently works (VERIFIED by running it)

```
$ python -m pytest tests/test_torch_engine.py tests/test_backend_parity.py
17 passed, 5 skipped        (skips = Rust extension absent)
```

- **NumPy engine**: custom autograd (~30 ops), tokenizer, training, KV-cache
  inference, SFT, evaluation — 727 tests pass (`-m "not slow"`).
- **PyTorch engine exists and is numerically faithful.** I ran the converter on
  the real 8.1 M checkpoint I trained last session and compared logits directly:

  | prompt | seq len | max abs logit diff | argmax agreement |
  |---|---|---|---|
  | `who are you?` | 7 | 1.62e-05 | 1.000 |
  | `what is the main idea behind css flexbox?` | 21 | 1.34e-05 | 1.000 |
  | `write a button in html` | 11 | 1.86e-05 | 1.000 |
  | `hi` | 4 | 9.54e-06 | 1.000 |
  | `how do i loop over an array in javascript` | 14 | 8.70e-06 | 1.000 |

  All 76 tensors copy **bitwise identically**; residual 1e-5 is fp32 matmul
  reassociation (BLAS vs torch order), not an architecture mismatch. The famous
  GELU trap (`F.gelu` erf-default vs the engine's tanh approximation) is already
  documented in `model.py` and pinned with `approximate="tanh"`.
- **26.2 M configuration verified from code**, not from a label:
  `vocab 4096, n_layer 10, n_head 7, d_model 448, d_ff 1792, ctx 512`
  → `m.num_parameters() == 26,208,000`, and `448 % 7 == 0` so the head split is valid.

## 2. What is incomplete

1. **No PyTorch inference path.** There is no `generate`/KV-cache implementation
   for `TorchBoxzLM`. All generation (CLI `sample`, `chat`, web app, SSE) runs
   the NumPy engine. PyTorch is currently *training-only*.
2. **`find_latest` has no integrity check** (see §4 — a verified bug).
3. **Bench harness never covers inference**, therefore the actual user-facing
   speed of Boxz (tokens/s when you chat) is unmeasured on any backend.

## 3. What is experimental

- `torch.compile` path (CUDA-gated, never executed here).
- AMP bf16/fp16 path (`--amp`), never executed here (no GPU).
- Rust kernels (`gelu`, `softmax`, `layer_norm`, `sample` in `lib.rs`), never
  compiled since no toolchain.

## 4. What is broken (VERIFIED, with reproduction)

### BUG-1 (critical, data-loss risk) — `find_latest` trusts a corrupt newest checkpoint

`boxz/torch_engine/trainer.py:311` sorts `step_*` directories by name and returns
the last one **without opening it**. Reproduction with a hand-built directory:

```
find_latest picked: step_000300
load FAILED: UnpicklingError: pickle data was truncated
>>> resume would pick the corrupt step_300 and die, even though step_200 is valid
```

This violates the directive's §10.6 ("Do not let a corrupted newest checkpoint
destroy the only valid recovery point") and §10.7. On Kaggle, where a session
can die *during* a checkpoint write, this is the exact scenario that loses a run.

### BUG-2 (cosmetic) — dead assignment in `TorchTrainer.save`

`trainer.py:261`: `state = test = raw.state_dict() ...` — `test` is never used.
It reads like a half-finished "is this a test?" branch.

## 5. What is missing (against the directive's deliverables)

| directive item | reality |
|---|---|
| §4 PyTorch Transformer | **already exists**, verified |
| §5 PyTorch training engine | exists; accumulation/clipping/scheduler/scaler all present |
| §6 GPU acceleration | implemented; **unmeasurable in this sandbox (no GPU)** |
| §7 Rust engine | crate exists; **cannot compile here (no cargo)** |
| §9 checkpoint conversion | exists, 76/76 bitwise identical |
| §10 recovery | exists **except integrity validation** (BUG-1) |
| §13 PyTorch inference + KV cache | **MISSING** |
| §14 benchmarks | training bench exists; **inference bench missing** |
| §15 Kaggle | 28-cell notebook exists, never run |
| §3 all model configs | config system exists and covers every field asked for |

## 6. Existing architecture and dependencies (verified)

```
boxz/engine/      custom autograd: tensor.py, ops.py, layers.py, optim.py, rng.py
boxz/model/       transformer.py, attention.py       (NumPy reference)
boxz/torch_engine/ model.py, trainer.py, convert.py, bench.py, gpu.py, profile_step.py
boxz/tokenizer/   bpe.py  (byte-level, from scratch)
boxz/training/    trainer.py, sft.py, checkpoint.py, preflight.py, backup.py, mixture.py
boxz/inference/   generator.py, sampler.py, kv_cache.py   (NumPy only)
boxz/{math,coding,chat,router,app}/  deterministic engines + web app
boxz/backends/    numpy reference + optional Rust loader
rust/boxz_rust/   PyO3 crate (gelu, softmax, layer_norm, sample)
```

Runtime deps: `numpy` only (torch optional, pytest for tests).

## 7. Training configuration (verified)

`configs/` holds 13 configs; the 26 M one is `g1_pretrain_2a.json`; the frozen
preflight gate (`boxz/training/preflight.py`) pins vocab 4096 / ctx 512 /
26,208,000 params for the historical runs only.

## 8. Checkpoints — what actually exists on disk

| path | verified | note |
|---|---|---|
| `checkpoints/live-5m/best` | **present** | 8,115,200 params, val 3.9330 (I trained it last session) |
| `checkpoints/live-sft5m/best` | **present** | SFT, holdout 2.3619 |
| `checkpoints/live-sft5m/step_*` | present | 15 generations |
| `backups/live-sft5m/` | present | 3 shards, 86 MB |
| `checkpoints/v3-sft/best`, `boxz-26m*`, `boxz-26m-2a/g1/*` | **ABSENT** | referenced by `registry.json` and README; **not on this filesystem**. They are historical, gitignored artefacts. **I make no claim they are recoverable.** |

That last row matters: the README quotes 3 M and 26 M results from checkpoints
that are **not in this repo checkout**. Those numbers are historical claims, not
measurements I can reproduce here.

## 9. Existing Rust capabilities (source-verified only)

`lib.rs` exposes `gelu`, `gelu_inplace`, `softmax`, `layer_norm`, `sample`.
Python loads it via `boxz/backends/rust_backend.py` with three fallbacks
(installed module → `$BOXZ_RUST_LIB` → `target/release/libboxz_rust.so`).
The crate's own README makes the right architectural argument: **matmuls stay
in OpenBLAS/PyTorch; Rust only takes elementwise/fused passes.** No toolchain is
installed, so **nothing Rust is verified here** and I will not claim otherwise.

## 10. Test coverage (verified count)

727 tests (NumPy path), 17 torch tests, 5 Rust-parity tests skipped.
`tests/test_torch_engine.py` already covers: parameter shapes, logits vs NumPy,
loss, **gradients vs NumPy**, weighted loss, round-trip conversion, refusal of
incomplete state, data-stream state, bit-identical resume, resume refusal cases,
full recovery state, time-limit stop, numbered checkpoints, cross-session resume.

## 11. Risks

| risk | mitigation |
|---|---|
| Two engines drift apart | conversion + logit tests already pin it; keep NumPy as reference |
| Corrupt checkpoint on Kaggle | **fix BUG-1** (this session) |
| CPU↔GPU copies in a torch chat path | transfer once per prompt, keep cache on device |
| Rust silently diverging tokenizer | crate has **no tokenizer** — the Python BPE stays authoritative |
| Claiming GPU numbers without a GPU | report only what is measured; state GPU as unverified |

## 12. Recommended sequence (this session)

1. **Fix BUG-1** + integrity validation + tests. *Highest value, real data-loss bug.*
2. **Fix BUG-2**, add a real pre-commit integrity guard.
3. **Build PyTorch inference** (`boxz/torch_engine/generate.py`) with verified KV
   cache against the existing NumPy decoder — closes the biggest §13 gap.
4. **Benchmark harness for inference**, NumPy vs PyTorch, measured on this CPU.
5. **Docs**: this audit, a migration report, and honest status tables.
6. **Do not** train anything, build Rust, or claim GPU results without authorization.

Stages the directive asks for that I will mark **BLOCKED** rather than fake:
GPU verification (§6, §16-E), Rust build/benchmarks (§7, §16-F), Kaggle execution (§15).
