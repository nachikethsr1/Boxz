# What data Boxz-30M needs for 600M tokens

Every number here is either measured from this repo or labelled as an estimate.
The arithmetic is at the bottom so you can re-run it.

---

## 1. First: 600M is the correct target

| | |
|---|---|
| model | 32,835,584 params |
| compute-optimal (Chinchilla, 20 tok/param) | **657M tokens** |
| your target | **600M tokens** = 18.3 tok/param = **91 % of optimal** |

So 600M is not arbitrary — it is the right number for this model. Good call.

**Training cost at 600M tokens:** 73,242 steps of 8,192 tokens. That is
**~400 hours on the 2-vCPU box** (impossible here) but only **~2–3 GPU-hours on a
T4** by pure FLOP estimate (6·N·T = 1.18e17 FLOPs). Even at 3× inefficiency that
is one Kaggle session. **600M tokens is cheap; the data is the hard part.**

---

## 2. How much data — the only table you need

| epochs over the data | **unique tokens needed** | **raw text needed** (code, 2.2 B/tok) | raw text (prose, 3.4 B/tok) |
|---|---|---|---|
| 1 (ideal) | **600M** | **1.3 GB** | 2.0 GB |
| 2 (good) | **300M** | **0.7 GB** | 1.0 GB |
| 3 (acceptable) | **200M** | **0.4 GB** | 0.7 GB |
| 4 (ceiling) | 150M | 0.3 GB | 0.5 GB |
| 6+ (harmful) | ≤100M | ≤0.2 GB | ≤0.3 GB |

**My recommendation: 300M unique tokens (0.7–1.0 GB of raw text), trained for
2 epochs.** Reasons:

* Repeating data 2× costs almost nothing in quality (Muennighoff et al., 2023).
* 300M unique tokens is achievable with a handful of good sources; 600M unique
  is 2× the work for a few percent of final loss.
* Past ~4 epochs returns are ~0 and degradation starts.

**Hard minimum:** 150M unique tokens. **Below 150M unique tokens, do not spend
GPU hours** — you will be memorising, and val loss will rise while train loss falls.

---

## 3. What you have now vs what you need

Current corpus, verified from the builder's own counts:

| source | chars | share |
|---|---|---|
| p2b (Python/JS/HTML/CSS/docs) | 3.62M | 66.1 % |
| Tiny Shakespeare | 1.12M | **20.4 %** |
| three.js + jQuery (MIT) | 0.71M | 12.9 % |
| project instructions | 0.03M | 0.6 % |
| **total** | **5.48M chars = 1.64M train tokens** | |

**Gap to 300M unique tokens: you need ~183× more data.**

Also: **20 % Shakespeare is wrong for this model.** Boxz is meant to be a web
and game development assistant. Prose is 20 % of your corpus; JS code is ~4 %.
The ratio below fixes that.

---

## 4. The mixture I want (target: 300M unique tokens)

| slice | share | **unique tokens** | **raw text** | what exactly | licence rule |
|---|---|---|---|---|---|
| **A. JavaScript / TypeScript** | **30 %** | 90M | 200 MB | browser code: canvas, DOM, game loops, event handling; TS gives types | MIT / Apache-2.0 / BSD / ISC |
| **B. HTML + CSS** | **15 %** | 45M | 100 MB | real pages, layouts, animations; not minified bundles | same |
| **C. Python** | **15 %** | 45M | 100 MB | stdlib-style, scripts, small projects; well-commented > clever | PSF / MIT |
| **D. Markdown docs & tutorials** | **15 %** | 45M | 120 MB | READMEs, MDN-style explainers, "how to build X" guides | MIT / CC-BY |
| **E. JSON / YAML / config** | **5 %** | 15M | 35 MB | package.json, tsconfig, small data files | any permissive |
| **F. Shell / SQL / misc** | **5 %** | 15M | 35 MB | bash, SQL queries, Dockerfiles | permissive |
| **G. Instruction / Q&A pairs** | **10 %** | 30M | 65 MB | question→answer about web dev, in your exact chat format | **authored or CC0** |
| **H. English prose (optional)** | **≤5 %** | 15M | 35 MB | natural language so replies stay fluent | public domain / CC0 |

Two rules that matter more than the exact percentages:

1. **No single source above ~25 %.** Right now Shakespeare is 20 % and three.js
   examples are repetitive; one dominant source teaches the model its tics.
2. **Code must not be line-deduplicated.** The repo already learned this
   (`reports/PHASE2A_PREFLIGHT.md`): dedupe by *document*, never by line, or you
   keep one `}` and destroy every function body.

---

## 5. Uniqueness rules (what "unique" must mean)

