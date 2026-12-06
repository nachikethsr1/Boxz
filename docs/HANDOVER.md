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

## 5. Current measured state

```
suite   1382 passed, 56 skipped   (1364 + 18 new; baseline preserved)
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
layer has nothing to say — which is the case where coherence is worst. The next
patch should route the layer's *unhandled* turns through the existing checkpoint
(never a new model, never a new training run) and measure whether the output is
usable, with a test that says so honestly if it is not.

Do not start it before the current patch is reviewed. Do not merge PR #1 to
start it.
