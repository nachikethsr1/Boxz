# Boxz as a game-development system — architecture assessment

> **Status update.** The engine described in this document has since been
> implemented. See `docs/ENGINE_ARCHITECTURE.md` for what exists, and
> `docs/ENGINE_READINESS.md` for the D1 readiness verdict (NO-GO: no training
> dataset, no grammar-constrained decoding, and no model has driven the proposer
> seam yet). The decisions D1–D6 below are answered there and in §7.

**Status: proposal for approval. No architecture change, no new training, no new dependency.**
Everything below was measured against the code in this branch at `fd7ca6a`.

---

## 0. Summary judgement

You are right about the goal, and I was wrong in the last two documents. The
core defect in my previous answer was treating the model as the thing that
*writes games*; it should be the thing that *decides what to build and drives
tools that build it*. The 512-token context is not a problem under that framing.

**But the gap is bigger than "we need better data", and it is in one specific
place.** Measured today on this checkout:

```
make a platformer game                  -> "Did you mean Canvas particle effect,
                                            Animated CSS buttons,
                                            Click counter?"
add gravity and jumping                 -> "Adding a feature is not a supported
                                            parameter change."
make the snake wrap around the edges    -> "I could not map that to a supported
                                            parameter."
```

Boxz cannot build a platformer, and cannot change a *mechanic* on a game it just
built. It can only change numbers in a JSON file. That is the whole gap, and it
is a **capability gap in the engine layer**, not a data gap and not a context
gap. Better data alone would train a model to emit plans that nothing can
execute.

The good news: the parts you need most either already exist or are small.

---

## 1. What exists today (verified)

| Layer | File | What it actually does | Maturity |
|---|---|---|---|
| Neural model | `boxz/model/`, `boxz/torch_engine/model.py` | decoder-only Transformer, 8M and 30M, ctx 512, vocab 2048 | ✅ trained, 32,835,584 verified |
| Chat turn | `boxz/chat/engine.py` | `route → math → coding → model` decision order | ✅ |
| Intent routing | `boxz/router.py`, `boxz/coding/selection.py` | **deterministic TF-IDF**, not the model. `coding_requests.txt` (66 template blocks) is its vocabulary | ✅ works, 168 tests |
| Project generation | `boxz/coding/customize.py` | template + **parameter substitution** → `GeneratedProject` (path→body in memory) | ✅ |
| Mutation | `boxz/coding/session.py` | `parse_followup` → `Patch` → `apply_patch`, **default/scale/set on declared parameters only** | 🟡 numbers and colours only |
| Syntax checking | `boxz/coding/engine.py` | `node --check` (JS), `html.parser` balance, CSS braces, `compile()` (Py). **Never executes** | ✅ |
| Project validation | `boxz/coding/library.py` | per-file reports → verdict | ✅ |
| Template library | `data/templates/` | **6 projects, 61 parameters, 3 file types** | 🟡 see §3.1 |
| Behaviour testing | `tools/browser_probe/` | jsdom: DOM clicks, dispatch, computed styles, **`window.eval`** | ✅ works, canvas-blind |
| Math engine | `boxz/math/engine.py` | exact arithmetic, no model | ✅ |
| Research | — | **does not exist** | ❌ |
| Planning | — | **does not exist** (no module contains "plan", "blueprint" or "skill") | ❌ |

I verified the browser probe is live in this checkout: a click handler firing
and a computed style reading both return `ok:true`. It is a real test harness,
not a stub.

---

## 2. The context question, settled with numbers

This was the thing I got wrong. With the model no longer emitting code, the
per-turn payload shrinks by an order of magnitude:

| what the model must emit | tokens (`live-2048`) | fits ctx 512? |
|---|---|---|
| full snake game, HTML+CSS+JS | **1,088** | ❌ |
| one skill's source (gravity + jump + landing) | 281 | ✅ |
| **a whole platformer blueprint** (JSON, 9 skills, params, acceptance) | **188** | ✅ |
| user turn + blueprint | 221 | ✅ |

