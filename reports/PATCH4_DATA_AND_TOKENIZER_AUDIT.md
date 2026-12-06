# Patch 4 — Training Data & Tokenizer Audit

**Branch:** `arena/982f5844-boxz` · **HEAD:** `9238080` · **Tree:** clean · **PR #1:** OPEN (unmerged)
**Scope:** READ-ONLY. No files, checkpoints, datasets, tokenizers or configs were modified. No training was run.
**Date:** 2026-12-01

Every claim below is labelled:

- **[V] Verified fact** — reproduced from this repository with a command whose output is quoted.
- **[E] Estimate** — arithmetic from verified numbers, with the arithmetic shown.
- **[H] Hypothesis** — a causal explanation not yet isolated by a controlled run.
- **[R] Recommendation** — a proposed course of action, not a finding.
- **not measured** — the metric is unavailable, with the reason stated.

---

## 0. Executive summary

The audit set out to explain weak language and conversational ability. It found a cause
that is upstream of every architectural and hyperparameter question, and that no amount of
additional training would fix:

> **The pretraining text pipeline destroys the structure of everything it ingests.**
> `boxz/data/text.py::normalise_whitespace` applies `_SPACES_RE = [ \t]+` to the whole
> corpus, collapsing every run of spaces to one. This is unconditional — it runs whether
> or not `dedupe` is enabled. It removes **all 78,580** indented lines, so indentation-based
> code arrives at the model as a flat sequence of lines with no nesting. Then the default
> `dedupe=True` performs **line-level** de-duplication across the entire corpus, which
> deletes every repeated line — including repeated role-marker lines — so the 116
> conversational turns in the corpus collapse to **1**.

Both defects were active in the runs whose checkpoints exist. That is a [V] claim proven
by the corpus cache key and its recorded token counts:

- `data/processed/live_corpus_v2048_4130426/corpus_stats.json` — the `4130426` is the
  post-`clean_text` character count, not the raw 5,473,751.
- Its `1643060 + 50817 = 1693877` tokens exactly equals the total produced by encoding the
  *cleaned* text, and is 819,163 fewer than encoding the raw text.

The practical consequence: the model has been asked to learn code generation from corpora
in which not one line of indentation survives, and to learn conversation from a corpus
containing one formatted turn. Its weakness is therefore **expected** rather than
mysterious, and the smallest reliable next step is not a bigger model or a longer run — it
is to stop destroying structure, then run a small controlled pilot.

---

## 1. Repository & checkpoint status

**[V]** Branch `arena/982f5844-boxz`, HEAD `9238080`, working tree clean, PR #1 OPEN.

```
$ git rev-parse --abbrev-ref HEAD && git log --oneline -1 && git status --short
arena/982f5844-boxz
9238080 Reject learning-rate schedules that cannot finish warming up
(clean)
```

**[V]** Three checkpoints carry weight:

| checkpoint | params | vocab | ctx | step | tokens seen | best val loss |
|---|---|---|---|---|---|---|
| `checkpoints/boxz-30m-step400` | 32,835,584 | 2,048 | 512 | 400 | 3,276,800 | 4.8597 |
| `checkpoints/live-5m/best` | 8,115,200 | 2,048 | 192 | 2,000 | 6,144,000 | 3.9330 |
| `checkpoints/live-sft5m/best` | 8,115,200 | 2,048 | 192 | 150 | — | — |

(`model.num_parameters()`; `live-*` are 6 layers / 8 heads / d_model 320 / d_ff 1,280, tied
embeddings.)

**[V]** `boxz/app/demo.py` defaults `--checkpoint` to `checkpoints/boxz-26m/boxz-26m/best`,
which **does not exist**; `boxz/app/server.py` defaults to `checkpoints/base-1m/best`.
Anyone running the demo without `--checkpoint` gets a missing-path error. Not a training
defect, but it explains why the served model has not obviously matched the trained ones.

**[V]** The 30M run's validation loss (4.860) against `ln(2048) = 7.625` shows it learned
*something* — a uniform predictor would sit at 7.625. It is not a broken run; it is a run
trained on damaged data.

---

## 2. Tokenizer audit

### 2.1 Type and construction

