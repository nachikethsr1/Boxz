# Conversation training pilot

The current live Boxz answers many turns with deterministic conversation rules;
its checkpoint alone does not reliably sustain conversation. This experiment
trained a **separate** copy of the 8,115,200-parameter NumPy checkpoint for
40 steps with two CPU cores, on 30 small hand-written synthetic examples
(25 training, 5 development). No live checkpoint or server was changed. No
replay was used, so forgetting other abilities is a concern. The 192-token
checkpoint was trained here with a 128-token limit. This is a tiny diagnostic,
not a production-quality data set or a claim of learned dialogue ability.

With the corrected target mask, development answer-token loss was 5.5065 for
the base and 4.8605 for the final pilot checkpoint. The original training run
selected its checkpoint using a flawed, unshifted evaluation mask; these numbers
were recomputed afterward and do not validate that selection. That is a
small, related five-example split, **not an independent quality benchmark**.
In greedy model-only probes, the pilot still produced incoherent answers or
unrequested HTML. For example, on “I am frustrated because you keep ignoring
my idea,” it replied “Here is the player of the frame of the frame of the
frame.” On the follow-up “What role does the player have?” in a discussion of
sending enemies against towers, it generated the start of unrelated HTML.
The model's game-loop explanation also generated HTML. The pilot is therefore
**not suitable to deploy**. The samples use similar concepts to parts of the
small training set, so they do not measure generalization independently either.

To reproduce (the output directory must not exist):

```sh
PYTHONPATH=. OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 \
  python3 tools/conversation_pilot.py --out /tmp/boxz-conversation-pilot-run
```

The script limits affinity to two available CPUs when supported, keeps the
checkpoint separate, and saves raw model-only outputs and the training report.
Results can vary with hardware or numerical libraries. Next, collect diverse,
permissioned multi-turn dialogue with disjoint scenarios, corrections and casual
speech; hold out whole scenarios and use human review of conversation quality and
regression tests for building. Train/evaluate larger runs with replay, check for
forgetting, and deploy only a checkpoint that meaningfully improves the held-out
conversations. Loss alone or matching a few examples is not enough.

During this pilot we found that the existing SFT evaluator selected positions
from the unshifted label mask even though next-token targets are shifted. That
skipped some real answer tokens and included some masked targets. The evaluator
now selects directly from the shifted targets; a regression test covers multiple
assistant turns. Earlier SFT holdout-loss reports produced with that evaluator
should not be compared with the corrected figures as if they used the same
metric. Training gradients were not changed by this fix.
