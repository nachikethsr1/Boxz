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
resolution. Only explicit, pinned fixed-plan adapters (city, platformer, grid games,
tower defense, arena shooter, racing, dungeon, RPG, falling blocks, and brick breaker) use
text-skill code; arbitrary text skills are never routed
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
`create_coyote_timer`, `create_jump_buffer`, `create_checkpoint_system`,
`apply_variable_jump_cut`, `update_horizontal_accel`, `create_dash_ability`,
`resolve_one_way_platform`, `update_moving_platform`, `update_ladder_climb`,
and `update_wall_slide_jump`.
They provide grace-period and buffered jumps, reset-to-start, short jumps,
fixed-step acceleration, an X-key dash, a moving one-way platform, ladder
climbing and wall sliding/jumping. The current level has no additional
checkpoint pickup. Velocity still uses the legacy pixels-per-frame convention;
the acceleration and dash parameters are explicitly adapted to that convention.
The adapter resolves and checks the exact hashes before including these skills. Tests use a Node DOM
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


### Additional reviewed fixed-plan prototypes

The planner has small, explicit plans for **tower defense**, **arena shooter**,
**turn-based RPG**, **top-down racing**, **procedural dungeon**, and **falling
blocks**. Each plan pins every executable snippet to an exact hash and checks
its declared dependency order. Richer requests for those named prototypes are
refused rather than silently claiming unsupported features. The prototypes use
separate authored glue; they are not a general-purpose skill composer.

The dungeon generates two connected seeded floors and has a browser-local
floor-start checkpoint. Storage can be unavailable or cleared and is not a
privacy/security boundary. The arena shooter has opt-in sound and touch buttons;
gamepad input depends on browser/device support. The racing game is a small
one-rival prototype with simplified car physics. The RPG and falling-blocks
plans are small single-player prototypes, not full games in their genres.

The added regression checks exercise generated JavaScript using Node DOM/canvas
stubs, including deterministic paths and selected input edge cases; they are
not real-browser, real-device, visual, security, or comprehensive gameplay
tests. Each new build performs syntax checking, not automatic behaviour testing.
Run `python -m boxz.skills.coverage` for current counts and per-skill routes.
A connected route does not establish comprehensive correctness or general composition.

### Brick breaker

A fixed, hash-pinned brick-breaker plan provides paddle controls, ball spin,
brick collisions, scoring, lives, restart and win/loss. It uses reviewed
physics and sports snippets with authored adapter code. The platformer and
brick-breaker additions have Node DOM/canvas-stub tests; a separate
headless-Chromium smoke test now covers selected brick-breaker behavior, but
not full visual verification. Coverage currently reports 219 of 219 older uploaded skills
connected; none remain unconnected. This is not general skill composition.

The dungeon also uses pinned floating combat text and a directional damage
indicator. These provide feedback during combat, not a full effects system.

Dungeon guards use weighted grid pathfinding to prefer darker floor tiles when
searching for a remembered player position. The pathfinder accepts rectangular,
non-negative cost grids with Infinity for impassable tiles.

Racing keeps a bounded trail in a ring buffer and smooths its speed display.
The shooter uses squared distances to select a target and pools its active
player projectile records. The spawn helper still creates intermediate objects;
no allocation or performance improvement has been benchmarked.

The arena shooter also uses a radial glow for its spread-fire power-up, a
vignette, and an entity counter shown in its HUD. These visual effects have
been exercised in Node stubs and a Chromium gameplay smoke test, but not
visually verified.

### Ten-file mobile edition

The ten newer libraries are inventoried separately because 17 IDs overlap
older libraries and may have incompatible implementations. All 100 of their 100
entries are currently connected through fixed plans, with
source-specific hash and dependency checks: `create_pause_toggle` controls
pause/resume; `create_particle_burst` and `create_hit_flash` provide effects;
`create_score_state`, `create_storage_slot`, and `create_action_registry`
manage score/lives, browser-local best scores, and control dispatch. Their
Node DOM/canvas-stub tests cover pause, restart and the effect trigger; a
separate Chromium smoke test covers selected gameplay, not physical devices.
`python -m boxz.skills.coverage` reports this edition separately from the
earlier 219 entries.

Shooter enemies also apply local separation to reduce crowd stacking; the
the shooter additionally resolves overlapping circles, including coincident
centers, in one bounded pass; dense groups may still overlap. Vector operations drive player displacement and targeting.

The four grid-game plans also use a source-pinned swipe detector. Its handler
tracks one pointer, handles cancellation and removes its listeners on cleanup.
The board alone disables native touch gestures; real devices have not been tested.

The Sokoban level is authored as an ASCII map: the adapter parses walls and
extracts player, crate and goal markers, validating their counts at startup.

The Minesweeper plan offers an 8-by-8 board, ten mines, a safe first reveal,
flags, undo/redo and keyboard, button and swipe navigation. Its mine counter
and win/loss checks use pinned snippets; Node tests and Chromium smoke tests
cover selected gameplay and emulated touch, not visual or physical-device QA.

