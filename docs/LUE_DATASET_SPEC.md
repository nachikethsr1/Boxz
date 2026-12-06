# Language Understanding — Dataset Specification

**Status: specification only. No training was run, no weights were touched.**
This document prepares the data a future training phase would need. It is
written before the data so that the data is collected against a definition
rather than rationalised after the fact.

---

## 1. Why this dataset exists

The Language Understanding Engine is deterministic and works now (§6 of
`docs/LUE_ENGINE.md`). What it cannot do is generalise: it resolves the
misspellings in its vocabulary, and anything outside that is either corrected by
edit distance or left alone and reported.

A trained model would replace the *spelling resolver* and the *clause reader*,
not the ambiguity policy. That boundary is the single most important design
constraint here: **the model must not be trained to decide whether to ask.** That
decision belongs to the deterministic detector, because it must be auditable and
must never be negotiable under pressure from a loss function.

---

## 2. Record format

One JSON object per line, UTF-8:

```json
{
  "id": "lue-000123",
  "split": "train",
  "difficulty": "medium",
  "categories": ["spelling", "negation"],
  "input": {
    "text": "make platfomer were player jum over enemys but no coines",
    "context": {"skills": ["create_player"], "target": "player"}
  },
  "expected": {
    "status": "ready",
    "normalized_text": "make platformer where player jump over enemies but no coins",
    "corrections": [
      {"original": "platfomer", "corrected": "platformer"},
      {"original": "jum", "corrected": "jump"},
      {"original": "enemys", "corrected": "enemies"}
    ],
    "entities": [{"name": "player", "type": "player"}],
    "actions": [
      {"subject": "player", "action": "jump", "target": "enemy",
       "relationship": "jump_over", "negated": false}
    ],
    "negated_requirements": ["collectibles"],
    "ambiguities": [],
    "clarification": null
  },
  "provenance": {"author": "human", "reviewed": true, "date": "2026-12-01"}
}
```

Fields are exactly those on `boxz.nlp.schema.StructuredUnderstanding`, so a
record can be validated by constructing the dataclass. `context` is optional and
may be empty.

### Required per example

| Field | Meaning |
|---|---|
| `input.text` | the user's words, **verbatim**, misspellings included |
| `input.context` | project/conversation state, or `{}` |
| `expected.status` | `ready` / `needs_clarification` / `invalid` |
| `expected.corrections` | every correction that *should* be applied, and no others |
| `expected.negated_requirements` | canonical concept names |
| `expected.ambiguities` | `type` + `possible_interpretations` when asking |
| `expected.clarification` | the question's *content requirements*, not literal text |
| `difficulty` | `easy` / `medium` / `hard` |
| `categories` | one or more of the list in §3 |
| `provenance` | who wrote it and whether it was reviewed |

`expected.clarification` is specified as content, not as a string
(`{"must_mention": ["quenn","qween"], "must_offer": 2}`), so a good paraphrase is
not penalised and a bad question cannot pass by string match.

---

## 3. Categories and minimum counts

| Category | Minimum | What it must contain |
|---|---|---|
| `spelling` | 400 | transposition, dropped letter, doubled letter, phonetic (`nite`/`night`), keyboard-adjacent, vowel substitution |
| `grammar` | 300 | missing articles, wrong tense, missing `-s`, double modal, fragment |
| `word_order` | 150 | subject/verb/object permutations that change meaning |
| `negation` | 300 | all forms: `not`, `no`, `never`, `without`, `cannot`, `don't`, `disable`, `remove`, `avoid` |
| `ambiguous_entity` | 200 | two surfaces for one word; two names one edit apart |
| `ambiguous_relationship` | 150 | who does what to whom, genuinely undetermined |
| `contradiction` | 120 | stated and denied, invincible+damage, no-X-but-add-X |
| `context` | 250 | pronouns, definite references, ordinal references, stale context |
| `technical` | 200 | library names, identifiers, code spans, file paths |
| `user_names` | 200 | invented names that must survive every turn |
| `informal` | 150 | slang, emphasis (`soooo`), missing punctuation, all-caps |
| `clear_control` | 400 | perfectly ordinary requests that must **not** trigger a question |

**Total minimum: 2,820.** `clear_control` is deliberately the largest single
category: the dominant real-world failure of a system like this is asking
unnecessary questions, and a dataset without a large negative class will train a
model that asks.

---

## 4. Splits

| Split | Share | Rule |
|---|---|---|
| `train` | 80% | |
| `dev` | 10% | |
| `test` | 10% | **never** appears in training, prompt tuning, or vocabulary |

Splitting is by **request template**, not by row: two phrasings of the same
underlying request must land in the same split, or the test set measures
memorisation. The split key is a normalised signature of the plan and the
sentence skeleton, the same technique `boxz/data/blueprint_dataset.py` uses to
avoid near-duplicate inflation.

Held-out evaluation prompts from `boxz/nlp/eval.CASES` are **excluded from all
three splits.** They are the acceptance test; if they appear in training, the
reported metric means nothing.

---

## 5. Authoring rules

1. **Human-written.** The brief forbids relying on machine-generated prompts.
   Synthetic data may be used only to *augment* a human core, and every
   augmented row must be labelled `provenance: synthetic` and capped at 30% of
   its category.
2. **Behaviour, not output.** An example states what the correct behaviour is
   (`status`, which requirements are negated), not the exact string. Literal
   matching trains mimicry.
3. **Every `needs_clarification` row must name a real ambiguity.** An example
   that asks because the annotator was unsure is a bad example: it teaches the
   system to ask when it should not.
4. **Every `ready` row must be genuinely unambiguous.** If an annotator had to
   pick a reading, the row belongs in `ambiguous_*`, not in `clear_control`.
5. **Negation examples must differ in what they require**, not in wording.
   "Don't add enemies" and "no enemies" are two forms of one requirement;
   "no enemies" and "enemies don't attack" are two different requirements.
6. **Two-reviewer rule** for `negation`, `contradiction`, and
   `ambiguous_entity` — these are the categories where a wrong label silently
   teaches the inverse of the intent.

---

## 6. What is trained, and what is not

| Component | Trained? | Why |
|---|---|---|
| Spelling resolver | yes | edit distance does not generalise to unseen typos |
| Clause reader (subject/action/target) | yes | word order needs learned grammar |
| Negation scope | yes | the hard part: which verb a negation binds to |
| **Ambiguity detector** | **no** | must stay deterministic and auditable |
| **Clarification policy** | **no** | must never be traded away by a loss |
| Vocabulary / protection | no | explicit, user-owned |

The trained components must be evaluated on the same metrics as the current
engine (`boxz/nlp/eval.py`), against the same thresholds, or the replacement
cannot be justified.

---

## 7. Acceptance criteria for the trained replacement

The trained components replace the deterministic ones **only if** they beat them
on the held-out test split without regressing the two critical metrics:

- `unjustified_guess_rate` = 0.0 (unchanged; a regression here is disqualifying)
- `unnecessary_clarification_rate` ≤ current 0.0
- `intent_preservation_rate` > 0.95 (current: 1.0 on the hand-written suite)

A model that improves spelling accuracy while guessing on one ambiguous request
is not an improvement, and the evaluation is built to say so.

---

## 8. Not done in this phase

- No synthetic data was generated.
- No training job was started.
- No weights, tokenizer, or checkpoint were modified.
- The dataset itself does not exist yet — this is the specification for it.
