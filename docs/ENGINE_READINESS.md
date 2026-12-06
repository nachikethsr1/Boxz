# D1 readiness report

**Question this report answers:** is the engine ready for D1 training to begin?

**Answer: NO-GO, and the reason is not caution.** The engine is implemented and
verified — but the training *target* does not exist yet in the form the trainer
needs, and the model's only job (proposing a blueprint) has never been exercised
by a model, only by stubs. Training today would fit a model to a schema that is
finished while its training data, its decoding constraint and its evaluation are
not.

Everything below is measured, not asserted. Commands and file paths are given so
the numbers can be re-derived.

---

## 1. Is the skill system real?

**Yes — 18 skills plus infrastructure, each with working source.**

`data/skills/*/`: 19 directories (`_runtime` + 18 skills). Each has a manifest
declaring id, category, version, params with types/bounds, `requires`,
`provides`, `after`, `conflicts`, `assertions` with tier, and `docs`, plus the
source that implements the behaviour.

| bucket | finding |
|---|---|
| VERIFIED | 18 skills load, validate and compose. Ordering verified: `create_player → keyboard_controls → gravity_jump → simple_movement → platform_collide → ui_overlay → background_design → sprite_render → hud_score`, registration numbers monotone 2,3,4,5,6,8,9,100. |
| VERIFIED | Every skill's `headless` assertions run in jsdom against `window.BOXZ`. |
| IMPLEMENTED BUT NOT FULLY TESTED | `browser`-tier assertions (layout/paint) are reported as unverifiable here, not as passing. |
| NOT IMPLEMENTED | audio, 3D, multiplayer, persistence of game state between sessions. These are refused by name. |

Nothing in the catalogue is a name without an implementation. A schema test
fails if a non-`_` skill declares no assertions.

## 2. Does the composer resolve conflicts architecturally?

**Yes, and it found two real bugs by doing so.**

- Exclusive slots refuse a second provider by name (`style:theme` between the two
  themes; the error names the slot and both skills).
- Ordering is `rank = max(phase*10, max(rank(dep)+1))` over `after` edges,
  cycle-checked. Plain Kahn was wrong: it emitted `simple_movement` before
  `gravity_jump`, which made the player jitter on the floor.
- `requires` was originally used for ordering and inverted the physics pipeline.
  Splitting existence (`requires`) from ordering (`after`) fixed it. This is why
  a new skill declares both.
- `touch_controls` and `keyboard_controls` collided on `system:controls`. The
  composer refused the plan; the *design* was wrong, and the fix was to make
  touch policy on top of one input path rather than a second input system.
  No special case was added to the composer.

There is no per-case hardcoding and no blind concatenation: a skill contributes
source written against a shared contract, and the slot/phase model decides
placement.

## 3. Is the blueprint safe to accept from a model?

**Yes — it is the security boundary, and it is tested adversarially.**

`parse_blueprint` rejects unknown task, empty skills, unknown skill id,
undeclared parameter, out-of-range value, duplicated skill, unmet requirement,
and non-object input; `validate_semantic` adds slot/conflict/dependency checks.
Tests feed hostile input (`rm_rf` as a skill, `teleport` as a parameter, a
string instead of an object) and assert rejection.

The model is consulted only where the deterministic rules are unsure — a known
genre does not call it at all (`test_the_model_is_only_consulted_where_the_rules_are_unsure`).
A rejected proposal is recorded in the trace and the deterministic plan runs.

## 4. Does it fit 512 tokens?

**Yes, with margin.**

| form | chars | ~tokens (4 chars/tok) |
|---|---|---|
| full blueprint JSON (11 skills) | 1246 | ~311 |
| compact (`render_compact`) | 331 | ~83 |
| compact with acceptance included | 817 | ~204 |

(Measured: `compact(bp, reg)` on the scenario-B platformer. Acceptance criteria
are derived from the chosen skills, so they are omitted from the plan by
default and restored by the executor — including them would create a second
source of truth that can disagree with the registry.)

The compact form drops empty keys and parameters already at their registry
default, and parses back through `parse_blueprint`, so it cannot bypass a rule.
Schema prompt is capped at 1600 chars by truncating the *catalogue* only — a
truncation never drops the rules (`test_the_schema_prompt_truncation_never_drops_the_rules`).

## 5. Does execution actually produce working projects?

**Yes, but "working" has a stated boundary.**

| scenario | outcome | tested |
|---|---|---|
| A "blue box, arrow keys" | build | 17 passed, 1 needs a real browser |
| B platformer, 3 hearts, queen | build | 31 passed, 1 browser |
| C snake that wraps | build | 26 passed, 1 browser |
| D add gravity to existing player | modify (added_skills) | project verified |
| E game inspired by an unfamiliar title | research needed | see §8 |
| F WASD → arrows | modify (parameter) | verified |
| G "look more polished" | modify (added visual skills) | 34 passed, 1 browser |
| H 3D WebGL + boss | refuse | names the gap and what exists |

Projects are written to a workspace on disk; only a path, summary and failures
return. The project never enters the context.

## 6. Can it test behaviour, and does it admit what it cannot?

**Yes. The tiers are the honesty mechanism.**

`headless` assertions run in jsdom against `window.BOXZ` and are the only ones
reported as passing. `browser` assertions are reported as **"needs a real
browser"** — never as a pass. `human` (does it feel good) is never automated and
is stated as outstanding.

The verifier was proved to catch real breakage: disabling the collision test
turns the landing assertions red; breaking the landing clamp is detected and the
failing assertion is named. An assertion that cannot fail is treated as a defect.