Racing projects velocity onto the rotated sideways axis and uses attached
wheel positions to leave a bounded trail of skid marks during lateral slip.
The effect is logic-tested in Node and smoke-tested in Chromium, but not
visually verified.

The shooter schedules staggered enemies within each wave. Pending spawns are
counted when advancing waves and checking victory, so a cleared on-screen wave
cannot end before its remaining enemies spawn.

Brick-breaker buttons use source-pinned press-feedback CSS with a reduced-motion
transition override. Visual appearance still needs real-browser checking.

Dungeon guards now patrol walkable neighbors while idle and detect the player
only within six grid tiles and line of sight. Node-stub tests cover these rules.

Dungeon floors have biome-colored tiles and up to five deterministically
scattered optional gems, filtered to reachable floor cells. The gem counter
lasts until restart; loading a saved floor starts that counter over.

Second dungeon floors also use cellular automata to add cave-shaped pockets
adjacent to existing walkable space. Guard spawns are checked for reachability.

### Optional real-Chromium smoke tests

`tests/test_real_browser_games.py` builds the four grid games, brick breaker,
racing, dungeon, shooter, runner, falling blocks, and tower defense, then
exercises split and bundled projects in headless Chromium over a local HTTP server. It covers keyboard controls, a mouse swipe, pause, scoring
and storage, dungeon saves, racing and shooter movement, plus touchscreen
swipes and joystick input using Chromium emulation. It does not verify visual
quality, physical hardware, accessibility, all browsers, security, or complete
gameplay. The test skips unless `BOXZ_CHROMIUM` points to a Chromium executable
and `BOXZ_PLAYWRIGHT_CORE` points to Playwright Core's `index.js`; their shared
library dependencies must also be available. It is a separate test, not a
behavior check automatically run for every generated project.

The shooter offers its existing direction buttons and, where touch is detected,
a virtual joystick with a dead zone and proportional movement. Focus loss,
pointer cancellation and lost pointer capture release the joystick. Touch
inputs have been smoke-tested in emulation, not on physical devices.

Shooter wave scheduling chooses grunt, swift or armored enemies by validated
weights, while preserving the guaranteed boss in wave three.

Shooter projectile and enemy arrays compact dead entries in place; pooled
player projectiles are returned before removal. No speedup has been benchmarked.

The racing track is rendered once into a static cache; an estimated render
frame rate is updated twice per second using a validated interval task. The
estimate is not a performance guarantee or a benchmark.

Brick-breaker impacts add a short simulation hitstop and a spring-based paddle
squash, in addition to its existing particles and scoring feedback. Hitstop
and squash are disabled when reduced motion is preferred at game load.

### Endless runner

A fixed endless-runner plan supports jumping over procedurally timed obstacles,
collectible coins, keyboard and button input, restart, and a browser-local high score. It uses a
bounded fixed timestep, collision and landing, input buffering, a coyote timer,
object pooling and layered scrolling backgrounds from source-pinned skills.
Squash animation is disabled when reduced motion is preferred at game load.
The plan supports the basic game only; it is not a general runner generator.
Its generated game has also received a headless Chromium smoke test. This is not
physical-device, comprehensive gameplay, accessibility or visual verification.

Dungeon guards show a narrow beam toward a currently visible player; this is
a sight-line cue, not a depiction of the entire detection area. The runner
also animates its legs with a pinned frame animator, unless reduced motion is
preferred.

The runner has a text score badge alongside its canvas display. Its game-over
status animation is disabled when reduced motion is preferred at load.

Shooter swift enemies chase directly; armored enemies retreat at close range.
Player projectiles use bounded substeps and circle collision checks to reduce
tunneling at the game’s current projectile speed and frame clamp. The helper
caps substeps and does not guarantee collision detection at arbitrary speeds.

The runner briefly highlights Jump while ready and signals collisions with a
short canvas shake. Both visual cues honor reduced-motion preference.

Brick breaker draws an internally generated animated ball sprite; the animation
is static when reduced motion is preferred. No external assets are required.

Racing displays a smoothed heading in degrees, interpolated across the
angle wrap boundary without making a full rotation.

Racing applies a bounded friction helper when the throttle is released,
so low-speed coasting reaches zero without reversing direction.

Dungeon gem placement checks reachability with a validated source-specific BFS.
The shooter HUD warns when a hostile projectile is within range.

Runner obstacles have unique IDs used to award each passed-obstacle bonus
only once; tracking is cleared when obstacles leave the screen or on restart.

Grid and falling-block controls preserve normal Enter and Space activation on
focused buttons; keyboard board shortcuts still work away from buttons.

The dungeon checks generated rooms for overlap before carving and rejects
invalid layouts rather than continuing with inconsistent geometry.

The arena shooter can pause with P or its Pause button. A scene stack freezes
gameplay while drawing a pause overlay; restart also clears pause.

