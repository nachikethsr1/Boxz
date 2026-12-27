# Uploaded conversation data: initial review and pilot

Reviewed `boxz_training_data.jsonl.txt` from the branch, without altering it.
It has 40 JSONL conversations, all syntactically valid and alternating user /
assistant messages, with 15 single-exchange and 25 two-exchange conversations.
There were no exact duplicate conversations, user messages or assistant messages
in this batch. A simple email/phone pattern scan found no hits; this is **not**
a privacy guarantee or a substitute for reviewing consent and content.

Using `checkpoints/restored-live-sft5m`'s tokenizer and the actual training
rendering, the full conversations ranged from 36 to 146 tokens; all fit in the
192-token model context when used without an additional system message. Three
were over 128 tokens. Other prompt context would use part of that window.

The data is a useful start but is too small to establish general chat ability.
Some examples merit editing before training a production checkpoint: line 24
includes an intentionally incorrect assistant interpretation before a correction,
and the current trainer trains on **every** assistant turn; line 26 says “placing”
an object even though there is no tool action; line 11 categorically says the
assistant has no browser, which may not reflect future tool configurations.
These are observations about individual examples, not automatic filtering. The
original data was not changed.

## Small isolated experiment

Ran the supplied data against the restored 8.1M checkpoint with the fixed
next-token evaluation mask: 40 steps, batch 2, 192-token maximum, learning rate
3e-5, two CPU cores, 32 training conversations and 8 randomly held out for
development. Replay was disabled; other skills could be forgotten. The model
and outputs were written under `/tmp`, not installed in the live app or
committed. Randomly held-out examples from 40 conversations and overlapping
concepts in qualitative prompts are not a statistically meaningful independent
generalization test.

Development answer-token loss changed from 5.3640 to 5.0057, but the model-only
qualitative results remained poor. A question about a game loop produced an
unrelated HTML fragment; a short enemies-and-towers idea led to repetitive text;
and a question about a lost diver did not retrieve the relevant fact. Several
outputs hit the 64-token generation limit. The pilot is **not suitable for
use as a chatbot**, and no model has been swapped into the running app.

To reproduce without overwriting a live checkpoint:

```sh
PYTHONPATH=. OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 \
  python3 tools/conversation_pilot.py --dataset boxz_training_data.jsonl.txt \
  --max-length 192 --holdout 8 --out /tmp/boxz-upload-pilot
```

A `.jsonl.txt` upload is now explicitly loaded as JSONL; ordinary `.txt` block
files still use the original parser. This prevents the uploaded file from being
silently read as zero training examples. Before a larger run, collect and review
more varied permissioned examples, use disjoint scenarios for evaluation, and
check actual conversations, regressions and forgetting—not just loss.
