"""Run a small, non-deploying NumPy conversation fine-tuning experiment.

Run from the repository root with BLAS threads limited before Python starts.
Outputs are placed in the explicitly provided, newly created directory.
This is a diagnostic pilot, not a validated conversational model.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from boxz.chat.engine import ChatEngine
from boxz.config import GenerationConfig
from boxz.training.checkpoint import load_checkpoint
from boxz.training.sft import InstructionTuner, SFTConfig

# Qualitative probes are not trained on directly. Some share concepts with the
# small synthetic training set; they are not an independent evaluation corpus.
PROBES = [
    ["Hey bro, how are you?"],
    ["Can you explain what a game loop is in simple words?"],
    ["I want a game where I send enemies to attack towers.", "What role does the player have?"],
    ["I am frustrated because you keep ignoring my idea."],
    ["A whale carries a lost diver home.", "Who needs help?"],
]


def sample(checkpoint: str) -> list[dict]:
    ck = load_checkpoint(checkpoint)
    config = GenerationConfig(max_new_tokens=64, temperature=0, top_k=None,
                              top_p=1.0, repetition_penalty=1.0)
    cases = []
    for turns in PROBES:
        engine = ChatEngine(ck.model, ck.tokenizer, model_only=True)
        messages = []
        for text in turns:
            reply = engine.reply(text, config)
            messages.append({'user': text, 'model': reply.text,
                             'tokens': reply.tokens_generated, 'finish': reply.finish_reason})
        cases.append({'turns': messages})
    return cases


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--checkpoint', default='checkpoints/restored-live-sft5m')
    parser.add_argument('--dataset', default='data/experiments/conversation_pilot.jsonl')
    parser.add_argument('--out', required=True, help='new output directory; never the live checkpoint')
    parser.add_argument('--max-length', type=int, default=128, help='training token limit (clamped to model context)')
    parser.add_argument('--holdout', type=int, default=5, help='number of development conversations')
    args = parser.parse_args()
    output = Path(args.out).resolve()
    if output.exists():
        parser.error('--out must name a directory that does not already exist')
    if output.is_relative_to(Path(args.checkpoint).resolve()):
        parser.error('--out must not be inside the source checkpoint')
    if hasattr(os, 'sched_getaffinity') and hasattr(os, 'sched_setaffinity'):
        allowed = sorted(os.sched_getaffinity(0))
        if len(allowed) > 2:
            os.sched_setaffinity(0, set(allowed[:2]))
    cfg = SFTConfig(dataset=args.dataset, steps=40, batch_size=2, lr=3e-5,
                    min_lr=3e-6, warmup_steps=5, max_length=args.max_length, eval_interval=20,
                    holdout=args.holdout, replay_ratio=0, seed=17, out_dir=str(output))
    trainer = InstructionTuner(args.checkpoint, cfg)
    base_dev_loss = trainer.evaluate()
    base = sample(args.checkpoint)
    report = trainer.fit()
    checkpoint = str(output / 'best')
    if not Path(checkpoint).is_dir():
        raise RuntimeError('Training did not produce a best checkpoint')
    results = {'base_checkpoint': args.checkpoint, 'pilot_checkpoint': checkpoint,
               'base_dev_loss': base_dev_loss,
               'pilot_dev_loss': report['best_holdout_loss'],
               'base': base, 'pilot': sample(checkpoint),
               'warning': ('Tiny synthetic sample, small related dev split and qualitative probes. '
                           'No independent test or human quality score; never deploy automatically.')}
    (output / 'conversation_samples.json').write_text(json.dumps(results, indent=2), encoding='utf-8')
    print('Samples and comparison saved to', output / 'conversation_samples.json')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