Shooter contact also separates the player and enemy after damage, including
coincident centers, while preserving the existing invulnerability timer.

Shooter lives are also exposed as an accessible progress bar. Its smooth
transition is disabled when reduced motion is preferred.

The dungeon includes an explored-only minimap with its own bounded camera.
Clicking an explored floor tile marks a path over already discovered tiles;
it does not move the player automatically or reveal unexplored tiles.

Runner coins are managed as transient entities and gently attract toward the
player when nearby; collection still requires a collision.

Shooter waves can include scouts that patrol and roamers that wander when far
from the player; both pursue nearby players and stay within the arena.

The shooter renders a static, batched starfield from an offscreen cache. No
rendering-speed improvement has been benchmarked.

Shooter players can optionally display an estimated frame rate and frame time.
These are runtime estimates, not benchmark results.

Brick-breaker paddle dragging tracks pointer identity, handles cancellation,
lost capture and window blur, and blocks the context menu only on its canvas.

Tower defense uses the separately pinned newer wave spawner; the older wave
implementation remains in use by the arena shooter.

Tower-defense keyboard input preserves native activation of focused buttons.
Selected placement, upgrade, restart and wave behavior are smoke-tested in
headless Chromium, not on physical devices.

The optional Chromium smoke suite also opens single-file bundles for all eleven
listed projects, in addition to their split-file projects.

Dungeon gem collection removes collected items in place using a reviewed
array-filter helper.

Shooter projectiles query a spatial hash whose objects occupy all cells their
bounds touch; this includes large enemies and deduplicates query results. It
remains a broad phase, followed by exact circle checks; no speedup is claimed.

Some shooter enemies use bounded flock steering while pursuing the player.

Shooter arenas contain solid barriers. Actors are pushed out of their bounds,
projectiles stop on contact, and enemies steer around nearby barriers.

The runner has opt-in synthesized jump and coin sounds (off by default) and a
brief coin spawn animation, which is disabled for reduced-motion preference.

The runner offers optional fullscreen where supported. Its safe-area HUD and
scroll containment apply only within the fullscreen game; the normal page keeps
its usual scrolling, selection and touch behavior outside the canvas.

Runner vibration is off by default and can be enabled where supported.
It sends only short taps on jump input; physical-device behavior varies.

Dungeon touchscreen movement uses an accessible D-pad with buffered short
taps and pointer cancellation, lost-capture, and blur handling.

The runner Jump control uses a pointer-aware action button with capture,
cancellation, blur cleanup, and native keyboard or assistive activation.

Runner difficulty presets take effect on restart. Coin rewards have a subtle
view shake unless reduced motion is preferred; text HUD remains stationary.

Falling-block line-clear particles are capped to bound their array size.

The racing HUD reports slip angle when drifting, including correct handling of reverse travel.

Falling-block line-clear effects are processed through a bounded per-frame queue; score updates remain immediate.

Falling blocks offers user-selectable slower gameplay without slowing browser UI or input.

Falling-block game-over uses a native dialog with a focused Restart button.

Racing uses a capped high-DPI canvas backing store while retaining logical world coordinates and responsive CSS sizing.

Racing loads a self-contained checkpoint flag image asynchronously and retains its vector marker if loading fails; no network asset is required.

Sokoban uses a bounded 50-move undo and redo history, clearing redo after a new move.

Falling blocks displays a short line-clear notice whose timer pauses with gameplay.

Falling blocks caches its static grid overlay, falling back to direct drawing if caching is unavailable.

The racing checkpoint flag is drawn facing the approaching car.

Dungeon waypoints can be selected on the main view as well as the minimap, subject to explored-floor checks.

Falling blocks uses a capped fixed-step runner that drops excess catch-up backlog after long stalls.

Runner obstacle patterns include a rarer wide, low obstacle alongside the standard shape.

Shooter impact effects use a bounded cosmetic queue; damage and scoring remain immediate.

Dungeon switches floor-specific weather through a scene manager when loading or changing floors.

Shooter has an optional target lock that holds aim on one enemy until it is defeated, then reacquires.

A falling-block loop error stops further frames and presents a reload recovery message instead of failing silently.

Runner displays a proximity warning as obstacles approach; reduced-motion mode shows it without fading.

Dungeon prefilters tile-sized actors to nearby chunks before exact viewport culling; no speedup has been benchmarked.

Shooter health kits use a small component registry with bounded count and expiration; every fourth defeat may drop one when injured.

Shooter offers opt-in survival encounters on restart, with bounded encounter budgets and concurrent enemies; classic three-wave mode remains the default.

Shooter also offers a canvas Pause/Resume control, with the native accessible Pause button and P shortcut retained.

Shooter health-kit art is embedded locally, with vector fallback if image loading fails.

Shooter includes an optional, explicitly limited quick-check button; it does not replace gameplay or device testing.

Falling-block line clears include an eased visual cue, shown without motion under reduced-motion settings.
