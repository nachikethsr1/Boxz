# The Boxz engine

**What this document is.** The architecture of the part of Boxz that turns a
sentence into a running, tested project. It describes what is implemented, what
is verified, and where the seams are. It is not a plan.

**Status.** Implemented and verified by `pytest` (935 passed, 56 skipped) and by
eight end-to-end scenarios driven through the real engine. Nothing below is
described as working because it should work.

---

## 1. Why the engine exists

A language model emits text. A game is not text: it is a program with state, an
update order, and behaviour that either happens or does not. The engine's job is
to make the model's contribution *small, checkable and safe*:

- the model contributes a **plan** (skill ids and parameters), never source;
- the plan is validated against a registry that the model cannot extend;
- execution, testing and repair report what was observed, not what was intended.

The 30M model is not special here. It is one possible *proposer*, and it enters
at one seam (§7). Everything else works without it.

## 2. The pipeline

```
user text
   |
   v
[ understanding ]  structured request: task, genre, concepts, constraints,
   |               colours, counts, gaps, unknowns
   v
[ decision ]  ---- build | modify(parameter|skill|none) | clarify | refuse | answer
   |      \
   |       \-- research (only when the engine does not know the domain)
   v
[ task state ]  task_state.py: goals, entities, requirements, constraints,
   |            unknowns, dependency graph, completion criteria  (observes;
   |            the decision below is unchanged -- see 3a)
   v
[ blueprint ]  validated: task, goal, skills[{id,params}], order, acceptance
   |
   v
[ orchestrator ]  validate -> resolve -> compose -> write -> execute -> verify
   |                                                              |
   |                                                              v
   |                                                        [ repair ] bounded
   v
project on disk (outside the context) + structured result
```

Planning, execution, testing, repair and the final response are separate
modules with separate return types. No stage reaches back into an earlier one;
a repair produces a new composed project and a new test report.

## 3. Decision engine

`boxz/plan/decision.py`, `boxz/plan/understanding.py`.

`understand(text, registry)` produces an `Understood`: `task`, `genre`,
`concepts`, `skills`, `gaps`, `colors`, `counts`, `preferences`, `constraints`,
`unknown_entities`, `needs_research`, `needs_clarification`, `assumptions`.
Task type is **not** game-only — `build_game`, `build_ui`, `modify_project`,
`explain`, `research`, `math`, `chat`.

The decision is a small policy, each branch traceable:

| outcome | when | guarantee |
|---|---|---|
| `build` | a build/UI request with at least one real skill | blueprint present |
| `modify` | a change to an existing project | never rebuilds from templates |
| `clarify` | missing target, ambiguous request, out-of-range value | quotes the bound / asks the question |
| `refuse` | a fatal capability gap (`3d`, multiplayer, …) | no blueprint; names what exists |
| `answer` | explain / chat / math | no project |

Modification is three-tiered, and the tier is recorded as `reason`:
`parameter` (a declared value moves) → `added_skills` (a capability is added) →
`no_change_needed` (nothing attributable; says so instead of rebuilding). A
"change" that sets a value the project already has is reported as
`no_change_needed`, not as a change.

Clarification is asked only when a **default would be unsafe** — which project
to modify, a value outside its declared range, a request with no actionable
content. A missing colour is not a question; it is an assumption, and the
assumption is listed in the blueprint.

## 3a. Task state and reasoning layer (phase 1)

`boxz/plan/task_state.py`, `boxz/plan/reasoning.py`.

The decision engine answers *which skills*. Nothing between "understood" and
"planned" answered what the problem **is**: its goal, its parts, which part must
precede which, what was forbidden, and what cannot be done. `Blueprint` is a
skill list and `Understood` is a reading of the words; neither carries ordering
or a capability report. This layer adds exactly that and nothing else.

```
StructuredUnderstanding (LUE)  ─┐
                                ├─► build_task_state() ─► TaskState
Understood (planner reading)   ─┘                          ├ goals/subgoals (g01, g01.s1)
                                                           ├ entities (stable ids)
                                                           ├ requirements (required|forbidden)
                                                           ├ constraints (incl. unsatisfiable)
                                                           ├ unknowns (missing capability/dependency)
                                                           ├ DependencyGraph (order, cycles, uncompletable)
                                                           └ completion criteria + status
```

