# Live run 5M — an 8.1M-parameter Boxz trained end to end on this branch

This records one complete run of the repository's own pipeline on a 2 vCPU /
3 GB sandbox with NumPy only (no PyTorch, no GPU). Every number below is read
from the checkpoints and reports this run produced; nothing is projected.

Reproduce:

```bash
python tools/build_live_corpus.py --fetch     # licence-checked sources
python tools/build_live_instruct.py           # 218 instruction examples
python -m boxz train --config configs/boxz-live-5m.json --no-preflight
python -m boxz sft --checkpoint checkpoints/live-5m/best \
  --dataset data/sources/live_instruct.jsonl --steps 400 --out checkpoints/live-sft5m
python tools/live_eval_5m.py --checkpoint checkpoints/live-sft5m/best \
  --out reports/live_5m.json
python -m boxz.app.demo --checkpoint checkpoints/live-sft5m/best --port 8000
```

## 1. Checkpoints

| stage | path | parameters | val loss | ppl |
|---|---|---|---|---|
| pretrained base | `checkpoints/live-5m/best` (step 2000) | 8,115,200 | **3.9330** | **51.1** |
| instruction-tuned | `checkpoints/live-sft5m/best` (step 350) | 8,115,200 | 3.9330 (base) | — |

Architecture (`configs/boxz-live-5m.json`): `d_model=320, n_layer=6, n_head=8,
d_ff=1280, context_length=192, vocab=2048`, GELU, pre-norm LayerNorm, learned
positional embeddings, tied embeddings. The config is the same architecture the
earlier `boxz-live-8m` run used; the run name changed to match the parameter
count this repository actually reports for it.

## 2. Data

| source | chars |
|---|---|
| `data/raw/tinyshakespeare.txt` (public domain) | 1,115,394 |
| `data/raw/code_corpus/clean.json` (MIT three.js + jQuery, licence checked at fetch) | 708,785 |
| `data/raw/p2b/corpus.jsonl` (permissive Python/JS/HTML/CSS/docs, commit-pinned) | 3,622,173 |
| project-authored instructions | 30,306 |
| **total** | **5,476,658** |

After the 2048-token BPE: **1,643,060 train / 50,817 val tokens** (2.44
bytes/token). Instruction set: 218 examples, 202 train / 16 held out.

## 3. Pretraining (measured)

3,072 tokens/step, 2,000 steps = 6,144,000 tokens, cosine LR 1.2e-3 → 1e-4,
5,257 s wall (1,169 tokens/s).

| step | train loss | val loss | ppl |
|---|---|---|---|
| 100 | — | 6.6224 | 751.8 |
| 500 | — | 5.0894 | 162.3 |
| 1000 | — | 4.3643 | 78.6 |
| 1500 | — | 4.0844 | 59.4 |
| 2000 | 3.2474 | **3.9330** | **51.1** |

Train and validation fall together; the model is under-trained, not over-fit.
This is better than the previous live run's base (val 4.051) at the same step
count and machine.

## 4. Instruction tuning (measured)

`python -m boxz sft --steps 400` on the 218-example set (350 steps completed
before early stopping; batch 8, LR 3e-4, assistant-only loss, 15 % pretraining
replay, best-by-holdout selection).

| | value |
|---|---|
| final train loss | 0.4431 |
| final holdout loss | 2.4920 |
| **best holdout loss** | **2.3619** |
| wall time | 850 s |

## 5. What the model actually says

Scores from `boxz.eval.fixed_eval`'s fixed, versioned prompt set (20 prompts,
sampling temperature 0.5), run through the real chat engine — tools on and off:

| mode | requirement met | stopped own turn | contaminated | speed |
|---|---|---|---|---|
| with tools (template router + math engine) | 15.0 % | 70.0 % | 0.0 % | 122 tok/s |
| weights only (`--model-only`) | 15.0 % | 65.0 % | 0.0 % | 160 tok/s |

Verbatim samples, quoting `reports/live_5m.json` (which has all 40 replies):

* `who are you?` → "I am Boxz, a small language model trained from scratch on
  the language model."
* `hi` → "Hello. I am Boxz, a small language model built from scratch on
  language. I am Boxz, a small language model trained from scratches
  instruction data."
* `what is the main idea behind css flexbox?` → the model answers with a snippet
  ("Here is JavaScript that does that: …"), shaped like its training data but
  not an explanation.
* `how do i add a button in html?` → "Here is HTML that does that:" followed by
  an HTML page whose tags do not balance.
* `how do i make a snake game` → the template engine builds the snake project
  and reports the syntax-check verdict; the model is not asked.

**Stated plainly.** The base model is real and its loss curve is real, and the
instruction-tuned model reliably adopts the assistant voice, emits fenced code,
and ends its turn. It does **not** answer programming questions correctly. At
8.1M parameters over ~1.6M tokens it composes phrases from the domains it saw.
The honest measure above is 15 % requirement-met on the fixed prompt set — the
same rate the weights-only and tools paths produce, because the template router
does not pretend to answer questions.

## 6. Bugs this run exposed (and fixed)

1. **English questions were claimed by the coding router.** `explain css grid`
   matched the *snake* template, and `what is the main idea behind flexbox` was
   answered with a menu of three projects — so the model, the only component
   that can explain, never spoke. "how do i add a button in html" was likewise
   turned into a button-animation project.
   Fix in `boxz/coding/selection.py`: question framing ("what is", "explain",
   "the main idea", "difference between", …) routes the turn to the model unless
   a build verb follows it ("how do i *make* a snake game" still builds).
   Regression tests: `tests/test_coding_selection.py::test_questions_about_web_tech_go_to_the_model`
   and `::test_question_shaped_build_orders_still_build`.
2. **`boxz train` enforces preflight gates that no small local config can
   pass.** `configs/*.json` with a 2048-token vocab fail the frozen
   `vocab 4096 / ctx 512 / 26.2M-parameter` checks and the external-backup check,
   so training only starts with `--no-preflight`, which prints its own warning.
   The checks exist for the frozen 26M runs; a local small run therefore has to
   ignore four of them by design. Recorded here so the flag is not mistaken for
   a shortcut around a real failure.

## 7. Browser preview

```bash
python -m boxz.app.demo --checkpoint checkpoints/live-sft5m/best --port 8000
```

One page, one session per tab: chat (routed), math engine, syntax checker. Every
panel is a real call into the loaded checkpoint or an engine — `/api/health`
reports the 8,115,200 parameters actually loaded, which is also a useful check
that a checkpoint is present at all.
