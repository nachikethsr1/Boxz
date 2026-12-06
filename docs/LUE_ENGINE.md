# Boxz Language Understanding Engine

**Status:** implemented, integrated, tested, measured.
**Training:** none was run. Weights, tokenizer and checkpoints are byte-identical
(`model.npz` sha256 `b08633f6…`, 131,377,022 B; `tokenizer.json` `a75f6d73…`).

---

## 1. What this engine is for

Boxz should not require perfect English. It should also not invent what the
user meant. Those two requirements pull in opposite directions, and this engine
is the place where the tension is resolved explicitly.

The rule it enforces:

> When the words admit readings that would produce **different software**,
> the engine asks. When they do not, it proceeds — and corrects the spelling on
> the way.

That distinction is the whole design. "platfomer" is one reading, so it is
corrected silently. "quenn and qween" is two possible worlds — one character or
two — so it asks, because merging them would delete a character the user may
have meant to create.

---

## 2. Where it sits

```
user input
   |
   v
LanguageUnderstandingEngine          <-- this engine
   normalize -> spell -> sentences -> intent -> context -> ambiguity -> validate
   |
   +-- needs_clarification --> question (planner and model never run)
   +-- invalid --------------> helpful re-ask
   +-- ready ----------------> corrected text + structured meaning
                                  |
                                  v
                            DecisionEngine  (unchanged)
                                  |
                            skill composer -> execution -> tests
```

Integration points, all additive:

| File | Change |
|---|---|
| `boxz/chat/engine.py` | `_understand()` runs before routing; gates build/modify turns only; owns the pending question |
| `boxz/plan/decision.py` | honours `negated_requirements`; negation-aware concept→skill map |
| `boxz/plan/understanding.py` | `Understood.negated_requirements` field |
| `boxz/nlp/integration.py` | `LanguageFirstPipeline` for callers that want the whole turn |

The planner's own `understand()` is **not** replaced. It receives better input
and one extra field. Replacing a deterministic layer that 168 tests describe
would have been a regression dressed as an upgrade.

The language engine never selects skills. That stays with the planner.

---

## 3. Modules

| Module | File | Responsibility |
|---|---|---|
| A. Preservation | `schema.py` | `raw_input` immutable; corrections recorded, never substituted |
| B. Normalization | `normalize.py` | whitespace, NFKC, punctuation; masks code/paths/URLs first |
| C. Candidates | `spelling.py::SpellingCandidateGenerator` | edit distance + keyboard + frequency + domain + morphology |
| D. Resolver | `spelling.py::ContextualSpellingResolver` | applies a candidate only when the sentence supports it |
| E. Relations | `sentences.py` | subject/action/target/relationship, passive voice |
| F. Negation | `sentences.py` | scoped to the verb or entity it binds to |
| G. Intent & context | `intent.py` | closed intent set; pronoun resolution that returns `None` rather than guessing |
| H. Ambiguity | `ambiguity.py` | identity, role, contradiction, unknown term, reference |
| — Vocabulary | `lexicon.py` | core / domain / skill / user words, with protection |
| — Orchestration | `engine.py` | stage order and the status decision |
| — State | `clarification.py` | pending question, staleness, answer folding |
| — Evaluation | `eval.py`, `cli.py` | metrics and a developer dump |

---

## 4. Structured output

`StructuredUnderstanding`, schema `lue-1.0`. Serialises deterministically.
Abridged:

```json
{
  "schema_version": "lue-1.0",
  "status": "needs_clarification",
  "raw_input": "Make a game with quenn and qween.",
  "normalized_text": "Make a game with quenn and qween.",
  "corrected_text": "Make a game with queen and queen.",
  "intent": "create_game",
  "task": "build_game",
  "entities": [],
  "actions": [{"subject": "", "action": "add", "target": "character",
               "relationship": "add_with", "negated": false}],
  "corrections": [
    {"original": "quenn", "corrected": "queen", "confidence": 0.763,
     "applied": true},
    {"original": "qween", "corrected": "queen", "confidence": 0.763,
     "applied": true}
  ],
  "ambiguities": [{
    "type": "entity_identity",
    "items": ["quenn", "qween"],
    "possible_interpretations": [
      "'quenn' and 'qween' are the same 'queen'",
      "'quenn' and 'qween' are two different characters or objects"
    ],
    "reason": "'quenn' and 'qween' both look like 'queen', and treating them
               as one would merge two things you may have meant separately",
    "component": "entity",
    "severity": "blocking"
  }],
  "clarification": {
    "question": "Did you mean 'quenn' and 'qween' to be the same character, or
                 two different characters or objects?",
    "ambiguity_type": "entity_identity",
    "options": ["the same thing", "two different characters or objects"],
    "kind": "choice"
  },
  "confidence": {
    "spelling": 1.0, "entity": 0.35, "action": 1.0, "relationship": 1.0,
    "intent": 0.95, "context": 1.0, "overall": 0.35, "is_calibrated": false
  }
}
```