* **The meaning is stored verbatim.** `lue` is `StructuredUnderstanding.to_dict()`
  and is restored through that schema, not through this one, so a change here
  cannot rewrite what the user meant. The planner's own reading is kept beside
  it: a disagreement between the two is a finding, not something to resolve
  silently.
* **Decomposition is registry-driven.** A goal is one concept, realised by real
  skill ids; a subgoal carries that skill's `requires`/`provides`. Dependency
  edges come from `requires`/`provides`/`after` in the manifests, so adding a
  skill changes the graph without this module changing. Only two tables are
  hand-written, and both are about things a manifest *cannot* describe:
  `UNMODELLED` (capabilities that do not exist) and `CONSTRAINT_CONFLICTS`
  (pairs that cannot both be true).
* **Every failure mode is data, not an exception.** Cycles are found with Tarjan
  and named; a cyclic graph yields **no** order rather than a partial one,
  because a caller executing a partial order has executed an unsafe plan.
  Dangling edges, unsatisfiable slot requirements and absent skills all appear in
  `graph`/`unknowns`/`capabilities`.
* **The planner is untouched.** `ReasonedPlanner.handle()` runs the unchanged
  `DecisionEngine` and returns its `Decision` byte-identical, plus a
  `PlanComparison`. Corrections are opt-in (`apply_corrections`) and only ever
  drop a forbidden skill or add one a stated goal needs; a missing capability
  changes nothing, because it cannot be fixed by editing a list.

Current findings, kept as tests rather than as prose: a request saying *"no
coins"* still builds `collectible` (the LUE extracts the negation; the planner
consults only its own concept table), and a request for a capability that does
not exist (*quiz*, *tower defence*) builds a shell and reports it. The layer
reports both; fixing the planner is a separate, evidence-led change.

## 4. Skills

`boxz/skills/schema.py`, `registry.py`, `composer.py`, `verify.py`;
`data/skills/*/skill.json` + source. 19 directories: `_runtime` plus 18 skills.

A manifest declares `id`, `name`, `description`, `category`, `version`,
`files`, `params` (type, default, min/max), `requires`, `provides`, `after`,
`conflicts`, `assertions` (with `tier`), `docs`. See
`docs/HOW_TO_ADD_A_SKILL.md`.

Two declarations that are deliberately separate:

- `requires` = **existence** ("a player object must already be in the scene");
- `after` = **ordering** ("register me after `gravity_jump`").

Conflating them inverted the physics pipeline once. It is the single most
important schema decision in the skills layer.

## 5. Composer

`Composer.compose(selections, title, project_params)` → three files.

- **Ordering** is `rank = max(own_phase*10, max(rank(dep)+1) for dep in after)`,
  cycle-checked by a Kahn count before sorting. Phases: core 0, visual 10,
  entities 20, input 30, physics 40, motion 42, rules 50, ui 90. Registration
  order is monotone in composed order, so two skills can never swap at runtime.
- **Slots** are the only channel between skills. An exclusive slot (`system:controls`,
  `style:theme`, …) refuses a second provider by name.
- **Parameters** are substituted as language-correct literals: a JSON string in
  JavaScript, a bare token in CSS (quoted CSS colours were silently dropped by
  the browser — a theme looked applied and painted nothing), escaped in HTML.
  An undeclared or unsafe placeholder is a build error.
- **No concatenation.** A skill is a declaration plus source written against a
  shared contract; conflicts are resolved by the slot/phase model, not by
  ordering hacks or per-case special-casing.

Verified order for a platformer:
`create_player → keyboard_controls → gravity_jump → simple_movement →
platform_collide → ui_overlay → background_design → sprite_render → hud_score`.

## 6. Blueprint

`boxz/plan/blueprint.py`. Strict schema; the model output boundary.

`parse_blueprint(raw, registry)` rejects: unknown task, empty skills, unknown
skill id, undeclared parameter, out-of-range value, duplicated skill, unmet
requirement, non-object input. `validate_semantic` adds slot/conflict/dependency
checks. Errors are collected, not short-circuited.

Serialisation for a 512-token context: `render_compact()` /
`from_compact()`. Compact drops empty keys, drops parameters already at their
registry default, and emits one line per section — and it parses back through
`parse_blueprint`, so it cannot bypass a rule.