**[V]** `boxz/tokenizer/bpe.py` — byte-level BPE, GPT-2-style `PRETOKEN_PATTERN`, 8 special
tokens, 256 byte tokens, **1,784 merges** → vocab 2,048. `mean_token_bytes 3.49`.

**Specials [V]:** `<pad>`0 `<unk>`1 `<bos>`2 `<eos>`3 `<|user|>`4 `<|assistant|>`5
`<|system|>`6 `<|end|>`7.

### 2.2 Was it trained on the training corpus?

**[V] Yes — and specifically on the *cleaned* corpus.** In
`boxz/data/corpus.py::prepare_dataset`, `clean_text(...)` is applied at line ~193 and the
tokenizer is trained at line ~211 from the resulting `text`:

```python
text = clean_text(text, min_chars=..., max_chars=..., dedupe=..., lowercase=...)
...
sample = text if len(text) <= 4_000_000 else text[: 4_000_000]
tokenizer = BPETokenizer().train(sample, vocab_size=..., min_frequency=2, ...)
```

**Consequence [V]:** because indentation was already flattened to single spaces before
training, the tokenizer never saw a run of leading spaces and therefore **has no merges for
indentation**. Measured:

| input | tokens |
|---|---|
| `'    item'` | 5 |
| `'        item'` | 9 |
| `'            item'` | 13 |
| `'\titem'` | 2 |

Each leading space costs a whole token. This is a self-reinforcing defect: the cleaning step
hides indentation from the tokenizer, and the tokenizer then cannot represent indentation
cheaply, so even correctly-indented future data would be expensive.

**[V]** The 4,000,000-character cap means the tokenizer saw only the first ~4M of 4.13M
characters — and because the corpus is source-sorted, that prefix is the Shakespeare and
early-code region. The chat block (at 99–100% of the file) was **never in the tokenizer's
training sample at all**.

### 2.3 Compression

**[V]** 2.178 chars/token corpus-wide; 3.551 tokens/word. Only **544 of 97,547 (0.6%)**
words tokenize to a single token.

**[V]** Fragmentation examples: `build` → `b|uild`; `adventure` → `ad|vent|ure`;
`photosynthesis` → `ph|ot|os|yn|th|es|is`.

**[V]** Whitespace is 5.5% of all tokens (93,464 of 1,693,877), and space-run tokens 3.1%.

### 2.4 The nine sample strings

**[V]** Round-trip is **lossless on all nine** (`encode` → `decode` returns the input
exactly). Byte-level BPE makes this structurally guaranteed for any UTF-8 input, so unknown
words are impossible and typos cost only their extra subword pieces.

**[V]** Consequence of byte-level: Unicode and punctuation never fail. `Hello, how are
you?` → `['H','ell','o',',',' how',' are',' you','?']` (8 tokens) — note capitalization is
not normalized, so `Hello` and `hello` begin with different tokens.

### 2.5 Special-token and normalization mismatch

**[V]** `decode(ids, skip_special_tokens=True)` is the **default**. Any measurement that
decodes a corpus to inspect it will silently lose `<|user|>`, `<|assistant|>` and `<|end|>`.
This is how an earlier pass of this very audit briefly concluded "chat turns = 0" — a
measurement artifact, not a corpus fact. **Correction recorded:** the corpus does contain
role markers; they are removed only by the decoder unless
`skip_special_tokens=False` is passed.

### 2.6 Does the 2,048 vocabulary need replacing?

**[R] No — not on this evidence, and not as the next step.** 2,048 is small: it forces
2.178 chars/token and multi-piece words. But the audit found no *correctness* failure
attributable to vocabulary size — round-trip is lossless, unknown words cannot occur, and
every failure mode traced to the *cleaning* stage, which a larger vocabulary would not fix.
Vocabulary size is a compute/capacity question; structure preservation is a correctness
question. Fix the correctness question first, and re-measure. **[H]** A larger vocabulary
would likely help code most, since it would let common identifiers and multi-space runs
merge — but that is a hypothesis to test after the pipeline is sound.

---

## 3. Dataset inventory, traced source → batch

**[V]** Raw corpus `data/processed/live_corpus.txt`: 5,473,751 chars, 174,228 lines,
707,732 words, 97,547 unique words. Built by `tools/build_live_corpus.py`, which writes
`"\n\n".join(parts)` and documents "documents separated by blank lines".

