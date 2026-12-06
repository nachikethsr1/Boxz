# How to add a skill

A skill is a **directory** under `data/skills/` with a manifest and the source it
ships. The engine never reads a skill's source at planning time — it reads the
manifest — so a skill is a unit of *capability with a contract*, not a file that
happens to be included.

You add a skill by writing four things correctly. Nothing else needs to change:
no registry edit, no composer branch, no planner special case. If you find
yourself editing the composer or the decision engine to make a new skill work,
the skill's declaration is wrong.

---

## 1. The directory

```
data/skills/your_skill/
  skill.json      the contract (required)
  main.js         behaviour, or
  main.css        styling, or
  page.html       markup — a skill may ship any mix
```

File names are declared in the manifest; they are not inferred from the
extension. `role` is `source` for code, or `docs` for prose the composer skips.

## 2. The manifest

```json
{
  "id": "double_jump",
  "name": "Double jump",
  "description": "Allows a second jump while airborne, once per landing.",
  "category": "motion",
  "version": "1.0.0",

  "files": [{"path": "main.js", "language": "javascript", "role": "source"}],

  "params": [
    {"name": "extra_jumps", "type": "int", "default": 1, "min": 1, "max": 3},
    {"name": "power", "type": "float", "default": 320.0, "min": 100.0, "max": 600.0}
  ],

  "requires": ["object:player", "system:physics", "system:input"],
  "provides": ["system:double_jump"],
  "after": ["gravity_jump"],
  "conflicts": [],

  "assertions": [
    {"id": "second_jump_rises",
     "expr": "var p=BOXZ.get('player');p.vy=0;p.onGround=false;BOXZ.press(' ');BOXZ.step(1);BOXZ.release(' ');BOXZ.press(' ');BOXZ.step(1);BOXZ.release(' ');(p.vy<0)",
     "description": "a jump while airborne pushes the object up",
     "tier": "headless"}
  ],

  "docs": "Reads BOXZ.state.input and writes vy, like gravity_jump. Runs after it."
}
```

Every field has a job:

| field | why it exists |
|---|---|
| `id` | the only name a blueprint may use. Unique, `[a-z][a-z0-9_]*`. |
| `description` | shown to the model in the schema prompt. Say what it *does*, not what it is called. |
| `params` | the complete set of things a planner may configure. `type` is one of `int, float, bool, string, color`; `min`/`max` are enforced at parse time, so an out-of-range plan is rejected before composition. |
| `requires` | slots that must already exist. **Existence only** — never ordering. |
| `provides` | slots this skill makes available to others. |
| `after` | "register me after these skills". This is ordering, and it is separate from `requires` on purpose: gravity *needs* a mover to exist but must *run before* it. |
| `conflicts` | skills that cannot coexist with this one. |
| `assertions` | what the verifier runs. This is the honest part of the skill. |
| `docs` | the sentence a human reads when a plan is refused. |

`_`-prefixed directories (`_runtime`) are infrastructure, not skills: they are
exempt from assertion checks and never appear in the catalogue.

## 3. The source

The composer runs skills in resolved order, each as an IIFE against the shared
runtime `BOXZ`. Three rules, and they are the whole architecture:

**One integrator.** Only `simple_movement` (and `wrap_around`) may write
`o.x += o.vx * dt`. Everything else *sets velocity*. Two skills integrating is
how a player moves twice as fast in one frame.

**One owner per slot.** If two skills would both write `system:controls`, one of
them is wrong. `touch_controls` was originally written as a second input system
and had to become a policy layer on top of `keyboard_controls` — same input map,
one movement path. Expect the same correction for any new input-like skill.

**Placeholders are language-aware.** `__name__` is replaced by a literal that is
correct in the file's language: `"#4da3ff"` in JavaScript, bare `#4da3ff` in CSS,
escaped in HTML. Use `__param__` and never hard-code a value the manifest
declares; the composer refuses to emit a placeholder that the manifest does not
declare, so a typo is a build error rather than an `undefined`.

## 4. The assertions are the skill

This is the part that is not optional, and the part that is easy to fake. An
assertion that cannot fail is not a test.

Write assertions that observe the *behaviour the skill exists for*, and prefer a
distance/state check over a presence check:

```json
{"id": "lands_on_the_floor",
 "expr": "var p=BOXZ.get('player');p.x=400;p.y=0;p.vy=0;p.onGround=false;BOXZ.step(240);var q=BOXZ.get('player');var y0=q.y,g0=q.onGround;BOXZ.step(30);(g0 && Math.abs(BOXZ.get('player').y-y0)<0.5)",
 "description": "an object dropped from the top ends up resting and stays put"}
```

`y < height` is a vacuous assertion: it passed while the body was 28px inside
the floor. Check where it *lands*, not that it exists.

Declare the tier honestly:

| tier | meaning |
|---|---|
| `headless` (default) | runs in jsdom against `window.BOXZ`. Real behaviour. |
| `browser` | needs layout/paint/computed styles that jsdom does not implement. Reported as *not verified*, never as passing. |
| `human` | needs a person to judge it (does it feel good). Never automated; say so. |

A skill with only `browser` assertions is *not* verified by the suite. That is
allowed; claiming otherwise is not.

## 5. Verify your work

```bash
# the skill loads and its manifest is well-formed
PYTHONPATH=. python3 -m pytest tests/test_skills_schema.py -q

# it composes, in the right place, without breaking anyone
PYTHONPATH=. python3 -c "
from boxz.skills import Composer, SkillRegistry
reg = SkillRegistry.from_directory('data/skills')
p = Composer(reg).compose([('create_player',{}), ('keyboard_controls',{}),
                           ('gravity_jump',{}), ('simple_movement',{}),
                           ('double_jump',{})])
print(p.order)
"
```

Then run the orchestrator on a plan that includes it and read the report — not
just the exit status:

```bash
PYTHONPATH=. python3 -c "
from pathlib import Path
from boxz.skills import SkillRegistry
from boxz.plan import DecisionEngine, Orchestrator
reg = SkillRegistry.from_directory('data/skills')
d = DecisionEngine(reg).decide('make a platformer')
d.blueprint.skills.append(__import__('boxz.plan').SkillChoice(id='double_jump'))
run = Orchestrator(reg, workspace=Path('/tmp/p')).run(d.blueprint)
print(run.message)
for a in (run.verify.failures() if run.verify else []):
    print('FAIL', a.assertion_id, a.detail)
"
```

## 6. Make the planner able to choose it

A skill nobody selects is a skill nobody has. Add the phrasing that should
trigger it to `CONCEPTS` in `boxz/plan/understanding.py`:

```python
Concept("double_jump", "double_jump",
        (r"\bdouble jump\b", r"\btwo jumps?\b", r"\bair jump\b")),
```

Ordering within `CONCEPTS` only affects the emitted skill order, never whether
a concept is detected. Then add the genre implication if it belongs to one
(`GENRES["platformer"]["implies"]`).

## 7. What not to do

- **Do not** add a special case in the composer or the decision engine for your
  skill. If it needs one, its declaration is incomplete.
- **Do not** copy an existing skill and rename it. A near-duplicate is a
  maintenance cost with no new capability; if the behaviour differs only by
  numbers, it is a `param`.
- **Do not** claim a `browser` assertion is verified by the headless suite.
- **Do not** write an assertion that cannot fail.