Measured on the scenario-B platformer (11 skills): full JSON **1246 chars**;
compact **331 chars** (~83 tokens at the 4-chars-per-token rule of thumb);
compact with acceptance included **817 chars**. Acceptance criteria are derived
from the skills, so the plan usually does not need to carry them. See
`docs/examples/platformer_session.json`.

## 7. Model integration (the seam)

`DecisionEngine(registry, proposer=..., use_model=True)`.

`proposer(text, schema) -> dict` is the *only* place a model touches the engine.
Its output goes through `parse_blueprint` and `reconcile` exactly like anything
else: it may choose parameters and add decorative capabilities, and it may not
drop a stated requirement or invent a skill. A rejected proposal is recorded in
the trace and the deterministic plan is used.

The model is consulted **only where the rules are unsure** — an unfamiliar game
to emulate, a genre outside the table, or research findings that need
interpreting. A known genre does not call the model at all. That keeps the
engine working when the model is weak, absent, or wrong, and keeps the
deterministic path auditable.

## 8. Execution and repair

`boxz/plan/orchestrator.py`. Stages: `validate → compose → write → verify →
(repair)`. Projects are written to a workspace directory and only a path, a
summary and failures travel back — the project itself never enters the context.

Repair is narrow by construction: it may adjust a *parameter* that an assertion
implicates, and it is kept only if it strictly improves the result and breaks
nothing. Attempts are recorded (`attempt`, `reason`, `fixed`, `broke`) and the
loop stops at `max_repairs` or on a repeated attempt. A plan that is invalid at
`validate` never reaches the filesystem.

## 9. Testing: what is actually verified

`boxz/skills/verify.py` runs each skill's assertions in jsdom against
`window.BOXZ`, with a canvas and computed-style shim.

| tier | meaning | how it is reported |
|---|---|---|
| `headless` | real behaviour in jsdom | pass / fail |
| `browser` | needs layout or paint jsdom lacks | **"needs a real browser"** — never a pass |
| `human` | needs a person (does it feel good) | never automated; stated |

So a report like `31 passed, 0 failed, 1 need a real browser` means exactly what
it says: 31 behavioural checks observed, one cannot be checked here, and human
play-testing is still outstanding. The verifier was proved to catch a real
break — disabling the collision test turns landing assertions red.

## 10. Research

`boxz/plan/research.py`. Provider abstraction with `search`/`fetch`/`available`/
`reachable`; `WikipediaProvider` (public API), `HttpProvider` (any JSON endpoint
via `BOXZ_SEARCH_URL`, key by env var name), `NullProvider`.

Pipeline: queries generated from the *gap* → bounded search → bounded fetch →
readable-text extraction (nav/script/style stripped) → dedupe by fingerprint →
`Specification` with **provenance per claim** (URL, title, retrieval time,
query, excerpt) and an honesty tag: `source` / `interpretation` / `assumption` /
`unknown`. A `Finding` cannot exist without a URL unless it is an assumption.

Research must **change the plan** to have mattered: findings are mapped onto
capabilities by `_apply_findings`, and if nothing is added the trace says so.

In this environment the provider is configured and **unreachable** (egress
closed). The engine reports `available: False, reason: "the search provider is
configured but unreachable from this environment"`. It does not return an empty
result as if the web had nothing to say, and it does not invent a citation.

## 11. Chat integration

`boxz/chat/engine.py` keeps the deterministic router. The skill planner is
consulted only for turns the router admitted it could not answer — planner
exceptions are swallowed into `last_plan`, and a successful run updates
`current_project`. Non-build questions (`"what is CSS flexbox?"`) are handed
back to the model. The router was not removed.

## 11a. Conversation state and memory (phase 1)

`boxz/chat/conversation.py`, `boxz/chat/memory.py`,
`boxz/chat/conversation_engine.py`.

Everything above treats a message as a *request*. A conversation is not a
sequence of requests, and the difference is what this layer adds:

```
"Bro, I want to make a game."            -> intention, no content   -> ask
"An adventure game with quests"          -> specification          -> remember
"Let's make the villain a dragon."       -> decision               -> remember
"Actually, make it a robot instead."     -> revision               -> replace
"build it"                               -> decision to build      -> planner
```