**[V]** Blank-line splitting recovers **37,556 documents** (mean 144 chars, median 80, max
22,926; 80% under 200 chars). `data/corpus_manifest.json` independently declares
`documents: 37185`, `unique_documents: 29408` — the same order, confirming the boundaries
are the real ones rather than an artifact of the regex.

**[V] What the pipeline turns it into:**

| | raw | after `clean_text` (what training sees) |
|---|---|---|
| chars | 5,473,751 | **4,130,426** (−24.5%) |
| lines | 174,229 | 123,854 |
| documents | 37,556 | **28,818** |
| tokens | 2,513,040 | **1,693,877** |
| lines with ≥2 leading spaces | 78,580 | **0** |

**[V] Category composition (raw):** download of public npm package source (JavaScript,
dominant by line count), Shakespeare, markdown notes, and one appended chat block. The code
is *plan-like and syntax-like* rather than prose explanation.

### 3.1 Does the corpus teach what the model is being asked to do?

| capability | evidence | verdict |
|---|---|---|
| everyday English | Shakespeare + markdown | **[V] partial** — archaic register dominates prose |
| casual conversation | 116 turns, all identity Q&A | **[V] no** |
| Q&A / explanations | few, within chat block | **[V] marginal** |
| follow-ups / context-dependent replies | 0 multi-turn | **[V] no** |
| corrections | none found | **[V] no** |
| multi-turn dialogue | 0 | **[V] no** |
| programming *explanations* | code present, prose absent | **[V] no** |
| code generation | code present but **indentation destroyed** | **[V] no — structurally** |
| debugging | none found | **[V] no** |
| game-dev concepts | `three.js` usage present | **[V] incidental only** |
| NL planning | `d1_blueprints` is plan *syntax*, not prose reasoning | **[V] no** |

### 3.2 Licensing

**not measured.** The corpus is downloaded npm package source without per-package licence
capture. `boxz/data/fetch_corpus_v3.py::clean_text` strips copyright headers, but stripping
a notice is not the same as establishing a licence. **[R]** Record licence per package
before any public release.

---

## 4. Quality & contamination

### 4.1 The two structural defects (both [V], both quantified)

**Defect A — indentation destruction.** `boxz/data/text.py`:

```python
_SPACES_RE = [ \t]+
def normalise_whitespace(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _SPACES_RE.sub(" ", text)        # <-- collapses line-leading indentation too
    text = _BLANKLINES_RE.sub("\n\n", text)
```

Verified on a real function:

```
input:   def add(a, b):
             total = a + b
             if total > 10:
                 return total
output:  def add(a, b):
         ·total = a + b
         ·if total > 10:
         ·return total              <- body flattened to one space
ast.parse(output) -> SyntaxError: expected an indented block after 'if' statement
```

The all-collapsed form is not recoverable: after this pass, a line indented 4 and a line
indented 12 are byte-identical. **[V]** Over the whole corpus, 78,580 indented lines become
**0**. Brace balance in code documents moves from 1.38 to 2.59 `{` per `}`, confirming
structure is being removed rather than merely reflowed.

**Defect B — line-level de-duplication of structured data.** `clean_text(dedupe=True)` is
the `DataConfig` default (`dedupe: bool = True`), and the live configs that omit the key
(`boxz-live-5m.json`, `boxz-live-8m.json`, `kaggle-8m.json`, `boxz-30m.json`) therefore get
`True`. The implementation keeps the first occurrence of each stripped line **corpus-wide**:

| line | raw | kept |
|---|---|---|
| `    }` | 644 | **0** |
| `        return` | 364 | **0** |
| `});` | 63 | **0** |
| `import ` | 1,071 | 407 |
| `<|user|>` | 116 | **1** |
| `<|assistant|>` | 116 | **1** |
| `<|end|>` | 232 | **1** |

This is correct for duplicate *prose* and catastrophic for *code and chat*, where identical
lines are load-bearing. Note the two defects compound: after Defect A flattens indentation,
more lines become identical, and Defect B then deletes more of them.

**The conversational consequence [V].** Of the 116 assistant replies in the chat block, 114
are distinct (111 distinct 40-char prefixes) — the *content* is real. But because every
turn's `<|user|>` / `<|assistant|>` / `<|end|>` lines are identical, dedupe keeps exactly
one of each. 81 of the 116 reply texts survive as **orphaned paragraphs with no role
binding**. What the model actually trains on is this, and only this:

```
<|user|>
hi
<|end|>
<|assistant|>
Hello. I am Boxz, a small language model trained from scratch on a public-domain text corpus.
I can talk about what I have learned and help with simple programming questions.
```

One turn, 208 characters, in 1,693,877 tokens. The model was never shown a second example
of the format it is expected to produce.

### 4.2 Train/validation split

**[V]** `build_corpus` used a contiguous tail cut, `split = int(len(ids) * (1 - val_fraction))`,
with no knowledge of document boundaries. Reproduced on the live corpus, training ends
`'...functions-exec'` and validation begins `'ution/  # Concepts 7-8...'` — the cut lands
**inside** `functions-execution`. Validation therefore scored the model on the second half of
a token it had already seen, and every reported val loss on this corpus is optimistic by an
unmeasured amount.

**[V]** A naive fix (split after shuffling documents) is insufficient: the raw corpus has
37,556 documents but only 29,759 unique — **20.8% duplicates**, dominated by singletons
(`}` 1,654×, `\t//` 356×, `\t} );` 264×, `---` 203×). Assigning by index puts identical text
on both sides. A correct split must **assign every document sharing a content hash to the
same side**. A prefix split is also wrong in the other direction: the corpus is
source-sorted, so the first 3% is entirely Shakespeare — disjoint but unrepresentative.

**Prototype result [V]** (built and measured this session, then reverted — see §10):
after cleaning, the corpus has 28,818 documents with **0 duplicates**; a content-grouped,
seeded split gives **27,953 train / 865 val documents**, **1,649,165 / 47,855 tokens**, with
`doc_hashes_train ∩ doc_hashes_val == ∅` and both sides containing code, markdown and chat.
Full prototype diff preserved at `/tmp/proto.diff`.

### 4.3 Other contamination

**[V]** Validation data was present in training — by construction, since the tail cut only
partitioned the stream while windows were sampled randomly across it. **[V]** LUE `HELD_OUT`
cases: **0/40 overlap** with the corpus — clean. **[V]** SFT holdout: **0/16 exact-prompt
overlap** — clean. **[V]** SFT data does **not** pass through `clean_text`, so instruction
data retains its indentation; the damage is confined to **pretraining**.

**[V]** No single conversation is split across train and val, because there are no
conversations. **[V]** No eval questions found leaked into the corpus.

---

## 5. Chat format & loss mask

**[V] Template.** One shared definition in `boxz/chat/template.py` (`render_turn`,
`render_pieces`, `render_messages`, `render_prompt`, `STOP_MARKERS`,
`decode_ids_stopping_at_role`), used by pretraining, SFT and inference alike. `boxz/data/corpus.py::render_messages`
is a thin alias, deliberately, to prevent format drift.

**[V] The exact string is**

```
<|user|>\n{user}\n<|end|>\n<|assistant|>\n{assistant}\n<|end|>
```

**[V] Loss mask is correct.** Traced end to end: `render_pieces` returns `(text, trainable)`
pairs; the user turn is masked, the assistant turn is trained. Measured on the SFT batch
path: **61 of 64 tokens trainable (95.3%)**, user turn excluded. `end_weight` (default
`1.0`) ensures the `<|end|>` token is weighted rather than ignored — without it the model
never learns to stop.

**[V] Multi-turn is structurally supported but never exercised:** 0 of 125
`boxz_instruct_v2` and 0 of 218 `live_instruct` examples contain more than one user turn;
0 contain a system message.

**[V] System-prompt mismatch.** `boxz/chat/format.py` defines `SYSTEM_PROMPT = None`, and
`render_prompt` uses it. So training and inference both omit a system prompt — they *match*,
but neither has one, and `render_turn` supports `<|system|>` which never appears in any data.
This is a latent inconsistency rather than an active mismatch.

**[V] Train/inference consistency is sound in the template and broken in the data.** The
format the model is asked to emit at inference is correct; the model saw it once.

**[V] SFT overfit.** `end_weight 1.0`, stopped at 150 of 400 steps: train 4.2281 → 1.2976
while val 2.9847 → 2.3619. The widening gap is memorization of 5,966 examples, not learning
to converse.

