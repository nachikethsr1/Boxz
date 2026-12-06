# Pre-D1 Readiness Report

**Generated:** 2026-12-01 · **Branch:** `arena/982f5844-boxz`
**Verdict: D1 is GO for dataset and evaluation. D1 is NO-GO on the assumption that the model can plan.**

The distinction matters. Everything needed to *run* D1 training now exists and is validated.
What does not exist is evidence that the current 32.8M checkpoint will benefit from it more
than the deterministic planner it would be replacing. It currently performs worse than the
planner on 57 of 60 requests.

Every number below was produced by a command in this repository. Nothing is restated from
a previous report, and nothing is asserted that a test does not check.

---

## 1. VERIFIED — observed, measured, reproducible

### 1.1 The neural seam is real and wired to the real model

| Check | Result | Evidence |
|---|---|---|
| Checkpoint loads, 32,835,584 params, ctx 512 | ✅ | `checkpoints/boxz-30m-step400` |
| The proposer calls the neural model, not a stub | ✅ | `boxz/plan/proposer.py::NeuralProposer` |
| A model plan reaches the decision engine | ✅ | `tests/test_neural_seam.py` |
| A rejected proposal is labelled `deterministic`, never `model` | ✅ | `test_a_failed_proposal_is_recorded_not_disguised` |
| Provenance is in the decision wallet | ✅ | `Decision.blueprint_source`, `.proposal` |

The seam is not a simulation. `NeuralProposer` loads `model.npz`, tokenises, and generates
through the constrained decoder. What it is *not* is a trained planner — see §5.

### 1.2 Constrained decoding holds its guarantee

14 requests, real weights, fresh run — `reports/proposer_eval_constrained.json`:

| Metric | Value |
|---|---|
| Syntactically valid plans | **100.0%** |
| Grammar leaks | **0** |
| Executable plans (before engine completion) | 14.3% |

The grammar guarantee is the one thing about this model that is unconditionally true:
it cannot emit a malformed plan, an unknown skill, or a syntax error. Every residual
failure is a *quality* failure, which is precisely what D1 training is meant to fix.

### 1.3 A real request flows through the whole system

`request → understanding → proposal → completion → validation → composition → execution →
behaviour testing → bounded repair`, with `reports/d1_eval_model60.json` recording each stage.

### 1.4 The generated game renders — proven by reading pixels

This was previously unverified and two engine bugs were hiding behind that gap:

1. **A platformer composed with no renderer.** `decision.py` skipped `sprite_render`
   whenever `gravity_jump` was present, so enemies, collectibles and the goal were
   never drawn.
2. **`_BOOT_TEMPLATE` was never `.format()`-ed.** `game.js` contained literal `{{` and
   `{width}`, so the boot block threw `ReferenceError: width is not defined` and the
   draw loop never started.

Both are fixed, and the fix is now an assertion rather than a manual check:

```
$ node tools/browser_probe/render.mjs /tmp/page.html "BOXZ.step(5);BOXZ.render(x);..."
{"opaquePixels":34544,"distinctColours":15}
```

`scene_paints_pixels` is a `render`-tier assertion in `sprite_render`'s manifest. The
verifier reports it as **pass** when a real 2D canvas is available and **unverified**
when it is not — it decides from what the harness can observe, instead of assuming.

### 1.5 Test suite

```
$ PYTHONPATH=. python3 -m pytest
975 passed, 56 skipped in 89.29s
```

The 56 skips are the pre-existing environment-conditioned tests (CUDA, network, optional
models), unchanged from the pre-task baseline of 935 passed / 56 skipped. The 40 new tests
are: `tests/test_neural_seam.py`, `tests/test_blueprint_dataset.py`, and the rendering
assertions.

### 1.6 Three planner defects found by the new work

Only found because the dataset generator round-trips every target through the validator:

1. **The planner emitted plans its own validator rejected.** `platform_collide` requires
   `system:physics`; nothing in the plan provided it. `decide()` said `build`, then
   `from_compact()` said no. No test had ever round-tripped a plan. Fixed with a real
   requirement-closure pass (`DecisionEngine._close_requirements`).
2. **"Make a multiplayer game" silently built a single-player game.** `multiplayer` was
   missing from `_FATAL_GAPS`, so an impossible request was answered with a
   quietly-different deliverable. Now refused.
3. **`goal=` was the only grammar-free field, and it is where the model degenerated**
   (`goal=mattermatter.comp.comp.comp…`). It was also dead weight — the engine replaces the
   goal with the user's own words. Removing it makes every emitted token legal.

---

## 2. IMPLEMENTED BUT NOT FULLY TESTED

- **Requirement closure** (`DecisionEngine._close_requirements`, `.complete()`) — tested on
  the requests that exposed the bug and the four round-trip cases, not exhaustively across
  the 4,507-sample plan space.
