# Project handover

A standing, self-contained orientation for whoever works on this repository next.
It does not replace the architecture document — it tells you where you are, what
was just done, and what is still wrong. Read this first, then
[`ENGINE_ARCHITECTURE.md`](ENGINE_ARCHITECTURE.md) for the design.

---

## 1. Where you are

| | |
|---|---|
| Branch | `arena/982f5844-boxz` |
| Base | `01f4e1d` on `main` |
| Commits | `eb3cd0e` patch 1 · `d55ac56` patch 2 · patch 3 on top |
| Pull request | **#1, OPEN, unmerged** — deliberately not merged |
| Python | 3.11.2 |

Run the suite and the held-out audit with:

```bash
PYTHONPATH=$PWD python3 -m pytest                       # 1382 passed, 56 skipped
PYTHONPATH=$PWD python3 -m boxz.nlp.validation.report   # 262/262, 0 exposed
```

Do not merge the pull request without being asked to.

---

## 2. What Boxz is, in one paragraph

A user describes a game in conversation; Boxz designs it, picks skills from a
registry, composes them into a real `index.html` / `style.css` / `game.js`, and
then **runs the result in a headless browser and reports what it measured**. The
pipeline is conversation → requirements → decision → blueprint → composer →
artifact → verification. `docs/ENGINE_ARCHITECTURE.md` §2 draws it.

The property that matters most when you change anything: a claim of success is
only allowed if an assertion in `data/skills/*/skill.json` ran the artifact and
passed. "It should work" is not a result here.

---

## 3. Patch 1 — confirmed requirements reach the build (`eb3cd0e`)

**Problem.** The conversation layer produced confirmed decisions and handed them
to the planner. The planner appended them to the request sentence and re-read
them as English, where "villain is robot" reads as chat. Four turns of design
produced a generic platformer.

**Fix.** `boxz/plan/requirements.py` turns confirmed phrases into facts; the
decision engine consumes facts, not prose. Unrealisable requirements are
**refused by name**, never dropped. A requirement is stamped with the project in
force when it was decided, so changing the subject drops it from the next build
while still remembering it.

**New capability.** The vocabulary had nowhere to land, so two skills were added:
`villain` (one named antagonist: identity, health, a kind that draws differently,
an ability on a cooldown) and `quest` (ordered objectives). See
`data/skills/villain/` and `data/skills/quest/`.

**Verified by** `tests/test_requirement_handoff.py`, 13 tests, asserting against
the blueprint, the skill parameters and the artifact — not the source text.

---

## 4. Patch 2 — identity, so two villains can coexist

**Problem.** Two defects, both measured before anything was changed:

1. The whole reference conversation (`"Add a robot villain."`, `"Give the dragon
   fire breath."`, …) fell through to `"Got it."` — nothing was recorded.
2. Where it did work, decisions were keyed by role: `role:villain`. A decision
   replaces whatever is in its slot, so the dragon **superseded** the robot. One
   character was designed and one was built.

**The idea.** *Identity is separate from kind.* A villain has a stable
`identity` (`villain_dragon`) and a mutable `kind` (`dragon`, later `ghost`).
Changing the kind changes the look and nothing else. Slots are keyed by
identity:

```
role:villain                  the one unnamed antagonist  (every Patch 1 path)
role:villain:robot            one identified antagonist
role:villain:robot.ability    one property of one antagonist
```

All three round-trip losslessly, and the unnamed form keeps its Patch 1 meaning,
which is why single-villain conversations needed no change.

**Where the code is.**

| file | role |
|---|---|
| `boxz/chat/identity.py` | the naming rule, in one place: `EntityRef`, `parse_slot`, `make_slot`, `kind_of`, `identity_for`, `villain_slots` |
| `boxz/chat/conversation.py` | the `Villain` dataclass and `ConversationState.villains`; the extraction regexes; `resolve_villain()` |
| `boxz/chat/conversation_engine.py` | `_extract_villains()`, `_remember_property()`, `_villain_reply()`, the ambiguity short-circuit |
| `boxz/plan/requirements.py` | `VillainSpec`, `RequirementSet.villains`, `cast_from_context()` |
| `boxz/plan/decision.py` | builds the `villains` roster parameter |
| `boxz/skills/schema.py`, `composer.py` | the `json` parameter type, so a cast is emitted structurally |
| `data/skills/villain/main.js`, `skill.json` | builds N objects from `CAST`, each with its own kind/ability/health |

**Behaviour that is now asserted, not hoped for:**

- two villains coexist and keep distinct identities;
- each keeps its own ability, health and final-boss flag;
- "make the dragon a ghost" changes the look, keeps `villain_dragon`;
- "remove the robot" leaves the dragon and takes the robot out of the artifact;
- "add another dragon" makes a second dragon instead of replacing the first;
- an ambiguous reference with two villains **asks and changes nothing**;
- a Patch 1 single-villain conversation is byte-for-byte unchanged in meaning;
- a cast does not leak into the next project.