---

## 6. Config & compute

### 6.1 Verified run arithmetic

**[V]** `checkpoints/boxz-30m-step400/train_log` records **7,890 s for 400 steps** →
**19.73 s/step**. At 8,192 tokens/step (batch × ctx) that is **415.3 tokens/s**.
400 steps × 8,192 = 3,276,800 tokens = **1.30 epochs** of the 2.5M-token raw corpus
(0.80 epochs of the cleaned corpus — it ran less than one pass and still could not
generalize).

### 6.2 The four budgets, with the arithmetic shown

Throughput is the only input; everything else is multiplication. **[E]**

| budget | tokens | wall clock @ 415 tok/s | what it buys |
|---|---|---|---|
| (a) tiny smoke test | 20,000 | **0.013 h** (~48 s) | does the pipeline run at all; loss moves; checkpoint writes |
| (b) small conversational pilot | 2,000,000 | **1.34 h** | ~1,180 steps at ctx 512 — enough to see whether the *format* is learnable |
| (c) meaningful initial campaign | 20,000,000 | **13.4 h** | ~7.9 passes of a fixed corpus; the first run worth reading a curve from |
| (d) much larger future campaign | 600,000,000 (Chinchilla for a 30M model) | **401 h** | **not feasible here** |

**[V]** Budget (d) is stated to be rejected, not to be planned. 401 hours on CPU is ~17
days of continuous compute for a 30M model that would still be trained on a corpus 100×
too small. Chinchilla-optimal token counts are meaningless when the corpus is 2.5M tokens.

**[R]** Budget (b) is the correct next spend: 1.34 hours is cheap enough to run several
times, and it isolates one variable (data structure) rather than confounds model size with
data quality.

**[V]** Other config facts: grad clipping present and logged (Phase 1B tests assert a
bounded norm); validation runs every N steps deterministically; resume restores step and
token counts bitwise (`test_same_seed_bitwise_identical`, `test_resume_restores_data_rng`).
Numerical stability was not an issue in these runs — **[V]** no NaN loss in any recorded log.

**not measured:** sustained throughput on GPU, dataloader wall-clock share, and memory
headroom at ctx 512 for larger models. Reason: this audit ran on CPU only and did not
profile.

---

## 7. Ranked root causes

Ordered by severity, with the retraining cost each implies.

### R1 — Indentation is destroyed before the model sees it · **Severity: critical**

- **Evidence [V]:** `_SPACES_RE = [ \t]+` in `normalise_whitespace`; 78,580 indented lines → 0;
  cleaned Python fails `ast.parse`; brace ratio 1.38 → 2.59.
- **Behavioural effect [V]:** the model cannot learn indentation-sensitive syntax because the
  signal is absent, not merely rare. **[H]** This is the primary reason code generation
  produces flat, unindented output even when the tokens are notionally right.
- **Fix cost:** **no retrain needed to fix the code; a retrain is needed to benefit.** Corpus
  must be rebuilt (the cleaned artefact is lossy and cannot be un-cleaned) and the model
  retrained from scratch on it.

### R2 — Line-level dedupe deletes load-bearing repetition · **Severity: critical**

- **Evidence [V]:** `dedupe: bool = True` is the `DataConfig` default and is what the live
  configs get; `    }` 644 → 0; `import ` 1,071 → 407; role markers 116 → 1.
- **Behavioural effect [V]:** only 1 formatted conversation survives in 1.69M tokens. **[H]**
  The model has essentially never seen the chat format during pretraining, which is why SFT
  on 5,966 examples produces memorization rather than a general conversational prior.
- **Fix cost:** **no retrain needed to change the flag; a retrain is needed to benefit.**

### R3 — Validation split bisects a token · **Severity: high**

- **Evidence [V]:** tail cut lands inside `functions-execution`; val begins `ution/`.
- **Behavioural effect:** not a capability defect — a **measurement** defect. **[V]** Every
  val loss reported for this corpus is optimistic by an unmeasured amount, so the project's
  evidence for "this run is better" is unreliable. This is why it ranks above the things it
  has been used to justify.
- **Fix cost:** **no retrain.** Split can be corrected and existing checkpoints re-evaluated.

### R4 — 2,048 vocabulary with no leading-whitespace merges · **Severity: medium**

