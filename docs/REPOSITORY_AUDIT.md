# Repository audit

**Scope.** The whole checkout at branch `arena/982f5844-boxz`, with the engine
work complete. The five buckets are used exactly as required; every claim links
to something runnable.

**Verdict: the engine is GO as an engine. Training is NO-GO** (see
`docs/ENGINE_READINESS.md` §13).

---

## 1. What the repository now is

| area | path | state |
|---|---|---|
| model, tokenizer, training | `boxz/model`, `boxz/tokenizer`, `boxz/training`, `boxz/torch_engine` | unchanged; 30M checkpoint intact |
| chat + deterministic router | `boxz/chat`, `boxz/router.py` | intact, extended, not replaced |
| coding system | `boxz/coding` | unchanged; its tests still pass |
| **skills** | `boxz/skills`, `data/skills` | new; 18 skills + runtime |
| **planner** | `boxz/plan` | new; understanding, decision, blueprint, research, orchestrator |
| **verification** | `boxz/skills/verify.py` | new; jsdom harness over `window.BOXZ` |
| browser probe | `tools/browser_probe` | unchanged; used by the verifier |

Line counts: `boxz/plan` 2,665, `boxz/skills` 1,176, manifests + source in
`data/skills` (19 directories).

## 2. VERIFIED

Each item was executed, not inferred.

- **935 tests pass, 56 skipped, 0 failed** (`PYTHONPATH=. python3 -m pytest`,
  ~85 s). The 56 skips need a checkpoint or weights, not engine code.
- **Eight scenarios A–H** run through the real engine
  (`tests/test_integration_scenarios.py`, 20 tests):
  A 17 checks · B 31 · C 26 · E research-wanted (honest failure) · G 34 after a
  restyle · D and F modify without rebuilding · H refuses and names the gap.
- **Composer ordering** is stable and monotone; verified order for a platformer:
  `create_player → keyboard_controls → gravity_jump → simple_movement →
  platform_collide → ui_overlay → background_design → sprite_render → hud_score`.
- **Blueprint validation rejects** unknown tasks, unknown skills, undeclared
  parameters, out-of-range values, duplicates, unmet requirements and non-object
  input (`tests/test_blueprint.py`, 22 tests).
- **The verifier catches a real break**: disabling the collision test turns the
  landing assertions red and names the assertion (`tests/test_verifier.py`).
- **Research degrades honestly**: with an unreachable provider the result is
  `available: False` with a reason, never an empty spec and never a citation
  (`tests/test_research.py`, 22 tests).
- **The deterministic router still answers**; the planner only takes turns the
  router admitted it could not handle (120 chat/coding tests).
- **Compact blueprint**: 331 chars / ~83 tokens for an 11-skill platformer;
  round-trips through the same validator as JSON.

## 3. IMPLEMENTED BUT NOT FULLY TESTED

- **Repair** is exercised by deliberate sabotage, not by organic failure
  distributions. Its bounds and its "keep only if strictly better" rule are
  tested; its usefulness on real model output is not.
- **Research → plan** (`_apply_findings`) is tested with a stub provider only.
  No live endpoint has ever been called from this environment.
- **`HttpProvider`** is tested for its configuration errors, not against a real
  API.
- **The chat hybrid's model path** is unit-tested with stubs; a real model has
  never driven `PlannerAdapter.handle`.
- **`browser`-tier assertions** are reported as unverified. That is the honest
  report, and it is also an untested area: jsdom cannot lay out or paint.
- **`style_candy`, `touch_controls`** now compose into projects whose headless
  assertions pass (23 and 19 checks), but their palette/layout claims are
  `browser`-tier at best; nobody has looked at them.

## 4. NOT IMPLEMENTED

- Audio, 3D, multiplayer, leaderboards, persisted game state. Refused by name
  with alternatives, which is the designed behaviour, not a bug.
- Blueprint training dataset; grammar-constrained decoding; plan-quality
  evaluation set. These are the three D1 blockers.
- Skill versioning/migration: `version` is declared and unused.
- No dependency graph rendering for humans (the composer has one; nothing
  displays it).

## 5. BLOCKED

| blocker | effect | what would unblock it |
|---|---|---|
| no outbound network | research is fixture-only; scenario E verified only at the honest-failure branch | egress + a provider key |
| no real browser | `browser`-tier and visual claims unverifiable; "does it feel good" untested | Playwright download or a hosted browser |
| no GPU | no training, no inference benchmarks | a GPU host |

## 6. NOT APPLICABLE

- Raising context above 512 — the design fits (83–331 chars per plan).
- Replacing the 30M checkpoint — nothing in the engine requires it.
- Rewriting the router — it works and it is the fallback.

## 7. Defects found and fixed during this work

These are listed because each one was a silent failure that tests alone did not
catch, and they say more about the system's maturity than the pass count does.

1. **`{{ }}` in a template that is never `.format()`-ed** produced an invalid
   block statement: the shipped page ran *no skills at all* while every
   "does it compile" check passed. Found by loading the page in jsdom.
2. **Parameters were JSON-quoted in CSS** — `background: "#fff4e6"` is invalid
   and the browser drops it silently. Every theme looked applied and painted
   nothing. Found by computing styles in jsdom.
3. **`requires` was used for ordering**, which inverted the physics pipeline
   (`simple_movement` before `gravity_jump`), making the player jitter on the
   floor. Fixed by splitting existence (`requires`) from ordering (`after`).
4. **Plain Kahn ordering** emitted a node as soon as it was ready, so phases
   interleaved. Replaced with strictest-predecessor rank.
5. **`touch_controls` and `keyboard_controls` both owned `system:controls`** —
   the composer refused the plan, correctly. The *design* was wrong: touch is
   policy over one input path, not a second input system.
6. **A landing assertion was vacuous** (`y < height` passed with the body 28px
   inside the floor). Replaced with a resting-position check.
7. **`ui_overlay`'s `.css` and `.js` were dropped** because the composer treated
   the skill as "markup-only". Files are now dispatched by language, not by
   skill name.
8. **`available()` meant "configured"**, so a configured-but-unreachable
   provider produced an empty spec that looked like "the web has nothing to
   say". Now a dead network yields `available: False` with a reason.
9. **A "no-op change" was reported as a change** ("controls now use arrows" on a
   project that already did). Now reported as `no_change_needed`.

## 8. GO / NO-GO

**GO** on the engine as an executor: it builds, tests and repairs real projects
from a sentence, and it reports the limits of what it tested.

**NO-GO** on D1 training: the dataset, the decoding constraint and the
evaluation set do not exist, and no model has ever driven the proposer seam.
See `docs/ENGINE_READINESS.md` §11–13.

Nothing in this audit was produced by lowering a bar. Where a claim could not be
tested, it is in §4/§5 rather than in §2.