### Confidence is honest

`Confidence` is six components plus an overall. **`overall` is the minimum, not
the mean** — five confident components and one failed one must not average to
"fine". `is_calibrated` is `False` and stays `False` until these numbers are
measured against labelled data; they are documented heuristics and are never
shown to a user as probabilities.

---

## 5. Clarification as state

`ClarificationStore` holds at most one pending question per conversation.

- `ask()` records the question, the original request, the ambiguities, and the
  project it belongs to.
- `resolve()` folds the answer back into *the original request* — a bare "two
  different queens" is not a new request to build an unrelated game.
- A changed `project_id` invalidates the question (no stale state leaking into
  a later project).
- An answer that does not address the question re-asks; it never guesses.
- "cancel" clears the state.

One subtlety that is now fixed by design: the engine *learns* disputed names as
user vocabulary (so they survive later turns). Re-reading the request to
re-derive the ambiguity therefore no longer sees those words as unknown, and the
outcome became order-dependent. `resolve()` now carries the recorded ambiguity
forward instead of re-detecting it.

---

## 6. Demonstration

All output below is from the real engine, not written by hand.

### 1. Clear request with spelling mistakes

```
USER : make platfomer were player jum over enemys and collet coines
FIXED: make platformer were player jump over enemies and collect coins
ACK  : Got it -- make platformer were player jump over enemies and collect coins.
BUILD: Built a 12-skill project (game.js, style.css, index.html).
       33 behaviour checks passed. 1 visual check needs a real browser.
```
(All five corrections from the brief's section 7 resolve: `platfomer`,
`enemys`, `coines`, `jum`, and both `qween`/`quenn` → `queen`.)

### 2. Poor grammar — the actor is still right

```
USER : coins collect by player
REL  : subject=player  action=collect  target=collectible
```
Passive voice. Reading the first noun as the subject would have produced
"collectibles collect the player", which is the exact wrong-subject failure the
brief warns about.

### 3. Ambiguous request — asks, and resolves

```
USER : Make a game with quenn and qween.
BOXZ : Did you mean 'quenn' and 'qween' to be the same character, or two
       different characters or objects?
USER : two different queens
      -> status ready, entities: character, quenn, qween
```
The two names are kept as separate characters and become protected vocabulary,
so every later turn leaves them alone.

### 4. Negation

```
USER      : Make a platformer with no enemies
FORBIDDEN : ['enemies']
SKILLS    : (no enemy_patrol)
OUTCOME   : verified
```
Compare with `Make a platformer where enemies attack the player`, which plans
`enemy_patrol`. The negation changes the build, not just the record of it.

### 5. Context resolution

```
USER  : make it faster          (project target is "coins")
REFS  : it -> coins  (kind=thing, confidence 0.8,
                       reason: the project's current target)
```
With two equally plausible referents the resolver returns `None` and the engine
asks, rather than picking the first.

### 6. Unknown user-defined names

```
USER  : Make a platformer with a character named Zorblax
KEPT  : ['Zorblax']
USER  : Add Zorblax as a second player
FIXED : Add Zorblax as a second player      (name untouched)
USER  : Make Zorblax jump higher
FIXED : Make Zorblax jump higher            (still protected)
```

---

## 7. Evaluation

`boxz/nlp/eval.py`, 26 hand-written cases, run by `--eval` and by
`tests/test_lue_eval.py`. Measured on the current build:

| Metric | Value | Threshold |
|---|---|---|
| Cases passing | **100.0%** (26/26) | all |
| **Unjustified guess rate** | **0.0%** | 0.0 — critical |
| Clarification recall | **100.0%** | 1.0 |
| Unnecessary clarification rate | **0.0%** | ≤ 0.10 |
| Intent preservation | **100.0%** | ≥ 0.95 |

Per category: spelling, grammar, negation, contradiction, ambiguous_entity,
ambiguous_entity_named, word_order, technical, informal, capability_gap and
clear_control all at 100%.

