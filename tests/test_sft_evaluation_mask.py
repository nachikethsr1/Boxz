from types import SimpleNamespace

import numpy as np

from boxz.data.instructions import InstructionExample, encode_example
from boxz.tokenizer.bpe import BPETokenizer
from boxz.training.sft import InstructionTuner


def test_evaluation_scores_shifted_assistant_targets_only():
    tokenizer = BPETokenizer().train('user says hello assistant answers goodbye ' * 40, vocab_size=280)
    example = InstructionExample([
        {'role': 'user', 'content': 'user says hello'},
        {'role': 'assistant', 'content': 'assistant answers goodbye'},
        {'role': 'user', 'content': 'user says hello again'},
        {'role': 'assistant', 'content': 'goodbye'},
    ])
    x, y = encode_example(example, tokenizer, 128)
    logits = np.zeros((1, len(x), tokenizer.vocab_size), dtype=np.float32)
    # Every real assistant target gets high probability, while padding/masked
    # targets get low probability. Wrong shifted mask indices are penalized.
    for index, target in enumerate(y):
        logits[0, index, int(target) if target != tokenizer.pad_id else 1] = 6
    class Model:
        def __call__(self, inputs):
            return SimpleNamespace(data=logits), None
    tuner = InstructionTuner.__new__(InstructionTuner)
    tuner.tokenizer = tokenizer
    tuner.cfg = SimpleNamespace(max_length=128)
    tuner.holdout = [example]
    tuner.model = Model()
    expected = np.log(np.exp(6) + tokenizer.vocab_size - 1) - 6
    assert abs(tuner.evaluate() - expected) < 1e-5