`ConversationState` holds the topic, mode, project, discussion stage, recent
turns, confirmed decisions, preferences, open questions and the next action.
Modes (`casual`, `brainstorm`, `discuss`, `question`, `research`, `plan`,
`build`, `explain`, `debug`) are a *classification of the current turn*, never a
sequence: a user may open with "build me a platformer", drop to "what is a
platformer?", and return. Stages (`opening` -> `exploring` -> `specifying` ->
`decided` -> `building` -> `revising`) describe progress and gate nothing.

`MemoryStore` is the structured half of memory. The transcript is still kept
(and still truncated) by `chat.format.Conversation`; the store adds typed records
-- `decision`, `idea`, `question`, `preference`, `fact`, `topic`, `superseded` --
each carrying the user's own words and the turn it came from. Retrieval scores
records by content overlap, importance and recency, and **returns nothing when
there is no overlap**: an important project fact is not injected into an
unrelated turn.

Two rules do the real work:

* **An idea is not a decision.** A hedged turn ("maybe a dragon?") is recorded
  with `confirmed=False`; only a stated or accepted choice can start a build.
  `MemoryStore.current_value()` reads confirmed records only, so an idea can
  never become a decision by being the most recent thing said.
* **A revision replaces; it does not add.** Decisions occupy a slot
  (`role:villain`), so a second value supersedes the first. The old record is
  kept as `superseded` with a pointer to its replacement: "the villain was a
  dragon, now a robot" stays answerable, and the state never holds two current
  villains.

Integration is by context, not by rewriting anything:

| existing component | how the conversation layer uses it |
|---|---|
| `LanguageUnderstandingEngine` | reads every turn; given `target`/`characters`, its **existing** `resolve_reference` resolves "it" -- no new reference code |
| `intent_floor` policy | a short fragment read at 0.55 confidence is a guess, not a request |
| `PlannerAdapter.handle` | called **only** when the turn is classified `build`; receives `confirmed_requirements` and, when present, the reasoning core's `task_state` |
| `plan.reasoning.ReasonedPlanner` | supplies the `TaskState` attached to a build decision |

Nothing is built while the user is still discussing. The layer contributes one
judgement of its own -- whether this turn is a build decision -- and it consumes
an LUE field for every branch.

### 11a.1 Wiring it into the served chat

The layer was built and tested before anything called it, which is worth
recording because it is the mistake this section exists to prevent: 37 green
tests proved the layer worked and told us nothing about whether **Boxz** worked.
Driving the same conversation through `ChatEngine.reply` -- the path the app
actually serves -- showed the layer was not in it at all, and that the raw
pipeline had four defects the unit tests could not see:

| turn | before wiring | why |
|---|---|---|
| "Brooo yoooooo" | LUE asked *"I do not know what 'Brooo' refers to"* | a greeting is not a request |
| "An adventure game with quests…" | **built a project** | discussion read as a build |
| "The villain should be a dragon." | model emitted binary noise | `should be` read as `chat` |
| "Wait, before building, explain…" | model emitted binary noise | interrupt unreadable |

`ChatEngine(..., use_conversation=True)` now runs the layer first and lets it
own the turn. The flag defaults to **off** in `ChatEngine`, because switching it
on changes what a turn does for every existing caller (a discussion stops
building); the old behaviour stays reachable and `tests/test_chat.py` is
unchanged and still green. The *served* app turns it on explicitly
(`app/server.py`, `app/demo.py`), so the behaviour a user meets is the layer's.
`model_only=True` still bypasses the layer entirely -- it remains the pure
weights path, and a test holds it there.
When the layer classifies a turn as `casual` *and* has a reply, that reply is
used; when it has nothing to say, the turn falls through to the untouched
pipeline -- router, math engine, weights -- exactly as before.

Verified by `tests/test_chat_conversation.py` (13 tests): the eight-turn script
above, run through `ChatEngine`, asserting no early build, the robot replacing
the dragon, "its" resolving to the robot, a single build on the commit, the
interrupt leaving the build stage, and the build being asked for again after it.

### 11a.2 What this does *not* establish

Driving the script through the real `checkpoints/boxz-30m-step400` gives the
eight replies above -- but only because a reply exists for each turn. On the
turns where the layer has no answer, the weights are still asked, and **they do
not produce coherent English**: "The villain should be a dragon." returns
binary noise and "What should its special ability be?" returns fragments of
JavaScript. That is a property of the checkpoint, not of the layer, and it is
the reason phase 2 exists. The honest summary: Boxz can now *follow* this
conversation; it cannot yet *say* anything the layer did not template.