## 7. Does repair work and is it bounded?

**Yes: narrow, recorded, bounded.**

Repair may adjust a parameter an assertion implicates, is kept only if it
strictly improves the result and breaks nothing, and stops at `max_repairs`
(≤5) or on a repeated attempt. Every attempt records `attempt`, `reason`,
`fixed`, `broke`. A plan invalid at `validate` never reaches the filesystem.

## 8. Is research real, or a hardcoded list?

**The pipeline is real; the network is not reachable here, and the engine says so.**

Provider abstraction with `search`/`fetch`/`available`/`reachable`:
`WikipediaProvider` (public API, no key), `HttpProvider` (any JSON endpoint via
`BOXZ_SEARCH_URL`, key by env var *name*), `NullProvider`. No scraping of
private endpoints; no credential literal in the source (a test asserts this).

Bounded: ≤5 queries, ≤4 results each, ≤6 pages, 400 KB/page, 1 retry, 10 s
timeout. Extraction strips nav/script/style; dedupe by fingerprint;
provenance per claim (URL, title, retrieval time, query, excerpt) with a tag of
`source` / `interpretation` / `assumption` / `unknown`.

In this sandbox the provider is configured and unreachable. The result is
`available: False, reason: "the search provider is configured but unreachable
from this environment"` — not an empty spec, and not an invented citation. The
"research must change the plan" link (`_apply_findings`) is implemented and
tested with a stub provider, but **has never run against the live internet**.
That is a real gap, and it is why scenario E cannot be declared end-to-end
verified.

## 9. Is the chat integration non-destructive?

**Yes.** The deterministic router is intact; the planner takes a turn only when
the router admitted uncertainty, planner exceptions are swallowed into
`last_plan`, non-build questions go back to the model, and a successful run
updates `current_project`. 120 chat/coding tests still pass.

## 10. Test suite status

`pytest`: **935 passed, 56 skipped, 0 failed** (~87 s).

Engine-specific files:

| file | tests | covers |
|---|---|---|
| `tests/test_skills_schema.py` | 22 | manifest validity, assertion presence, tiers |
| `tests/test_skills_composer.py` | 17 | ordering, slots, params, determinism, config-before-skills |
| `tests/test_verifier.py` | 9 | headless tier, breakage detection, browser tier reporting |
| `tests/test_blueprint.py` | 22 | strictness, adversarial input, compact round-trip, budget |
| `tests/test_decision.py` | 19 | taxonomy and policy branches |
| `tests/test_orchestrator.py` | 12 | validation, persistence, repair bounds, structured result |
| `tests/test_research.py` | 22 | providers, bounding, provenance, honest failure |
| `tests/test_integration_scenarios.py` | 20 | scenarios A–H through the real engine |

56 skips are model/training tests that need a checkpoint or weights, not
engine gaps.

## 11. What is still missing before D1?

| # | gap | why it blocks training | effort |
|---|---|---|---|
| 1 | **No training dataset for the blueprint schema.** The generator does not exist; the schema is finished but nothing emits `request → compact blueprint → outcome` triples. | The training target is the dataset. Without it there is nothing to fit. | medium |
| 2 | **No grammar-constrained decoding.** The model can emit invalid JSON; the validator catches it, but training on plans that need validation is training on failures. | The decode constraint and the validator must agree, or val loss measures syntax luck. | medium |
| 3 | **The proposer seam has only ever been driven by stubs.** | A model has never actually proposed a blueprint into the pipeline. This is the single untested interface in the loop. | small |
| 4 | **Research has never run live.** | Scenario E is verified only at the "honest failure" branch. | small (needs network) |
| 5 | **`browser`-tier acceptance is unverified.** | Not blocking for D1, but "the game looks right" is not covered. | needs a real browser |
| 6 | **No evaluation set for plan quality.** | Without one, "did the model learn to plan" cannot be answered. | small |

## 12. Bucket summary

**VERIFIED** — 18 skills with source and assertions; composer ordering/slots/
params; strict blueprint + adversarial rejection; compact form under budget;
decision taxonomy; orchestrator validate→execute→verify→repair with honest
reporting; eight scenarios end-to-end; 935 tests; verifier proven by deliberate
breakage; `render_compact`; research pipeline with stub provider and honest
unreachable path; touch and candy palettes composing into tested projects.

**IMPLEMENTED BUT NOT FULLY TESTED** — repair (exercised with sabotage, not with
organic failure distributions); research finding→skill mapping (stub only);
`HttpProvider` (no live endpoint); chat hybrid planner path (unit-tested,
model-driven path needs a model).

**NOT IMPLEMENTED** — blueprint training dataset; grammar-constrained decoding;
plan-quality evaluation set; audio/3D/multiplayer/persisted game state.

**BLOCKED** — live web search (network egress closed here); pixel/visual
verification (no real browser); GPU (none available).

**NOT APPLICABLE** — raising context beyond 512 (design fits); replacing the
30M checkpoint (not needed).

## 13. GO / NO-GO

**NO-GO on D1 training. GO on closing gaps 1–3, which are the only blockers
that are actually about the engine.**

The engine can build, test and repair a project from a request today. What does
not exist is the *thing to train on* (#1), the *decoding guarantee* (#2), and
*evidence that a model can drive the seam at all* (#3). Training before those
three would produce a model whose plans are validated by an engine that was
never exercised by a model — and val loss would not show it.

No training run has been started, no architecture or context length has changed,
and the 30M checkpoint is untouched. D1 begins on explicit approval only.
