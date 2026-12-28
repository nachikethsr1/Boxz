# Uploaded 800-conversation training file: initial checks

Reviewed `boxz_train_800.jsonl (1).txt` at commit `62bf807`. All 800 lines
parsed as JSON objects with a non-empty `messages` array alternating user and
assistant turns and ending with an assistant. There were no exact duplicated
whole conversations and no exact conversation duplicates with the earlier
40-row upload. Two repeated user-message occurrences came from the same generic
follow-up (“explain that more simply”) in different contexts; that alone is not
a duplicate conversation. These checks do not establish semantic quality.

Using the restored 8.1M checkpoint tokenizer and the training rendering, complete
conversations were 13–163 tokens (median 62.5); all fit in the 192-token context
without extra system context. Eight exceed 128 tokens, so the 128-token pilot
setting would truncate those. There were 527 one-exchange conversations and
273 two-exchange conversations; none has three or more exchanges. They can
teach short follow-ups but do not directly cover longer dialogue behavior.

A basic email/phone-like pattern check found one number-like sequence, which on
inspection was pixel-art symmetry notation, not a phone number. This scan does
not establish privacy, permission or the absence of sensitive data. A small
manual sample covers multiple topics but is not a full correctness, safety,
consent, duplication-by-meaning or bias review. Some examples use categorical
statements about access to files or tools; those should be evaluated against
the real deployment's capabilities, not learned as universal facts.

The upload's duplicate-download suffix meant the instruction loader previously
read it as an ordinary block-style `.txt` file and returned zero examples. The
loader now handles filenames such as `.jsonl (1).txt` as JSONL; ordinary `.txt`
block parsing is unchanged, and malformed JSONL raises an error.

This file is the 800-row training set only. The requested separate validation
and final-test sets have not been identified on this branch. Do not use this
file as the final test set or report model quality from training loss. Check
scenario overlap and run actual model-only conversations on independent held-out
sets before selecting or deploying a trained checkpoint.