### 11a.3 One turn decision, and a trace that states it

`boxz/chat/tracing.py`, plus `ChatEngine._resolve_turn` and `StreamedReply`.

Two entry points produce replies -- `/api/chat` through `ChatEngine.reply` and
`/api/stream` through `ChatEngine.reply_stream` -- and they were *not* the same
pipeline. Streaming consulted the router and the coding templates and then went
straight to the weights. It never asked the conversation layer. The measured
consequence, with the layer switched on:

| message | `reply()` | `reply_stream()` |
|---|---|---|
| `Brooo yoooooo` | `Hey! What are you in the mood to make?` | `\ufffdI& \ufffd\ufffd\ufffd\ufffd` |
| `Cool, let's build it.` (after a design conversation) | a verified 11-skill build | `\ufffdiB` |

Both defects are the same defect. `_resolve_turn` is now the *only* thing that
decides a turn: it asks the conversation layer, then the language gate, then the
router, then the templates, then the planner, and returns `None` only when the
weights must speak. `reply` and `reply_stream` both call it. A turn it answers
generates zero tokens; a turn it declines streams from the model exactly as
before, one growing chunk per visible token.

Because streaming now shares that decision, a routed turn is emitted as
**one chunk** -- there is nothing to stream -- and the weights are not invoked
at all.

**The trace.** The UI used to infer the route from the step that went wrong:
`if (!tools.used_math) show("model")`. The conversation layer sends
`tools.conversation` and no `used_math` key, so *every* layer turn rendered as
"model", and so did every planner turn. That is a guess, and it was wrong in
both directions.

`ChatReply.trace` now *states* what happened, derived from `finish_reason` --
the engine's own contract -- so there is no second source of truth:

| `finish_reason` | source | `model_invoked` | `tokens_generated` |
|---|---|---|---|
| `conversation_*` | `conversation` | false | `None` |
| `plan_*`, `coding_*`, `clarification`, `math_engine` | `tool` | false | `None` |
| `stop`, `length`, `context` | `model` | true | the real count |

`None` is deliberate. A routed turn generating 0 tokens is not a measurement,
and rendering "0 tokens" invites the reader to think it was. A build handoff is
reported as both halves -- `conversation layer · build → planner verified` --
because it genuinely is both: the layer decided, and a tool composed.

The SSE stream carries the same contract on a final frame, so the two endpoints
describe themselves identically; that frame repeats `text` so a client written
against the old "every frame has text" shape keeps working unchanged.

Verified by `tests/test_stream_trace.py` (26 tests), including seven
parametrised checks that the two endpoints produce the same text, the same
`finish_reason` and the same source for the same turn.

Two bugs this patch found while making the paths equivalent:

* `_resolve_turn` recorded the user message before returning `None`, and the
  model path recorded it again -- two user turns in the transcript for one
  message. Side effects now commit only on the branch that answers.
* `reply_stream` never recorded the user message for a model turn at all, so
  the next prompt was missing what the user had just said. Both paths now leave
  the same transcript, which is asserted.

## 12. Invariants
remembering a game concept, updating a decision, changing one's mind twice,
topic changes, casual turns never invoking the planner, open questions,
relevant vs irrelevant retrieval, serialisation/restoration, and planner
compatibility. What those tests establish is bounded: multi-turn behaviour on
the cases listed. They do not establish that Boxz holds conversations reliably
in general.

## 12. Invariants

1. One integrator per frame (`simple_movement` / `wrap_around`); everything else
   sets velocity. Two integrators double the speed.
2. Physics sets `vy`; motion integrates; rules resolve collisions; ui runs last.
3. `always=true` systems survive game over.
4. Slots are the only channel between skills; exclusive slots have one owner.
5. A plan is not a project until it is written and tested.
6. Nothing is called working without a passing acceptance test behind it, and
   the limits of the test harness are stated with the result.
7. The model may propose; it may not declare.

## 12a. Confirmed requirements, and how they reach the build

`boxz/plan/requirements.py`, plus `decision.py` and `understanding.py`.