| property | target | why | how to check |
|---|---|---|---|
| **Document-level dedupe** | < 5 % duplicate docs | repeated files teach memorisation | sha256 of normalised doc |
| **Near-duplicate removal** | < 10 % (MinHash/LSH, Jaccard ≥ 0.8) | generated repos repeat each other | MinHash over 5-gram shingles |
| **Boilerplate removal** | licence headers, `import React`, CDN `<script>` tags stripped | they appear in 100 % of files and teach nothing | line appears in > 40 % of docs → drop |
| **Min length** | ≥ 200 chars per doc | tiny fragments have no structure | — |
| **Max length** | ≤ 200 KB per doc | a 5 MB bundled file is one document and skews everything | split on function/file boundary, never mid-token |
| **Encoding** | valid UTF-8, no binary | `errors="replace"` silently corrupts | reject, don't repair |
| **Generated/vendored code** | **excluded** | `node_modules`, minified `.min.js`, lockfiles, bundles | path + `/*! ` banner + line length > 500 |

---

## 6. Quality bar per slice (this is where most corpora go wrong)

**JavaScript (the most important slice for Boxz):**
* ✅ real functions with names, comments, error handling, event listeners
* ❌ minified or transpiled output (`function(a,b){return a+b}` with no spaces)
* ❌ auto-generated files (protobuf, GraphQL types, `.d.ts` dumps)
* ✅ line length mostly < 120 chars; average ≥ 25 chars/line

**Python:**
* ✅ idiomatic, PEP-8-ish, docstrings
* ❌ generated code, Jupyter notebook dumps with base64 images
* ❌ test fixtures with 10,000-line data literals

**Docs/Markdown:**
* ✅ explains *how* and *why*, has code blocks
* ❌ changelogs, licence texts, translated duplicates of the same page

**Instructions (slice G):**
* must use the **exact chat template** the model already knows:
  `<|user|>…<|assistant|>…<|end|>`
* 30M tokens of instruction pairs is a LOT — this is the slice you will have to
  author or synthesise from docs. Do not pad it with one-line Q&As.

---

## 7. What to send me, concretely

**Option 1 — let the existing fetcher do it (best).**
The repo already has a licence-checked fetcher that reads the GitHub API before
downloading anything:

```bash
python -m boxz.data.code_corpus fetch --max-files 400   # three.js + jQuery (MIT)
python -m boxz.data.fetch_p2b data/raw/p2b              # permissive multi-language
```

To reach 300M tokens I need to **raise the caps and add repos**. That is a
config change in `boxz/data/code_corpus.py` / `fetch_p2b.py` (repo list +
per-language caps), which I can do — but it needs your approval because it is a
different dataset mixture from the one already verified.

**Option 2 — you supply a folder.**
Drop any of these into `data/raw/incoming/` and I will classify, dedupe, verify
licences and tokenise:

* a directory of `.js/.ts/.py/.html/.css/.md` files (any structure)
* one big `.jsonl` with a `text` field per line
* a Kaggle dataset ID or a public URL to a permissive corpus

**Option 3 — tell me "use only what is already here".**
Then we get 1.64M tokens ≈ 1 % of what 600M needs, and 600M tokens means
**366 epochs**. I will not run that: it will memorise your corpus and the val
loss will be meaningless. In that case the honest move is to shrink the target
to ~30M tokens and accept a much weaker model.

---

## 8. Decision checklist before we spend GPU hours

| gate | pass condition |
|---|---|
| unique tokens | **≥ 150M (target 300M)** |
| document dedupe | < 5 % exact duplicates after normalisation |
| near-duplicate | < 10 % at Jaccard 0.8 |
| max single-source share | ≤ 25 % |
| licence | every source permissive or public domain, recorded with URL + sha |
| tokenizer | **unchanged** (`live-2048`, vocab 2048). Bigger data does NOT mean a new tokenizer — changing it invalidates the 8M checkpoints and this branch's work |
| validation split | 3 %, contiguous, 13-gram overlap < 1 % (the current corpus passes at 0.84 %) |
| chat format | instructions rendered with the existing template, byte-identical to inference |

---

## 9. The arithmetic, so you can check me

```
600M target tokens / 32,835,584 params      = 18.3 tokens per parameter
657M = 20 × 32,835,584                      (Chinchilla compute-optimal)

unique_tokens_needed = 600e6 / epochs
raw_text_bytes     ≈ unique_tokens × 2.2   (code, measured on your corpus)
                   ≈ unique_tokens × 3.4   (prose)

your corpus: 5,476,658 chars → 1,693,877 tokens → 2.21 bytes/token
gap to 300M unique: 300e6 / 1.64e6 ≈ 183×

steps at 600M: 600e6 / (4 × 4 × 512) = 73,242
FLOPs        : 6 × 32,835,584 × 600e6 = 1.18e17
T4 @ 10 TFLOPS effective              ≈ 3.3 h  (pure compute, no overhead)
```
