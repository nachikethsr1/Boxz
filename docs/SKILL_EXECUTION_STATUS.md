# Skill execution: current status and safety boundaries

This is an incremental implementation, not the full autonomous architecture.
Boxz has two distinct skill systems:

* `data/skills` contains manifests used by the existing deterministic decision
  engine, composer, orchestrator, jsdom verifier and bounded parameter repair.
* The three original `skills_*.txt` libraries plus 18 2D mastery libraries
  contain 530 text skills. `boxz.skills.text_registry` inventories them without
  executing or registering them as executable manifest skills. A separate
  fixed-plan city prototype uses a hash-pinned reviewed subset, as described
  below. Dependency names and examples are **not** proof of compatibility,
  behaviour, security, or real-browser results.

Inspect these drafts with:

```sh
python -m boxz.skills.text_registry inventory
python -m boxz.skills.text_registry search 'pathfinding grid'
python -m boxz.skills.text_registry show implement_pathfinding
python -m boxz.skills.text_registry resolve implement_pathfinding
```

A search is a keyword candidate list, not an intelligent task router. Resolving
checks declared missing IDs, cycles, declared conflicts and a limited
Python/JavaScript incompatibility. It does not infer interface contracts,
implicit globals, HTML/JS insertion semantics, versions, environments, or
missing integration logic. Any parse issue on a selected skill blocks a clean
resolution. Only the explicit, pinned fixed-plan adapters (city, platformer,
and grid games) use text-skill code; arbitrary text skills are never routed
into the manifest builder. `python -m boxz.skills.coverage` reports current
connected and unconnected uploaded skills, and fails closed for changed plans.

## Reviewed GTA-style city prototype

The planner recognizes GTA or a city-plus-car request and assembles a fixed,
small top-down city prototype using a reviewed, hash-pinned set of unchanged
text snippets and separately authored adapter code. It resolves declared
cross-library dependencies and refuses changed/missing code. The prototype
has walking, one enterable/drivable car, a checkpoint and conservative
bounding-box building collision. Reviewed new text skills provide keyboard
action mapping, vector normalization and rectangle-overlap checks; adapter
code connects them to the earlier city skills. Car collision uses a conservative
square, not a precise rotated vehicle shape. It is not GTA: no police, shooting, traffic, multiplayer,
mobile controls or free-form feature composition. Explicit requests for those
unsupported features are refused rather than silently replaced. Each build
checks JavaScript syntax but is not automatically behaviour-verified or tested
in a real browser. The repository includes separate Node DOM/canvas-stub
integration tests; these do not establish visual/browser correctness.

Only these pinned snippets are enabled in this prototype. The other GTA and 2D
mastery snippets still need review, compatible integration, and tests. The
raycast and AABB translation fixes and the touch-button cleanup are tested as
individual snippets, but are not automatically used by the city builder. The existing jsdom verifier is
not a security sandbox and is not used to execute arbitrary text skill code.

## Chat format choice and project downloads

The chat app asks for single HTML or split files before recognized coding
requests and explicit build commands. Recognition is heuristic and does not
cover every possible request. The choice is remembered while the project is
being discussed and is cleared after a build or reset. The single-file option
inlines the existing planner's generated CSS and JavaScript into its HTML; it
refuses unknown layouts and unsafe closing tags. It does not make arbitrary
model output or every coding template support either format. The underlying
verification runs on the generated project and does not prove real-browser
behaviour or complete requirements. The chat uses one shared conversation;
format choices are shared too and are invalidated by reset or a new request.

When the existing conversation planner reports a successful run and its known
three project files are present under `projects/`, chat returns an in-memory
ZIP snapshot with a verification report. The UI displays the snapshot files as
inert selectable text with copy buttons, plus a ZIP link and a new-tab fallback.
The file previews are the same bytes as the archive when UTF-8; binary files
are reported as unavailable for text preview. The
ZIP is an attachment, not an HTML preview served from the chat origin. Links
expire on server restart, conversation reset, or after 20 newer snapshots. The
server is unauthenticated and has shared conversation state; tokens are not a
substitute for authentication. Do not use the public preview for private data.
Generated code is untrusted; review before running it.

The existing verifier runs JavaScript via jsdom in a subprocess. **Neither
jsdom nor a subprocess is a security sandbox.** Only use trusted reviewed
manifest skills in it; never route the draft text skills into this execution
path. Its behaviour checks simulate a DOM; they are not real-browser, canvas,
visual, security, or complete requirements tests. In particular, the current
builder can omit requested features or file-format requirements even when its
selected skill checks pass. The ZIP report records checks, not proof of complete
fulfilment.

## Still needed before the requested end-to-end architecture is complete

* A reviewed, versioned schema and conversion path for each draft snippet,
  including reliable inputs/outputs, environment, conflicts and provenance.
* Requirement-level routing with explicit missing capabilities, evaluated on
  held-out requests; project-aware interface composition and integration plans.
* An actual isolation boundary for code execution, with filesystem, network,
  resource and command restrictions. The current planner/verifier is not it.
* Requirement coverage and regression testing, real-browser verification,
  safe bounded repair, task history/resume, and independent end-to-end metrics.
* Authentication and per-user isolation before any shared deployment.
* Training pipeline/data format inspection and held-out neural evaluation;
  none of this change trains the model.

### Platformer skills added from the 2D libraries

The existing simple platformer adapter also uses pinned versions of
`create_coyote_timer`, `create_jump_buffer`, and `create_checkpoint_system`.
They provide a short grace period after leaving a ledge, buffered jump presses,
and reset-to-start respectively. The current level has no additional checkpoint
pickup. Its original fixed-frame movement remains in use: the seconds-based
horizontal-acceleration snippet is not mixed into that loop. The adapter resolves
and checks the exact hashes before including these skills. Tests use a Node DOM
stub; this is not evidence of a real-browser test or broad composition support.


### Reviewed grid-game plans

Simple requests for 2048, Sokoban, or match-3 have fixed, hash-pinned plans in
`boxz.plan.grid_games`. These use nine additional 2D text skills for merging,
matrix rotation, random ranges, undo/redo, Sokoban pushes and goals, and match-3
swaps, matching and gravity. The adapter supplies board rendering, input and
game-specific integration. The prototypes are intentionally small (Sokoban has
one level); rich requests are not silently claimed as implemented. Match-3
cascades are bounded and fall back to a stable board if necessary. The chat
format choice supports both single-file and split downloads for these plans.
Node DOM-stub regressions exercise the game logic; they are not real-browser or
visual verification, and a fresh build only receives a syntax check.