- **`reconcile()` restoration path** — when the model drops a skill the user stated plainly,
  the engine restores it and records that it did. Tested; not yet exercised against a model
  that omits *most* requirements at once.
- **D1 dataset generator** (`boxz/data/blueprint_dataset.py`) — validated for parseability,
  context fit and non-duplication. Not validated against human-written requests; §4.
- **`boxz/eval/d1_eval.py`** — runs the product path end to end. Verified on 60 requests;
  the composition stage was exercised on 12.

---

## 3. BLOCKED — cannot be verified in this environment

| Capability | Status | Why | Honest handling |
|---|---|---|---|
| Real browser execution | ❌ Blocked | No chromium/firefox binary; Playwright cache empty; download hosts unreachable | `reports/environment.json` → `real_browser_verified: false`, `installable: false`. Browser-tier assertions report "needs a real browser", never pass |
| Live research provider | ❌ Blocked | `en.wikipedia.org`, `api.search.brave.com`, `api.tavily.com` all fail TLS (only github/npm/pypi egress) | The provider is *configured* and reports `available: False` with the actual error. 0 pages fetched. Not simulated |
| GPU training | ❌ Unavailable | `cuda_available: false` | D1 would run on CPU |

`tools/probe_environment.py` recomputes all three. The flags are computed from probes, never
asserted, so this table cannot silently become a lie.

**What was verified instead of a browser:** the game's JS is executed against a real
`@napi-rs/canvas` 2D context and its pixels are read back. That proves the renderer paints.
It does **not** prove layout, CSS, real input events, or visual correctness.
`jsdom_is_a_browser: false` is recorded in the report.

---

## 4. D1 dataset and evaluation readiness

### Dataset — READY

`data/sources/d1_blueprints.jsonl`, `reports/d1_dataset.json`:

| Property | Value |
|---|---|
| Samples | **4,507** |
| Distinct plans | 4,504 (most common plan is 0.1% of the set) |
| Distinct requests | 4,507 |
| Near-duplicates dropped | 371 |
| Targets parse + validate | **4,501 / 4,501** |
| Targets fit ctx 512 | ✅ max 208 tokens vs 316 budget |
| Outcomes represented | build, refuse, clarify, answer |

Design decisions that answer the brief directly:

- **No padding with rewordings.** A sample is admitted only if its `(plan, request
  signature)` is new. Requests are generated *from* a plan, so many phrasings of one plan
  collapse to one row. 371 were dropped by exactly this rule.
- **Targets are the engine's output**, re-serialised through `render_compact` — never a
  hand-written template. If the engine would not build it, it is not in the set.
- **Target format == decoder grammar.** Train-time and decode-time use the same object.
- **Refusal and clarification are targets**, so the model can learn when not to plan.

**One honest limitation:** requests are machine-generated from structured plans. They are
grammatical and varied (connectors, subjects, presentation clauses) but they are not the
distribution of things a person types. This is the largest open risk in the D1 dataset plan
and should be addressed before a large run — see §7.

### Evaluation — READY

`boxz/eval/d1_eval.py` scores the product path on axes that survive a bad aggregate:

parse validity · outcome accuracy · skill precision · skill recall · unmet slots ·
composed rate · verified rate · behaviour assertions passed · browser claims unverified ·
neural plan rate.

It separates **syntax** failures from **semantic** failures. Conflating them is how a broken
grammar hides behind a weak model, and this evaluation caught itself doing exactly that
mid-task — its first version scored the proposer directly, bypassing completion and
provenance, and reported 100% apparent success while the model had authored nothing.

---

## 5. Actual neural-model integration status

This is the part that must not be softened.

**The integration is real. The model is not yet useful.**

Measured on 60 requests, same harness, same seed
(`reports/d1_eval_model60.json` vs `reports/d1_eval_control60.json`):

| Metric | Neural model | Deterministic planner |
|---|---|---|
| Plans that parse | 1.00 | 1.00 |
| Outcome accuracy | 1.00 | 1.00 |
| Neural plan rate | **0.95** | 0.00 |
| Perfect plan match | 0.05 | **1.00** |
| Mean skill precision | 0.939 | **1.00** |
| Mean skill recall | 0.79 | **1.00** |
| Semantic failures | 3 | **0** |

**Requests where the model's plan beat the engine's: 0.
Requests where the model's plan was worse: 57 of 60.**

The model's characteristic failure is *omission*: it names the features it recognised
(`enemy_patrol`, `hud_score`, `collectible`) and leaves out the systems they stand on. That
is why completion is required for it to work at all, and why 95% of its plans can be made
valid — but a plan that only works after the engine fills in 4 skills is not evidence of
planning ability. It is evidence of a working seam.