The conversation layer produced a list of confirmed decisions and passed it in
the planning context. **The planner then ignored it.** The list was appended to
the request sentence and re-read as English, and "villain is robot" reads as
chat to anything looking for a build request -- so a user who spent four turns
designing a robot villain got a generic platformer with the word "robot" in a
trace line. That is the defect this section documents, because the gap was not
in the conversation layer and no test of that layer could see it.

`parse_requirements` turns the phrases into facts:

| confirmed phrase | becomes | effect on the plan |
|---|---|---|
| `an adventure game` | genre `adventure` | supplies the concepts adventure implies: quests, enemies, a goal |
| `villain is robot` | role `villain` = `robot` | the `villain` skill, with `kind`/`label`/`color`/size as parameters |
| `ability should be laser` | ability `laser` | the villain's `ability` parameter |
| `the game should be 3d` | capability `3d` | **refusal** -- the build does not happen |
| `the platformer has jumping` | feature `jumping` | the `jump` concept, so the platformer is not a genre-shaped shell |

Three rules, and they mirror the conversation layer's own:

* **A requirement is carried because it was confirmed.** An idea never becomes
  one; a superseded decision never does.
* **It belongs to a project.** Each record is stamped with the project in force
  when it was decided, so changing the subject from an adventure to a platformer
  drops the adventure's villain from the requirement list. It is still
  remembered -- "you were talking about a robot villain" stays answerable -- it
  is simply not a requirement of the next build.
* **Unrealisable is reported, never dropped.** A confirmed capability Boxz does
  not have refuses the build with the reason. A requirement that reaches the
  plan but cannot be honoured becomes a caveat in the reply.

Two skills were added because the vocabulary had nowhere to land. This is the
honest part of the patch: `enemy_patrol` is N anonymous objects that exist to be
avoided, and it was standing in for "the character the user described". A named
antagonist with health and an ability is a different capability:

| skill | what it adds | why the existing one could not |
|---|---|---|
| `villain` | one named object, health, a kind that draws differently, an ability on a cooldown, projectiles that damage | a patrol has no identity, no health and no ability |
| `quest` | ordered objectives, only the current one reachable, all of them win | `win_condition` has one goal and no order |