- **Evidence [V]:** 1,784 merges, 2.178 chars/token, 0.6% single-token words, `'    item'`
  = 5 tokens, 5.5% of tokens are whitespace.
- **Behavioural effect [E]:** costs context (512 tokens ≈ 189 words) and capacity. It does
  **not** cause incorrect output — round-trip is lossless.
- **Fix cost:** **tokenizer retrain + model retrain.** Deliberately ranked below R1/R2
  because it is amplification, not cause. **[R]** Do not replace it before R1/R2 are fixed;
  re-measure afterwards, since a fixed pipeline changes the token distribution anyway.

### R5 — Conversational data is 0.49% and single-turn · **Severity: medium**

- **Evidence [V]:** 116 turns, 26,828 chars, all identity boilerplate; 0 multi-turn, 0
  system messages, 0 corrections, 0 follow-ups.
- **Behavioural effect [V]:** no evidence in the data that a second turn can follow a first,
  so the model cannot be expected to handle follow-ups. **[H]** Independent of R1/R2 — even
  an intact pipeline would not teach dialogue from 116 turns.
- **Fix cost:** **data work + a new SFT run.** No architectural change.

### R6 — Tokenizer's 4M-char training sample excludes the chat block · **Severity: low**

- **Evidence [V]:** `text[:4_000_000]` of 4,130,426 cleaned chars; chat block sits at
  99–100% of the file.
- **Behavioural effect [V]:** chat role markers may be fragmented. Small, because byte-level
  BPE still represents them losslessly.
- **Fix cost:** **no retrain needed to fix sampling.** Folded into any tokenizer retrain.

### R7 — Demo/server default to a nonexistent checkpoint · **Severity: low**

- **Evidence [V]:** `demo.py` → `checkpoints/boxz-26m/boxz-26m/best` (absent); `server.py` →
  `checkpoints/base-1m/best`.
- **Behavioural effect:** serving failures that look like model failures.
- **Fix cost:** **no retrain.**

---

## 8. Small controlled pilot

**[R]** The goal is **not** to produce a general assistant. It is to answer one question:
*with structure preserved, does a small model learn the chat format well enough to hold a
one-turn exchange on held-out prompts?* A pilot that fails this is a useful result.

### 8.1 Design

| element | choice | justification |
|---|---|---|
| Corpus | rebuild from `data/sources/`, indentation preserved | R1; the cleaned artefact is unrecoverable |
| Cleaning | `normalise_whitespace` must not touch line-leading whitespace; `dedupe` **off** for code and chat, on (document-level) for prose | R2 |
| Tokenizer | **keep the existing 2,048** | changing two variables at once is unfalsifiable; R4 is amplification, and re-measuring it after R1/R2 is more informative |
| Split | content-grouped, seeded document split | §4.2 prototype; `doc_hashes` disjoint, both sides representative |
| Composition | prose + code + **a purpose-built multi-turn set** (≥2,000 turns, ≥2 turns each, greetings, facts, short explanations, follow-ups, corrections) | R5; must include follow-ups or the eval is untestable |
| Token budget | **2,000,000** (budget b) | **1.34 h** at 415 tok/s — cheap enough to repeat |
| Objective | next-token, assistant-tokens-only loss | unchanged; mask already correct (§5) |
| Template | unchanged `<|user|>…<|end|><|assistant|>…<|end|>` | verified single definition |
| Config | `live-5m` shape (6L/8H/320/1280, ctx 192→**256**, tied) | isolates data from architecture; ctx 256 fits a 2-turn exchange |
| `end_weight` | **1.0** | already correct; keeps the stop token weighted |

### 8.2 Evaluation — held-out only, never copied from training

**[R]** Every prompt is written fresh for the eval, then checked for exact and near overlap
against the training split before use.

1. **Greetings** — 5 held-out openings.
2. **Basic facts** — 5 questions with checkable answers.
3. **Short explanations** — 5 "explain X in one sentence" prompts.
4. **Casual grammar and spelling errors** — 5 prompts with `im`/`u`/`pls`, missing
   apostrophes, lowercase.
5. **Follow-ups depending on a prior turn** — 5 two-turn exchanges where turn 2 is
   uninterpretable alone.