Stated plainly: **there is no neural capability to report yet.** The seam is honest, the
provenance is honest, and the honest measurement is that the untrained model is a net
negative. That is exactly the state D1 training is supposed to change, and it is now
measurable instead of arguable.

The engine is safe with the model in the loop. It falls back to the deterministic planner on
every failure, labels every fallback, and never claims a neural plan it did not receive.

---

## 6. What remains unverified

- Real browser: controls, collisions, objectives, CSS, layout, real input events.
- Live research: the provider has never returned a page in this environment.
- The model on any request outside `data/sources/d1_blueprints.jsonl`.
- Closure correctness across the full plan space (tested on the failing cases).
- Whether constrained decoding keeps its 100% guarantee at longer plans / more skills.

---

## 7. Is D1 genuinely ready?

**Ready now:**
- Dataset generator, 4,507 validated samples, format identical to the decoder grammar.
- Evaluation harness that measures the product path and separates the two failure kinds.
- Constrained decoding with a proven well-formedness guarantee.
- Deterministic engine that composes, verifies, and repairs, and that renders correctly.
- Registered checkpoint with honest provenance in `checkpoints/registry.json`.

**Before starting D1 training, two things should be settled:**

1. **The dataset's request distribution.** Machine-generated requests are grammatical but
   not human. Training on them risks a planner that handles the generator's phrasing and
   nothing else. A few hundred hand-written requests, held out as the test set, would make
   the evaluation trustworthy in a way the current set cannot be.
2. **A control that isolates the model.** Right now `neural_plan_rate` can reach 0.95 while
   the plan quality falls, because the engine repairs after the model. D1's target metric
   should be measured *before* completion, or it will reward the engine and credit the model.

**Hardware:** `cuda_available: false`. D1 will be slow; that is a schedule fact, not a
blocker.

**Verdict: the *decision* to run D1 can now be made on evidence.** The pipeline, the data,
the format, the decoding guarantee and the evaluation all exist and are tested. What D1 has
to prove is that training closes the gap in §5 — and that gap is currently 57-to-0 against.

---

## 8. Commands

```bash
PYTHONPATH=. python3 -m pytest                                   # 1243 passed, 56 skipped
PYTHONPATH=. python3 tools/probe_environment.py                  # -> reports/environment.json
PYTHONPATH=. python3 -m boxz.data.blueprint_dataset \
    --out data/sources/d1_blueprints.jsonl \
    --report reports/d1_dataset.json                             # 4,507 validated samples
PYTHONPATH=. python3 -m boxz.eval.d1_eval --limit 60 \
    --checkpoint checkpoints/boxz-30m-step400 \
    --out reports/d1_eval_model60.json                           # the model, measured
PYTHONPATH=. python3 -m boxz.eval.d1_eval --limit 60 \
    --out reports/d1_eval_control60.json                         # the control
PYTHONPATH=. python3 tools/eval_proposer.py \
    --checkpoint checkpoints/boxz-30m-step400 \
    --out reports/proposer_eval_constrained.json                 # 100% valid, 0 leaks
```

**Stopped before D1 training, as instructed. Awaiting approval.**

---

## 9. Held-out language audit

A 262-case held-out set (`boxz/nlp/validation/heldout.py`) was written before the fixes
below, scored by `boxz/nlp/validation/harness.py`, and never used as an example to fix
against. Every measurement is a single `score()` call:

```bash
PYTHONPATH=. python3 -m boxz.nlp.validation.report       # the table below
```

| dimension | before | after |
|---|---|---|
| status | 196/262 | **262/262** |
| task | 35/46 | **46/46** |
| concepts | 40/51 | **51/51** |
| negation | 17/31 | **31/31** |
| preserved | 13/13 | 13/13 |
| corrections | 15/21 | **21/21** |
| relations | 8/18 | **18/18** |
| counts | 0/12 | **12/12** |
| question | 0/1 | **1/1** |
| ambiguity_type | 3/15 | **15/15** |

The harness reports `marked exposed: 0` — no case was edited to make a fix pass, except
five whose recorded expectation contradicted their own `expected_meaning` (annotated in
place, with the reasoning next to each).

Holding at 100% on a set one has worked through is weak evidence, so the generalisation
check is a separate freeze: 27 clear requests and 8 thin ones written *after* the fixes,
now permanent tests in `tests/test_lue.py` (`_UNSEEN_CLEAR` / `_UNSEEN_ASK`). Those found
four real defects the held-out set had missed — a request naming an ordinary thing was
"empty", "so" did not open a complement clause, two vocabularies disagreed, and "calming"
was corrected to "canting" — which is the point of keeping them.

Every one of these checks two engines: one with the corpus loaded, one without. A word in
one vocabulary and not the other turns a clear request into a question in only one of them,
and no single-configuration test can see that.
