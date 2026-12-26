# Baseline: conversational game idea and falling-block shooter

This is an observed baseline, not a claim that the requested game has been built.
The tests below used the locally available `checkpoints/restored-live-sft5m`
checkpoint and the normal `BoxzApp` conversation path, unless stated otherwise.
The goal was to examine one example, not measure performance on a general test set.

## Conversation test

In one app session, the following turns were sent in order, with the app's
single-file choice selected when requested:

| User turn | Actual response or result |
| --- | --- |
| “Bro, hi, how are you?” | “Hey! What are you in the mood to make?” |
| “Bro, let's make a game.” | A file-format choice appeared, then Boxz asked for the kind of game and main character. |
| “Bro, can we use CSS and JS and HTML for making a game?” | “Got it.” It did not answer the question. |
| A description of a person at the bottom shooting numbered blocks falling from the sky, with one damage per bullet | “Got it.” |
| “We can upgrade bullet damage, bullet speed, and reload speed.” | “Got it.” |
| “What happens to the blocks when a bullet hits them?” | Boxz asked whether the blocks attack the bullet, the bullet attacks the blocks, or both attack. |
| “Let's build it.” | A six-skill project was returned with a caveat that requested features might be missing. |

The conversation traces show that these replies came from the deterministic
conversation/planner layer, not from neural generation. The resulting project
listed player creation, movement, UI, sprite rendering, styling and a score HUD;
it did not include shooting, falling numbered blocks, damage to blocks or the
requested upgrades. In an additional **real headless Chromium** check of that
generated project, the page loaded without a page error and displayed a canvas,
score, lives and movement/jump instructions. This was a short smoke check, not
a full gameplay or visual quality review. The output was **not the requested
game**, regardless of its generic skill-verification result.

In a fresh app session, the complete design was also submitted as one explicit
“Make a game…” request. After selecting split files, the app answered “Got it”
and returned no artifact. Thus neither route demonstrated successful creation
of the requested game. The early format choice on “let's make a game” also
preceded a settled design in the first conversation.

## Interpretation and planning

The definition reader returned lexical candidates including `bullet`, `speed`,
`reloading`, and alternatives for falling, blocks and damage. This is not a
relationship-level interpretation: it did not establish the crucial rule that
a bullet reduces a falling block's number by one, or that those three player
upgrades change the weapon. Some broad candidate rankings included unrelated
vehicle and armor damage. The existing planner reading classified the full
request as a shooter but proposed generic player, movement, enemy, health,
platform and related skills; it did not identify the core block-damage rule or
upgrades as requirements or capability gaps. This was an inspection of the
planner reading, not proof that all resulting skills work together.

## Existing pieces and gaps

There are potentially useful building blocks, but their existence is not proof
that Boxz can compose this game automatically:

- The manifest-based `create_player` and `simple_movement` were used in the
  generic output.
- The text library has `create_weapon_fire_control` for fire cooldown,
  magazine ammunition and reload timing; the fixed arcade-shooter builder
  already uses the reviewed skill. Its current parameters are not automatically
  an upgrade system for this new game.
- `circle_vs_rect` can test a circular projectile against a rectangular block;
  `draw_text_outlined` can draw a number. Both are used by existing reviewed
  plans, but have not been assembled or tested as this game.
- `create_upgrade_tree` describes unlocking upgrade nodes. Its existence does
  not mean it implements repeatable increases to bullet damage, projectile
  speed or reload speed for the requested weapon.

The missing *connected plan* includes, at minimum, falling block spawning and
movement, block-specific numeric health, collision-to-damage and destruction,
player-controlled shooting, and an upgrade economy and UI with values actually
applied to the weapon. The exact game rules, such as what happens when a block
reaches the bottom and how upgrades are earned, need user input or clearly
stated defaults. This inspection does not assert that no reusable source snippet
exists for each individual subtask.

## Neural model and CPU

- The locally present restored checkpoint is an 8,115,200-parameter model with
  192-token context and training state marked SFT step 150. The seven restored
  files' SHA-256 digests matched the `backups/live-sft5m/manifest.json` entries.
  The registry describes a default path that is not currently present and
  records a different step number; the tested checkpoint's own state is the
  source for the step stated here.
- The checkpoint loaded in the **NumPy** inference engine. This test did not
  convert a PyTorch checkpoint or prove parity of a new conversion; PyTorch was
  not installed in this environment.
- The process was allowed CPUs 0 and 1, and OpenBLAS/OMP/MKL thread environment
  variables were set to 2. Three short, separate neural-only prompts generated
  approximately 147, 181 and 171 tokens/second, respectively, on this sandbox.
  These are single-run, warm-model observations, not a GitHub Actions speed or
  hardware guarantee; tokenization, prompt size and other workloads affect speed.
- Neural-only output for the greeting was a repetitive description of being a
  small language model. The HTML/CSS/JS question returned the start of a button
  HTML snippet rather than answering the question. The falling-block-game
  description request returned the start of HTML rather than describing the
  game; both latter outputs reached the 64-token limit. These three examples
  show the sampled checkpoint is not yet a reliable conversational game
  designer; they are not a comprehensive benchmark.

## Automated regression checks

`OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 python3 -m pytest -q tests/test_definition_understanding.py tests/test_chat_conversation.py tests/test_tower_defense.py tests/test_arcade_shooter.py` passed (52 tests). These are regression checks for existing code, not tests proving this new game works.

## Recommended next work

1. Preserve the user's game design across turns and answer direct questions
   about it, with regression cases for the exact conversation above.
2. Represent entities, actions, numbers and relationships in a structured game
   specification; flag uncertainty and unsupported requirements rather than
   quietly falling back to a generic project.
3. Evaluate and connect reviewed skill interfaces for this game, add missing
   glue or capabilities, and run functional and real-browser tests on the actual
   output before claiming it works.
4. Build distinct conversation, interpretation and planning training/evaluation
   datasets and establish a neural-only baseline. Train or adapt the model only
   after measuring that baseline; retain a held-out set and separate model output
   from deterministic tools in reports.