**Conclusion: 512 is enough for the model's actual job.** It does not need
1,024. I withdraw the earlier "raise context to 1,024" recommendation — it was
solving a problem created by the wrong framing.

**A second, independent confirmation:** a platformer needs roughly 8–12 skills.
Even emitting *every skill's source every turn* is ~2,500–3,500 tokens. It does
not fit — and it does not need to. The model emits skill **names**; the engine
owns the **source**. That inversion is the whole design.

---

## 3. What is missing — five gaps, in dependency order

### 3.1 Gap A — there are no skills, only parameterised templates

The library's 61 parameters are almost all cosmetics or scalars:

```
js_snake      grid_size, cell_px, step_ms, start_length, show_score, 4 colours
js_pong       win_score, paddle_h, ball_speed, accel, cpu_enabled, cpu_skill, 4 colours
```

`js_snake` **has wrap-around and self-collision implemented** (its `summary`
says so) but neither is a parameter, so the user cannot turn them on or off and
the model cannot learn that they exist. There is exactly **3 boolean parameters
in the entire library**.

A *skill* = a behaviour unit with a name, declared parameters, source, and
acceptance criteria. `gravity_jump` is a skill. `step_ms` is not.

### 3.2 Gap B — mechanics cannot be added or removed

`parse_followup` handles colour, board size, named numeric parameters, and
relative words ("faster"). Everything else returns:

```python
note=("adding a feature is not a supported parameter change for this template")
```

This is honest, and it is exactly the boundary Boxz must cross. Verified:
"add gravity and jumping", "add a boss enemy", "make the snake wrap around the
edges" — all refused, on a snake template that already wraps.

### 3.3 Gap C — the routing layer is deterministic, and it is where the "intelligence" lives

`selection.py` is TF-IDF over `coding_requests.txt`. It refuses to guess and
asks a clarifying question — good behaviour — but the questions are bad when
the corpus has no answer:

```
make a platformer game  ->  "Did you mean Canvas particle effect, Animated CSS
                             buttons, Click counter?"
```

Three wrong candidates, confidently presented. Note that **the model is not
involved in this decision at all**: `ChatEngine.plan()` calls the deterministic
router first, and only non-coding turns fall through to the weights. So today
the neural model cannot influence which game gets built. That is the single
biggest architectural thing to change — carefully, because 168 tests encode the
current behaviour and it is what makes routing reliable.

### 3.4 Gap D — no project on disk

`GeneratedProject` is a dict in memory. `to_artifacts()` shapes it for the HTTP
API. Nothing mkdirs, nothing writes files, nothing persists across turns beyond
`session.values`. Your requirement — *"the project and its files should exist
outside the model's context"* — is **not implemented**, though the in-memory
object is a fine starting point.

### 3.5 Gap E — nothing closes the loop

The pieces are all there and unconnected:

- `browser_probe` can evaluate `window.player.y` after dispatching `keydown → gravity()`. **Verified working.** So "did the jump actually lift the player?" is answerable *for DOM games*.
- It **cannot** answer it for canvas games: canvas 2D, layout geometry, and `requestAnimationFrame` are all unavailable (documented, measured in `reports/SUITE3A1_REPORT.md`). `js_snake`, `js_pong` and `canvas_particle_effect` are canvas.

So the loop exists for about half the library. That is a real constraint on
"test the prototype before improving it", and it needs a decision (§6).

---

## 4. Proposed architecture

One pipeline, six stages. The model is **stage 2 only** — it never sees or
emits the project.