An undecided ability is an **assumption the plan states** ("the robot got laser
because you never said"), not a silent default.

Verified by `tests/test_requirement_handoff.py` (13 tests), which inspects the
blueprint, the skill parameters and the generated `game.js`, and runs the
artifact in the headless harness for the behavioural claims.

## 12b. Identity, and why a role is not a character

`boxz/chat/identity.py`, plus `conversation.py`, `requirements.py` and
`decision.py`.

§12a gave a confirmed requirement a *slot*, and the slot was keyed by role:
`role:villain`. That is the right key for one antagonist and the wrong key for
two, because a decision replaces whatever was in its slot and "the villain" is
not one character once there are two of them. The measured failure was exact:

```
"Add a robot villain."   -> role:villain = robot
"Add a dragon villain."  -> role:villain = dragon   (robot marked superseded)
```

Two characters were designed and one was built. The same collision ran the
other way too: a second person in the conversation ("add a dragon") could not
be distinguished from a revision of the first.

The fix is one sentence: **identity is separate from kind.** A villain has a
stable `identity` (`villain_robot`) and a mutable `kind` (`robot`, later
`ghost`). The slot is keyed by identity, so:

| slot | means |
|---|---|
| `role:villain` | the one antagonist, unnamed (every Patch 1 conversation) |
| `role:villain:robot` | the antagonist whose identity is `villain_robot` |
| `role:villain:robot.ability` | one property of that one antagonist |

All three forms round-trip losslessly through `parse_slot`/`make_slot`, and the
unnamed form keeps its Patch 1 meaning exactly, which is why a conversation
that never names an identity needs no change. Identity is allocated
deterministically (`villain_robot`, then `villain_robot_2`) and **changing the
kind does not change it** -- `"make the dragon a ghost"` yields
`kind: ghost` under `identity: villain_dragon`. That is the property that stops
a look-change from becoming an identity change, and it is asserted directly.

The consequences worth naming:

* **A reference must be resolvable, or Boxz asks.** With two villains, "make it
  stronger" has no answer, so the turn asks which villain and changes nothing.
  It does not pick one. Naming a villain in an earlier turn establishes focus,
  and *only* a property or kind turn does -- "add a robot, add a dragon, make it
  stronger" would otherwise strengthen whichever was added last, arbitrarily.
* **The cast travels as structure, not as prose.** `RequirementSet.villains` is
  a list of `VillainSpec`; `cast_from_context()` fills it from the chat context
  and the planner reads it directly. It is the same requirement set as §12a, not
  a second system.
* **One skill, N instances.** `Composer.compose()` refuses a skill selected
  twice and rule 5 namespaces would collide, so a cast is one `villain` skill
  with one `json`-typed `villains` parameter. `schema.py` gained the `json`
  param type and the composer emits list/dict values structurally rather than
  as a quoted string.
* **A question is not a decision.** "What about a robot boss instead?" is
  recorded as an idea and adds nothing.

Verified by `tests/test_multi_villain.py` (18 tests) and by the 13 Patch 1
tests, which still assert the same intent. Where those tests read a generated
scalar literal (`var KIND = "robot"`) they now read the runtime cast instead --
the skill emits a `CAST` array in both the one-villain and many-villain case,
so the observation point moved and the assertions did not weaken.

## 13. Deliberate limits

- No 3D, no multiplayer, no audio, no persistence of game state — these are
  refused by name, with the alternatives listed.
- `browser`-tier assertions and "does it feel good" are **not** verified here.
- Research cannot reach the network in this sandbox; the provider the user
  configures is untested against a live endpoint.
- The deterministic planner's vocabulary is finite. It covers the genre table
  in `understanding.py`; anything else depends on research or the model.
- jsdom is not a browser: layout-dependent visual claims are unverifiable, and
  this is reported rather than papered over.
- The reasoning layer (§3a) decomposes and validates; it does not plan. Its
  `UNMODELLED` table is a finite list of capabilities Boxz lacks, so a request
  naming something outside it and outside the registry is reported as an
  unknown *word*, not as a missing *capability*. Closing that gap needs the
  registry to be able to declare absence, which it cannot.
- The conversation layer only reaches the chat path when a caller opts in
  (`use_conversation=True`). The default is unchanged, so the served app does
  not get the layer's behaviour until the entry point is switched -- the
  honest state is "available and tested", not "on in production".
- The neural model is used for *nothing* the layer can answer. Replies are
  templated from state; the weights only speak when the layer has no reply, and
  on the current checkpoint that speech is not coherent English. That gap is
  phase 2, and it is why conversational quality here is not yet a model
  property.
- Conversation memory is turn-based and in-process. There is no long-term
  store, no cross-session recall, and no summarisation of an arbitrarily long
  conversation -- the record set grows with the discussion and is never
  compacted. Retrieval is lexical overlap, so a paraphrase with no shared word
  will not retrieve its record.
- Requirements are realised only where a skill exists. The `villain` skill
  draws a *kind* (robot, dragon, ghost, ...) from a table of ~18 and animates an
  ability from a table of 5. A kind outside the table is still built and still
  named, but it is drawn as a generic shape -- the conversation is honoured, the
  art is not.
- A requirement about a *part* of the design maps to a skill through a fixed
  concept table. "The villain has three phases" is recorded and honoured as far
  as `health: 3`; it is not a state machine.
- The project-attribution rule is per-project *and* per-identity (§12b). Two
  villains in one project no longer share a slot, but the identity is allocated
  from what the user said ("a robot") or the kind in force ("a dragon"), so two
  villains of the same kind are told apart only by a numeric suffix
  (`villain_dragon`, `villain_dragon_2`). The user cannot rename an identity,
  and there is no way to refer to "the second dragon" unambiguously except by
  its kind when the kinds differ.
- Villain identity is resolved by regex over the message, not by the model. The
  LUE was measured on nine phrasings and supplies no identity at all, so
  "change its ability" works only because a *previous* turn established focus.
  A reference whose antecedent is three turns back and unnamed will not resolve.
- The `villains` parameter is a list, and a skill's parameters are validated
  once at compose time. A cast is therefore fixed at build time: nothing in the
  generated game can gain or lose a villain at runtime. Adding a villain
  rebuilds.
- Decision extraction is pattern-driven (copula and "make X a Y" forms) and
  slot-keyed from a small alias table. A decision phrased outside those forms is
  remembered as a turn, not as a decision.
- Decomposition is concept-granular, not a task space: it says "this capability
  is needed and must follow that one", never "do these three actions". Action
  sequencing, testing plans and diagnosis are later phases and are not
  implemented.