The set is deliberately small and adversarial rather than large and easy: every
case contains a spelling error, a grammar error, a negation, an ambiguity, a
contradiction or a user-defined name. Each carries a hand-written rationale, and
a test enforces that every case has one — a machine-generated prompt would have
no reason to be there.

**This is not a general benchmark.** It measures the behaviours the brief names,
on examples written to exercise them. A 100% pass here means the specified
behaviour is implemented, not that Boxz understands English in general.

---

## 8. Performance

Measured on this machine, 80 requests over 4 texts:

| Operation | Time |
|---|---|
| Vocabulary build (20,574 words, corpus cached) | 13 ms |
| Engine construction | < 1 ms |
| `understand()` mean | **0.28 ms** |
| `understand()` p95 | 0.39 ms |
| Peak RSS (process) | ~55 MB |

The first implementation took **266 ms per request**. Profiling showed 483k
`damerau_levenshtein` calls: the candidate generator scanned every vocabulary
word of a similar length. Replacing that with a deletion index (SymSpell-style)
plus a two-character prefix bucket made it **950× faster** at identical
accuracy — the index alone lost two-substitution typos like `enemys`, which the
prefix bucket recovers.

No GPU, no external API, no network. Works with the corpus absent (`--no-corpus`).

---

## 9. Tests

| File | Count | Covers |
|---|---|---|
| `tests/test_lue.py` | 64 | every module, plus the bugs found while building |
| `tests/test_lue_eval.py` | 10 | the evaluation suite and its aggregate thresholds |
| **Total suite** | **1055 passed, 56 skipped** | no regressions |

The 56 skips are pre-existing environment-conditioned tests (CUDA, network,
optional models), unchanged.

Bugs the tests pin, because each was shipped by a plausible implementation:

1. **"quenn and qween" reported as understood** — the identity check ran on the
   corrected text, where both words were already "queen".
2. **"no enemies" still planned an enemy** — a dict comprehension mapped both
   "enemies" and "characters" to `enemy_patrol` and kept the wrong one, so the
   drop silently did nothing.
3. **A stale question swallowed the next request** — "make a snake game" was
   answered as if it were a reply to an earlier question.
4. **The answer depended on turn order** — re-deriving the ambiguity after the
   engine had learned the names made a fresh engine behave differently.
5. **Every sentence-initial capital was an unknown word** — "Make" was offered
   as a misspelling of "makes"; with the corpus absent, of "snake".
6. **The request verb beat the gameplay verb** — "make a platformer where the
   player jumps over enemies" produced the relation `add_over`.

---

## 10. Known limitations

Stated plainly, because claiming otherwise would be the failure mode this
project is built to avoid.

- **Vocabulary is ~20.5k words.** A word outside it with no close neighbour is
  reported rather than guessed — correct behaviour, but it means unusual slang
  or heavily mangled text will produce a question, not an answer.
- **Morphology is plural-only.** `-ed`/`-ing`/`-er` inflections are not
  generated as candidates; they work only because they are in the corpus.
- **The clause reader is pattern-based.** It handles the constructions in the
  evaluation set. It is not a parser, and it does not claim to be.
- **Negation scope resolves a small set of forms.** "It is not that the player
  cannot jump" is beyond it; the engine will read a negation it can see rather
  than a scope it cannot.
- **Confidence is not calibrated.** Documented heuristics; `is_calibrated` is
  `False`.
- **Context resolution is shallow.** It resolves against the project's target
  and skill list. It does not model a dialogue history.
- **The evaluation set is 26 cases written by one author.** It measures the
  specified behaviours, not general English understanding.
- **No cross-turn entity memory without `learn()`.** A name is protected once
  introduced; a character described only at a distance is not tracked.

---

## 11. Remaining work before any training phase

1. **Grow the evaluation set to ~300 hand-written cases** across the categories
   in `docs/LUE_DATASET_SPEC.md`, written by someone other than the implementer.
   The current 26 are an acceptance test, not a benchmark.
2. **Calibrate the confidence components** against that set, or keep
   `is_calibrated = False` and continue using them only as thresholds.
3. **Add a `-ed`/`-ing` morphology generator** so the resolver does not depend on
   the corpus for inflections.
4. **Measure the engine on genuinely poor English** — non-native constructions,
   dropped words — which the current set only gestures at.
5. Only then decide whether a trained component replaces the resolver or the
   clause reader. The ambiguity policy and clarification policy are **not** in
   scope for training: they must stay deterministic and auditable.

**No training was started. The neural model's weights are unchanged.**
