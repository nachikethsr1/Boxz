# Text-skill platformer prototype

The coding system recognizes a narrowly specified request such as **“make a
platform game”** and emits `index.html`, `style.css`, and `app.js`. The page
contains a player, three elevated platforms and a goal. Left/right or A/D move;
Space, W or Up jumps; R restarts. It returns the files in the normal coding
project artifacts; the text-skills route generates no model tokens.

`boxz/coding/text_game.py` contains the explicitly reviewed skill plan. It reads
15 code snippets by ID from `skills/libraries/skills_basic_medium.txt`, checks each against its
reviewed content digest, and places them in a fixed order with a single input
map and fixed-step loop. It refuses changed or missing reviewed snippets until
reviewed again. Other snippets in the text file are **not** enabled. This is
not the existing BOXZ manifest registry, and is not an automatic converter for
all text skills. The original file has missing references and at least one
conflicting dependency (`rectangles_collide` requires `create_object`, which
conflicts with the platformer player), so the audited adapter supplies the
necessary runtime components rather than blindly following that metadata.

Only plain platformer requests are matched; requests with extra features are
left to the existing planner, not silently reduced to this simple game. The
prototype does not support editing via follow-up, touch controls, enemies or
procedural generation. Its response says what was checked and does not assert
that a generated instance was browser-tested. Language understanding may still
ask a clarification before routing some phrasings (e.g. “basic”).

## Tests

`python3 -m pytest tests/test_text_game.py` checks parsing, error handling,
integration, JS syntax, landing, movement, jumping, reaching the goal from the
start, and restart using Node with a stubbed DOM. This is not a browser test.
The optional real-Chromium test uses `tests/browser/text_platformer.cjs` and
requires `npm install --no-save --no-package-lock playwright-core @sparticuz/chromium`,
a compatible Chromium system library installation, and `BOXZ_BROWSER_TEST=1`.
It checks real keyboard events,
landing, jump, goal collision and restart. Never mark an unavailable browser as
a pass. The hash pins also mean edits to reviewed skill snippets require
re-review and updated test coverage before changing the digest.

In this sandbox, an attempted real-browser run could not start Chromium because
`libnspr4.so`, `libnss3.so`, and `libnssutil3.so` were missing. Installing the
system packages was blocked because the Debian package host could not be
reached. The Node-based checks passed, but **the real-browser test remains
unverified here**.