```
 user message
      |
      v
[1] ROUTER        deterministic first (TF-IDF), model second for plan-shaped
      |           requests. Existing behaviour preserved for known templates.
      v
[2] MODEL  --->   BLUEPRINT (JSON, ~190 tokens, fits 512)
      |           game type, view, skills[], params{}, acceptance[]
      v
[3] RESEARCH      only when a needed skill is unknown: fetch -> SPEC (<=120 tok)
      |           cached by topic. Never collected raw text.
      v
[4] COMPOSER      blueprint -> project files on disk. Deterministic.
      |           skills are source code; composition = include + configure +
      |           namespace (obj_crate, obj_ground). Byte-exact, no model.
      v
[5] VERIFIER      syntax (existing coding engine)
      |           + behaviour (browser_probe, declared assertions)
      v
[6] EVALUATOR --> gaps vs the user's request -> back to [2] with a diff
```

### Stage 2 — what the model emits (this is the new training target)

```json
{"game":"platformer","view":"side",
 "skills":["player_run","gravity_jump","platform_collide","enemy_patrol",
           "health_damage","collect_coin","win_reach_goal","hud_score","pause_restart"],
 "params":{"gravity":0.6,"jump":-9,"speed":3,"lives":3},
 "accept":["jump lands on platform","touch enemy loses 1 life","0 lives shows game over"]}
```

188 tokens measured. **The training data becomes thousands of these**, not
thousands of games. That is why the 600M-token question changes completely:
the unit of data is a *decision*, not a *file*.

### Stage 3 — research

Today: nothing. Your requirement is "targeted searches, summarised into a
compact spec, not random videos". Design: a search adapter (offline corpus
first — MDN-style docs already in the repo's corpus plan; live search second,
gated), and its output is **always a bounded spec object**, never prose:

```json
{"topic":"double jump","mechanics":["coyote time","variable height","double-jump counter"],
 "values":{"coyote_ms":100,"jump_cut":0.5},"source":"..."}
```

The 120-token budget forces the summarisation. If it does not fit, it is not
research, it is a document.

### Stage 4 — composition, and the one hard technical problem

Composition is string assembly, but games are not independent functions. Two
skills both need a gravity constant, an input map, and a frame loop. Naive
concatenation produces `const GRAVITY` twice and two rAF loops.

**Honest answer: a rename-and-manifest pass, not string pasting.**

* every skill declares `needs` (slots) and `provides` (globals it owns)
* the composer rejects a blueprint with two providers of the same slot, or
  orders them and renames
* scene objects are instantiated with a namespace (`obj_crate_1`), so
  "collision" is a generic function over objects, not per-object code

This is real work — roughly the same size as `boxz/coding/` today — and it is
the part where a 30M model is not the bottleneck. **Anyone proposing to skip it
and "just have the model write the game" is back to 1,088 tokens.**

### Stage 5 — verification, split by what is actually verifiable

| game style | syntax | behaviour (headless) | visual |
|---|---|---|---|
| DOM/CSS | ✅ | ✅ click, keydown, dispatch, computed style, state via `eval` | computed styles only |
| canvas | ✅ | ⚠️ **state logic only**, by asserting on JS objects (`player.y`), never pixels | ❌ |
| 3D/WebGL | ✅ | ❌ | ❌ |

The prototype→test→improve loop you describe is **fully achievable for DOM
games today** and **conditionally achievable for canvas games** by requiring
skills to expose their state on a namespace the prober can read. That is a
design rule for skill authors, and it is cheap: `window.BOXZ = {player, enemies, score}`.

### Stage 6 — evaluation against the request

The blueprint already contains `accept[]`. Evaluation is: run those assertions,
plus check every skill the user's request implies is present. Missing skill →
back to stage 2 with "you planned 9 skills, the request also needs X". That loop
is bounded to N iterations, and it is *deterministic* — no model required once
the acceptance list exists.

---

## 5. What changes in training data

| | before (wrong) | after |
|---|---|---|
| unit | a whole game, ~1,100 tokens | a **blueprint**, ~190 tokens |
| volume | 95k games | ~95k blueprints is 18M tokens — 3% of the 600M budget |
| content | near-duplicate templates | request→plan, plan→repair, request→clarify, evaluate→gap |
| what is learned | memorised file text | **decision-making**: skill selection, ordering, params, acceptance |