**Verified by** `tests/test_multi_villain.py`, 18 tests. The behavioural claims
go through `tools/browser_probe/probe.mjs` and read `BOXZ.villains` at runtime;
none of them parse generated source.

**A regression this patch found and fixed.** `enemy_patrol` registered its
update without `always`, but `simple_movement` registers *with* it. When the
villain's shots ended the run mid-`BOXZ.step(400)`, integration kept running and
the lane controller did not, so enemies drifted out of their lanes and
`enemy_stays_in_lane` failed. The lane is `enemy_patrol`'s contract, so it now
enforces it whether or not the run is over. This was latent in the baseline —
it only surfaced once the villain killed the player earlier in the step.

---

## 4b. Patch 3 — streaming and trace consistency

**Problem.** `reply_stream` had its own pipeline. It consulted the router and the
coding templates, then went to the weights; it never asked the conversation
layer. With the layer on, the same greeting produced a friendly sentence on
`/api/chat` and raw model bytes on `/api/stream`.

**Fix.** `ChatEngine._resolve_turn` is the single decision both entry points
use. It returns `None` only when the weights must speak; `reply` and
`reply_stream` both call it, so they cannot drift again. A routed turn streams
as one chunk and generates zero tokens.

**The UI half.** The demo inferred the route from `!tools.used_math`, which is
wrong for every conversation-layer turn and every planner turn. `ChatReply.trace`
now states the route, whether the model ran, and the real token count — `None`
rather than `0` when nothing was generated, because a zero invites the reader to
think it was measured.

| `finish_reason` | source | model invoked | tokens |
|---|---|---|---|
| `conversation_*` | conversation | no | `None` |
| `plan_*` / `coding_*` / `clarification` / `math_engine` | tool | no | `None` |
| `stop` / `length` / `context` | model | yes | real count |

A build handoff reports both halves: `conversation layer · build → planner verified`.

**Files.** `boxz/chat/tracing.py` (new), `boxz/chat/engine.py`
(`_resolve_turn`, `_model_reply`, `StreamedReply`), `boxz/app/server.py` (the
final SSE frame), `boxz/app/static/index.html` (`traceLine`).

**Verified by** `tests/test_stream_trace.py` (26 tests), and by driving the live
`/api/stream` endpoint against `checkpoints/boxz-30m-step400` — see §5.

**Two bugs found on the way.** `_resolve_turn` recorded the user message before
returning `None` (the model path recorded it again → two user turns per
message), and `reply_stream` never recorded the user message for a model turn
(the next prompt was missing it). Both fixed; both asserted.

## 4c. Patch 4 — the learning-rate schedule

**Problem.** `checkpoints/boxz-30m-step400/config.json` trained with
`warmup_steps=500` and `max_steps=400`. The run ended at step 399, still inside
warmup, with lr `3.2e-4` — 80% of the intended peak `4e-4`. Cosine decay never
began and `min_lr` (`4e-5`) was never reached. Nothing raised; the checkpoint's
own history shows the linear climb stopping at `3.2e-4`.

`configs/boxz-30m.json`, the maintained 30M config, is **not** defective: it has
`max_steps=20000, warmup_steps=500`. Only the saved run config was broken. It is
left untouched as historical evidence.

**Fix.** `LRSchedule.__post_init__` now validates, reporting every fault at once:

| rule | severity |
|---|---|
| `warmup_steps > max_steps` | fatal — the peak is never reached |
| `warmup_steps == max_steps` | advisory — no decay phase (short smoke runs) |
| non-positive / non-finite `lr` | fatal |
| negative / non-finite `min_lr`, or `min_lr > lr` | fatal |
| `min_lr == lr` on a decaying mode | fatal — nothing would decay |
| unknown mode, negative or non-integer steps | fatal |

`LRSchedule.set_max_steps()` re-validates, and `Trainer.resume` uses it, so a
checkpoint cannot restore an incoherent horizon. `preflight` gained an
`lr_schedule` check, so `train --config` refuses before loading anything.
`SFTConfig` validates on construction too.

**Corrected config.** `configs/boxz-30m-step400-corrected.json`:
`max_steps 1000`, `warmup_steps 50`, `lr 4e-4`, `min_lr 4e-5` — same 10:1 ratio
as the rest of the 30M family, warmup 5% of the run rather than 100%.

| step | before (400/500) | after (1000/50) |
|---|---|---|
| 0 | 8.0e-7 | 8.0e-6 |
| peak | never reached | 4.0e-4 at step 49 |
| final update | 3.2e-4 (80% of peak) | 4.04e-5 |
| documented end | — | 4.0e-5 (`min_lr`) |