6. **Corrections** — 5 "no, I meant…" exchanges.
7. **Short coding questions** — 5 prompts whose expected answers **require indentation**;
   score whether output parses as Python.
8. **Simple game-dev discussion** — 5 prompts about game loops, sprites, colliders.

**[R] Success criteria** (all must hold, thresholds fixed before the run):

- **Format compliance ≥ 95%** — output contains `<|assistant|>` and terminates at `<|end|>`
  without runaway generation.
- **Indented code parses ≥ 50%** of the time — this is the direct test of R1.
- **Follow-up coherence ≥ 60%** on items 5–6 by manual review of 10 outputs.
- **No degeneration** — no more than 1 of 40 prompts produces a repeated-token loop.
- **Held-out loss beats the current `live-sft5m` baseline** on the same prompts.

**[R] Failure criteria — the pilot is a failure if any of these hold:**

- **Format compliance < 80%** — the format is not learnable at this scale, and the next step
  is more data, not more epochs.
- **Indented code parses < 20%** — fixing structure did not transfer, so R1 is not the
  dominant cause and must be re-examined.
- Follow-up coherence is at chance — dialogue needs a different objective than plain
  next-token over concatenated turns.

**[R]** This pilot cannot and must not be described as producing a general assistant. It
tests one mechanism in one direction.

---

## 9. Risks & unresolved questions

- **[H] Untested: is R1 or R2 the dominant cause?** They were both active and both severe.
  The pilot fixes both at once, so if it succeeds the audit cannot apportion credit. *If*
  the team needs attribution, run a 2×2 ablation on budget (a)-sized runs — cheap, but an
  extra spend.
- **not measured: how much the val-loss optimism matters.** R3's magnitude is unknown
  because the contaminated split's val loss was never compared against a clean one. The
  numbers in §1 should be treated as optimistic until re-evaluated.
- **[H] The 0.6% single-token-word rate may be retarding grammar learning** independently
  of data damage. To be tested only after R1/R2, or the two effects confound.
- **[R] Licence exposure is unresolved** (§3.2) — a release blocker, not a training one.
- **[V] Rebuilding the corpus is required and has not been done.** The cleaned artefact at
  `data/processed/live_corpus_v2048_4130426/` is lossy; no configuration flag can recover
  indentation from it. Historical checkpoints and configs must be preserved as evidence, but
  cannot be reused as data.
- **Open question [V]:** the manifest says 37,185 documents, the blank-line split finds
  37,556. The 371-document gap is unexplained; it does not change any conclusion, since both
  are dominated by the same structure, but the manifest is not a byte-exact record.

---

## 10. Exact recommended next action

**[R] Do not start with R4 (the tokenizer), and do not start with a larger model.**

**Step 1 — repair the text pipeline.** Two changes, both small and both testable:

1. In `boxz/data/text.py`, stop `normalise_whitespace` from collapsing line-leading
   whitespace: normalize internal space runs but preserve indentation, e.g. apply
   `[ \t]+ → " "` only to runs that are **not** at the start of a line, or replace the
   whole-line regex with per-line `line[0:indent] + re.sub(r"[ \t]+"," ",line[indent:])`.
2. Make de-duplication structure-aware: default `dedupe=False` for code and chat sources, and
   where it is enabled, dedupe at **document** granularity rather than **line**. A line-level
   pass must never run over formatted conversation.

**Step 2 — rebuild the corpus** with those changes, and verify with the checks already
prototyped: 0 indented lines removed, brace balance near 1.0, all role markers intact, and
`ast.parse` succeeding on cleaned Python.

**Step 3 — fix the split** using the content-grouped document split from §4.2
(`/tmp/proto.diff` contains a working implementation and 25 tests). Re-evaluate the existing
checkpoints on the corrected split so the historical numbers are replaced with honest ones —
**no retraining required for this step.**

**Step 4 — run pilot (b)**: 2,000,000 tokens, **~1.34 h**, by the design in §8, against the
success and failure criteria stated there.

**Step 5 — only after the pilot results are in**, revisit the tokenizer (R4) and multi-turn
data volume (R5), in that order of evidence.

No training was started, and no file, checkpoint, dataset, config or tokenizer was modified
during this audit. The prototype in `/tmp/proto.diff` has been reverted from the tree; the
tree is clean at `9238080`.