The 600M token budget no longer needs to be filled with games. It needs to be
filled with **decisions**, and the same skill library can back many thousands of
distinct decisions legitimately (different game, different skills, different
params) without being a near-duplicate game file. This directly answers your
"not short answers, not near-duplicate complete games" instruction.

---

## 6. Decisions I need from you

| # | decision | my recommendation |
|---|---|---|
| **D1** | Does the model *select and order skills* (blueprint), or also *emit configured skill source*? | **blueprint only.** Fits 512, testable, no 2,500-token turns. |
| **D2** | Canvas games: accept state-level testing only, or require skills to expose `window.BOXZ` state? | **require the namespace.** Cheap, unlocks behaviour tests for canvas. |
| **D3** | Build `Skill` type + 12–15 core skills first, or extend templates by parameterising existing features (wrap, pause, collide)? | **skills first**, but re-express `js_snake`/`js_pong` internals as skills in the same pass so nothing is thrown away. |
| **D4** | Does the deterministic TF-IDF router stay in front of the model? | **keep it** for known templates; **let the model propose a blueprint** when routing says `clarify`, instead of asking the user a 3-wrong-candidates question. |
| **D5** | Research: offline docs corpus now, live search later (needs network + approval)? | **offline now.** Live search is a separate approval. |
| **D6** | 512 stays. Confirm the 30M/20k run is not restarted. | **confirm** — nothing in this plan needs a different context length. |

---

## 7. Status in the required buckets

**VERIFIED**
- 6 templates / 61 params / 3 file types; `js_snake` has wrap + self-collision implemented but unexposed.
- Model-only code emission is infeasible at ctx 512: 1,088 tokens for one snake game.
- Blueprint fits: 188 tokens; request+blueprint 221; one skill source 281.
- `browser_probe` works here: click→DOM mutation and computed-style reads return `ok:true`; `window.eval` can mutate and read game state.
- 168 coding-system tests pass (12 skipped). Existing routing behaviour is protected.
- Mechanic-level follow-ups are refused today ("add gravity and jumping").

**IMPLEMENTED BUT NOT FULLY TESTED**
- `apply_patch` / `Patch` — works for declared numeric params only; no mechanic semantics.
- `GeneratedProject` in-memory project — correct shape, no disk persistence.
- `CodingSession` follow-up continuity — tested for parameters, not for new features.

**NOT IMPLEMENTED**
- `Skill` concept (name, params, `needs`/`provides`, source, acceptance).
- Skill composer with slot conflict detection and scene namespacing.
- Project workspace on disk (files, versions, rollback).
- Research system (search adapter, spec summariser, cache).
- Model-emitted blueprint (grammar-constrained JSON decoding).
- Plan→verify→repair loop driven by acceptance assertions.
- Behaviour assertions for canvas state.

**BLOCKED**
- Visual/pixel verification: no browser, no canvas in jsdom, no Playwright download (network).
- GPU: still none in this environment (unchanged from the 30M report).
- Live web research: requires network approval.

**NOT APPLICABLE**
- Raising context to 1,024 — withdrawn; the design fits 512.

---

## 8. GO / NO-GO

**NO-GO on training, GO on building the engine — pending your answers to D1–D6.**

*(Historical: the engine has since been built. Current verdict and blockers:
`docs/ENGINE_READINESS.md`.)*

The reason is not caution. It is that training a blueprint-emitter before a
blueprint-executor exists would produce a model that plans things nothing can
build, and the val loss would not show it. The order has to be:

1. `Skill` type + ~12 core skills + composer (§4 stage 4) — **the real work**
2. blueprint schema + grammar-constrained decoding
3. browser_probe assertions wired as skill acceptance tests
4. repair loop
5. *then* dataset generation and training

Steps 1–2 are needed before a single training token is worth spending.

**Exact blockers to starting: your D1–D6 answers.**
Nothing else is blocked; the sandbox has Node, jsdom, and the full test suite.