**Verified by** `tests/test_lr_schedule.py` (42 tests) and by stepping a real
`Trainer` for 60 steps and reading the applied lr: peak exact at step 9,
monotone decay after, ending 4.04e-5.

**Test fixtures changed, not assertions.** Five short-run fixtures inherited
`warmup_steps=100` (pretrain) or `20` (SFT) while asking for 2–4 steps — the same
incoherence, in test code. They now set a warmup that fits. No assertion was
weakened.

## 5. Current measured state

```
suite   1451 passed, 57 skipped   (1409 + 42 new for patch 4; baselines preserved)
audit   262/262 dimensions, 0 exposed
build   2-villain cast -> verified, 11 skills, 33 behaviour checks, 0 failures
```

The reference conversation from the brief, end to end:

```
"Add a robot villain."            -> Added a robot villain.
"Add a dragon villain."           -> Added a dragon villain (villain_dragon).
                                     That is 2 now: robot, dragon.
"Give the robot a laser."         -> The robot villain's ability is laser now.
"Give the dragon fire breath."    -> The dragon villain's ability is fire breath now.
"Make the dragon the final boss." -> The dragon villain is the final boss now.
"Build it."                       -> verified; 33 checks passed, 0 failed
```

and in the artifact, `villain_robot {robot, laser, 34x40}` and
`villain_dragon {dragon, fire_breath, final_boss, 56x44}`.

---

## 6. Known limitations, honestly

- **Identity is parsed by regex, not understood.** The LUE was measured on nine
  phrasings and returns no entity at all. "Change its ability" works because a
  previous turn established focus; an antecedent three turns back and unnamed
  will not resolve.
- **Same-kind villains are numbered, not named.** `villain_dragon` and
  `villain_dragon_2` are distinct but the user cannot choose which one "the
  dragon" means once there are two.
- **A cast is fixed at build time.** Parameters are validated once at compose
  time, so nothing in the generated game can gain or lose a villain at runtime.
  Adding one rebuilds.
- **The art table is finite.** ~18 kinds are drawn distinctly; a kind outside it
  is built and named but rendered as a generic shape.
- **"The villain has three phases" is `health: 3`**, not a state machine.
  Phase state machines are explicitly out of scope.
- **Conversation memory is in-process and turn-based** — no cross-session recall,
  no compaction, lexical retrieval.
- **The neural model speaks for nothing Boxz can answer itself.** Replies are
  templated; the weights only speak when the layer has no reply, and on the
  current checkpoint that speech is not coherent English. That is phase 2 of the
  conversational engine and it has not been started.
- **The conversation layer is opt-in** (`use_conversation=True`). The served app
  gets it; the default path does not.
- **On the deployed path almost every turn is the conversation layer.** Measured
  live: `"hello"`, `"the cat sat on the mat"` and `"write something interesting"`
  were all `conversation_casual`. The layer's casual replies are templated, so
  whether the weights are ever asked in practice depends on the layer declining
  — which on the ordinary greeting-shaped input the demo receives it rarely
  does.
- **`reply_stream` yields text only.** The route and token accounting live on
  `engine.stream_reply(...).reply` / `.trace`. A caller that uses the bare
  generator gets the same words and no metadata, which is the API that existed
  before this patch.

---

## 7. Remaining architectural issues

1. **The LUE has no entity model.** Everything identity-related is regex in the
   chat layer. This is why pronoun resolution is shallow and why an identity
   cannot be carried across a paraphrase. The honest fix is for the LUE to emit
   entities; that was measured as out of scope for this patch.
2. **Skill parameters are static.** A cast is a build-time `json` parameter, so
   the game cannot change its own cast. Any "the villain summons an ally" design
   needs a runtime spawn contract, which does not exist.
3. **The kind table and the ability table are separate finite lists.** A new
   kind needs a draw branch; a new ability needs a projectile branch. Neither
   degrades gracefully.
4. **`UNMODELLED` is a finite absence list** (§13). A request naming a
   capability outside both the registry and that table is reported as an unknown
   *word*, not a missing *capability*.
5. **Verified and playable are different claims.** jsdom cannot make
   layout-dependent visual claims; those are reported as needing a real browser
   rather than asserted.

---

## 8. Next recommended patch

**Conversational engine phase 2: let the existing neural model speak.** The
layer's replies are templated today, and the model is only consulted when the
layer has nothing to say — which is the case where coherence is worst. The
measured problem is now sharper than it was: on the live endpoint the layer
answered every greeting-shaped message itself, so the weights were never asked
at all. The next patch should route the layer's *unhandled* turns through the
existing checkpoint (never a new model, never a new training run), decide which
turns genuinely need generated language, and measure whether the output is
usable — with a test that says so honestly if it is not.

Do not start it before the current patch is reviewed. Do not merge PR #1 to
start it.
