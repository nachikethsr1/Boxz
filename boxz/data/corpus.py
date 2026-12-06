"""Corpus ingestion, cleaning, splitting and sequence construction.

The pipeline is deliberately simple and fully inspectable:

``load_text`` -> ``clean_text`` -> ``split_text`` -> ``TokenizedCorpus``

``TokenizedCorpus`` owns a flat ``uint16``/``uint32`` token array plus a split
boundary, and hands out random ``(x, y)`` batches of ``context_length`` tokens
with ``y`` shifted one position to the right -- the classic next-token objective.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Sequence, Tuple, Union

import numpy as np

from ..config import DataConfig
from ..engine.rng import make_rng
from ..tokenizer.bpe import BPETokenizer
from .registry import DatasetSource, fetch_source, get_source
from .text import (clean_text, dedupe_documents, load_text, split_documents,
                   split_source_documents)

__all__ = ["TokenizedCorpus", "build_corpus", "prepare_dataset", "CorpusStats",
           "split_source_documents", "split_documents_by_content"]


@dataclass
class CorpusStats:
    chars_train: int = 0
    chars_val: int = 0
    tokens_train: int = 0
    tokens_val: int = 0
    vocab_size: int = 0
    bytes_per_token: float = 0.0
    files: List[str] = field(default_factory=list)
    # -- Patch 4: split provenance and data-integrity counters -------------
    split_method: str = ""
    split_version: int = 0
    split_seed: int = 0
    doc_count_train: int = 0
    doc_count_val: int = 0
    duplicate_docs_removed: int = 0
    chat_turns: int = 0
    #: 16-char digests of the per-side document hash lists.  The full lists
    #: would put ~29k entries in a JSON sidecar; a digest is enough to prove
    #: the split did not silently move between runs.
    doc_hashes_train: str = ""
    doc_hashes_val: str = ""

    def to_dict(self) -> dict:
        return {
            "chars_train": self.chars_train,
            "chars_val": self.chars_val,
            "tokens_train": self.tokens_train,
            "tokens_val": self.tokens_val,
            "vocab_size": self.vocab_size,
            "bytes_per_token": round(self.bytes_per_token, 3),
            "files": self.files,
            "split_method": self.split_method,
            "split_version": self.split_version,
            "split_seed": self.split_seed,
            "doc_count_train": self.doc_count_train,
            "doc_count_val": self.doc_count_val,
            "duplicate_docs_removed": self.duplicate_docs_removed,
            "chat_turns": self.chat_turns,
            "doc_hashes_train": self.doc_hashes_train,
            "doc_hashes_val": self.doc_hashes_val,
        }


class TokenizedCorpus:
    """A tokenised dataset split into train/validation ranges."""

    def __init__(self, tokens: np.ndarray, split_index: int, tokenizer: BPETokenizer,
                 stats: Optional[CorpusStats] = None) -> None:
        self.tokens = tokens.astype(np.int32 if tokenizer.vocab_size > 65535 else np.uint16, copy=False)
        self.split_index = int(split_index)
        self.tokenizer = tokenizer
        self.stats = stats or CorpusStats()

    # -- splits ------------------------------------------------------------
    @property
    def train_tokens(self) -> np.ndarray:
        return self.tokens[: self.split_index]

    @property
    def val_tokens(self) -> np.ndarray:
        return self.tokens[self.split_index:]

    def n_tokens(self, split: str) -> int:
        return int(len(self.train_tokens if split == "train" else self.val_tokens))

    # -- batching ----------------------------------------------------------
    def batch(self, batch_size: int, context_length: int, split: str = "train",
              rng: Optional[np.random.Generator] = None) -> Tuple[np.ndarray, np.ndarray]:
        """Sample a random batch of (input, target) token id arrays."""
        data = self.train_tokens if split == "train" else self.val_tokens
        if len(data) <= context_length:
            raise ValueError(f"{split} split has {len(data)} tokens; need > context_length={context_length}")
        rng = rng or np.random.default_rng()
        max_start = len(data) - context_length - 1
        starts = rng.integers(0, max_start, size=batch_size)
        xs = np.stack([data[s: s + context_length] for s in starts]).astype(np.int64)
        ys = np.stack([data[s + 1: s + 1 + context_length] for s in starts]).astype(np.int64)
        return xs, ys

    def iter_batches(self, batch_size: int, context_length: int, split: str = "train",
                     max_batches: Optional[int] = None, seed: int = 0) -> Iterator[Tuple[np.ndarray, np.ndarray]]:
        rng = make_rng(seed)
        n = 0
        while max_batches is None or n < max_batches:
            yield self.batch(batch_size, context_length, split, rng)
            n += 1

    def sequential_batches(self, batch_size: int, context_length: int, split: str = "val"):
        """Deterministic non-overlapping batches (for evaluation)."""
        data = self.train_tokens if split == "train" else self.val_tokens
        stride = context_length
        usable = ((len(data) - 1) // stride) * stride
        starts = list(range(0, usable, stride))
        cur_x, cur_y = [], []
        for s in starts:
            cur_x.append(data[s: s + context_length])
            cur_y.append(data[s + 1: s + 1 + context_length])
            if len(cur_x) == batch_size:
                yield np.stack(cur_x).astype(np.int64), np.stack(cur_y).astype(np.int64)
                cur_x, cur_y = [], []
        if cur_x:
            yield np.stack(cur_x).astype(np.int64), np.stack(cur_y).astype(np.int64)

    # -- persistence -------------------------------------------------------
    def save(self, directory: Union[str, Path]) -> Path:
        d = Path(directory)
        d.mkdir(parents=True, exist_ok=True)
        np.save(d / "tokens_train.npy", self.train_tokens)
        np.save(d / "tokens_val.npy", self.val_tokens)
        with (d / "corpus_stats.json").open("w", encoding="utf-8") as f:
            json.dump(self.stats.to_dict(), f, indent=2)
        return d


def _read_source(path: Path, fmt: str, text_field: str,
                 exclude_rows: Optional[set] = None) -> str:
    if fmt == "codejson":
        # The code corpus stores one JSON object per file under a single "code"
        # key rather than one object per line; keep the file boundary as a
        # separator so the model sees complete pages.
        docs = json.loads(path.read_text(encoding="utf-8"))
        selected = [d["code"] for i, d in enumerate(docs)
                    if not (exclude_rows and i in exclude_rows)]
        return "\n\n".join(selected)
    if fmt == "jsonl":
        parts: List[str] = []
        with path.open("r", encoding="utf-8") as f:
            for i, line in enumerate(f):
                if exclude_rows and i in exclude_rows:
                    continue
                line = line.strip()
                if not line:
                    continue
                obj = json.loads(line)
                val = obj.get(text_field)
                if val is None and "messages" in obj:
                    val = render_messages(obj["messages"])
                if isinstance(val, str) and val:
                    parts.append(val)
        return "\n".join(parts)
    return load_text(path)


def render_messages(messages: List[dict]) -> str:
    """Render chat messages in the canonical format.

    Thin alias over :func:`boxz.chat.template.render_messages`.  There must be
    exactly *one* definition of the conversation format in the codebase: when
    this function had its own copy (joined with newlines, no shared template)
    the pretraining corpus and the SFT/inference prompts disagreed, and the
    model could not reproduce its own answers.
    """
    from ..chat.template import render_messages as _render

    return _render(messages)


def _digest(items: Sequence[str]) -> str:
    """A short stable digest of a list of keys, for the stats sidecar."""
    import hashlib

    if not items:
        return ""
    return hashlib.sha256("\n".join(items).encode("utf-8")).hexdigest()[:16]


def _content_key(doc: str) -> str:
    """16-hex-character content hash used to group duplicates."""
    import hashlib

    return hashlib.sha256(doc.strip().encode("utf-8")).hexdigest()[:16]


def split_documents_by_content(
    docs: Sequence[str],
    val_fraction: float = 0.03,
    seed: int = 1337,
) -> Tuple[List[int], List[int]]:
    """Assign whole documents to train or validation.  Returns index lists.

    Three properties, each of which the previous tail split lacked:

    1. **Whole documents.**  No document contributes tokens to both sides, so a
       validation document is one the model has never seen any part of.  The
       old code cut the token stream at ``len(ids) * (1 - val_fraction)`` with
       no knowledge of boundaries; on this corpus the cut landed inside the
       word ``functions-execution``.

    2. **Grouped by content, not by index.**  Documents are grouped by content
       hash and every member of a group is assigned together.  Without this, two
       copies of the same document can fall on opposite sides and validation
       measures memorised text.

    3. **Shuffled before assignment.**  The corpus is source-ordered
       (Shakespeare, then web code, then p2b, then conversations).  Taking the
       first ``val_fraction`` of documents as validation would produce a
       validation set of nothing but Shakespeare -- disjoint but not
       representative.
    """
    n = len(docs)
    if n == 0:
        return [], []
    if n < 2:
        return [0], []

    groups: Dict[str, List[int]] = {}
    for i, doc in enumerate(docs):
        groups.setdefault(_content_key(doc), []).append(i)

    keys = sorted(groups)
    g = len(keys)
    n_val = max(1, int(round(g * float(val_fraction))))
    n_val = min(n_val, g - 1)
    order = np.random.default_rng(int(seed)).permutation(g)
    val_groups = {int(k) for k in order[:n_val]}

    train: List[int] = []
    val: List[int] = []
    for k, key in enumerate(keys):
        (val if k in val_groups else train).extend(groups[key])
    return sorted(train), sorted(val)


def build_corpus(
    text: str,
    tokenizer: BPETokenizer,
    val_fraction: float = 0.05,
    stats: Optional[CorpusStats] = None,
    *,
    document_split: bool = True,
    split_seed: int = 1337,
    source_documents: bool = True,
) -> TokenizedCorpus:
    """Tokenise ``text`` and split it into train/validation.

    ``document_split=True`` (default) assigns **whole documents**.  The old
    contiguous tail cut remains reachable via ``document_split=False`` so a
    historical configuration can still be reproduced, but it bisects documents
    and must not be used for a new run.

    ``source_documents=True`` (default) uses the builder's own headers
    (:func:`split_source_documents`) rather than raw blank lines, so one code
    file or one conversation stays intact.
    """
    ids = tokenizer.encode(text)
    tokens = np.asarray(ids, dtype=np.int32 if tokenizer.vocab_size > 65535 else np.uint16)
    st = stats or CorpusStats()
    st.vocab_size = tokenizer.vocab_size
    chars = max(1, len(text))
    st.bytes_per_token = chars / max(1, len(ids))

    if not document_split:
        split = min(len(ids), max(1, int(len(ids) * (1.0 - val_fraction))))
        st.tokens_train = split
        st.tokens_val = len(ids) - split
        st.chars_train = int(len(text) * (1.0 - val_fraction))
        st.chars_val = len(text) - st.chars_train
        st.split_method = "token_tail"
        st.split_version = 0
        return TokenizedCorpus(tokens, split, tokenizer, st)

    if len(ids) == 0:
        st.tokens_train = st.tokens_val = 0
        st.chars_train = st.chars_val = 0
        st.split_method = "document"
        st.split_version = 2
        st.split_seed = int(split_seed)
        st.bytes_per_token = 0.0
        return TokenizedCorpus(tokens, 0, tokenizer, st)

    raw_docs = split_source_documents(text) if source_documents else split_documents(text)
    docs = dedupe_documents(raw_docs)
    st.duplicate_docs_removed = len(raw_docs) - len(docs)
    st.chat_turns = sum(d.count("<|user|>") for d in docs)

    train_idx, val_idx = split_documents_by_content(docs, val_fraction, seed=split_seed)

    if not val_idx:
        # A corpus with a single distinct document cannot be split by document
        # without dividing it, which is the thing this function exists to
        # prevent.  An empty validation split is worse than an imperfect one:
        # every evaluation would raise and the run could not be monitored.  Fall
        # back to the token cut and record that we did.
        split = min(len(ids), max(1, int(len(ids) * (1.0 - val_fraction))))
        st.tokens_train = split
        st.tokens_val = len(ids) - split
        st.split_method = "token_tail_fallback"
        st.split_version = 0
        st.split_seed = int(split_seed)
        st.doc_count_train = len(train_idx)
        st.doc_count_val = 0
        return TokenizedCorpus(tokens, split, tokenizer, st)

    sep = tokenizer.encode("\n\n")
    train_ids: List[int] = []
    for i, idx in enumerate(train_idx):
        if i:
            train_ids.extend(sep)
        train_ids.extend(tokenizer.encode(docs[idx]))
    val_ids: List[int] = []
    for i, idx in enumerate(val_idx):
        if i:
            val_ids.extend(sep)
        val_ids.extend(tokenizer.encode(docs[idx]))

    combined = np.asarray(
        train_ids + val_ids,
        dtype=np.int32 if tokenizer.vocab_size > 65535 else np.uint16,
    )
    split = len(train_ids)
    st.tokens_train = split
    st.tokens_val = len(val_ids)
    st.chars_train = sum(len(docs[i]) for i in train_idx)
    st.chars_val = sum(len(docs[i]) for i in val_idx)
    st.split_method = "document"
    st.split_version = 2
    st.split_seed = int(split_seed)
    st.doc_count_train = len(train_idx)
    st.doc_count_val = len(val_idx)
    st.doc_hashes_train = _digest([_content_key(docs[i]) for i in train_idx])
    st.doc_hashes_val = _digest([_content_key(docs[i]) for i in val_idx])
    st.bytes_per_token = chars / max(1, len(combined))
    return TokenizedCorpus(combined, split, tokenizer, st)


def prepare_dataset(cfg: DataConfig, tokenizer: Optional[BPETokenizer] = None,
                    verbose: bool = True) -> Tuple[TokenizedCorpus, BPETokenizer]:
    """Full dataset stage: resolve source -> clean -> train tokenizer -> encode.

    Results are cached under ``cfg.cache_dir`` keyed by dataset name and tokenizer
    configuration so repeated training runs start immediately.
    """
    text, source_name, files, fmt = _resolve_text(cfg)
    text = clean_text(text, min_chars=cfg.min_chars, max_chars=cfg.max_chars,
                      dedupe=cfg.dedupe, lowercase=cfg.lowercase)

    # ``clean_v2`` marks the indentation-preserving, document-deduped pipeline.
    # The old key (``..._v2048_4130426``) names a corpus whose structure had
    # already been destroyed; reusing it would silently load corrupted tokens.
    cache_key = f"{source_name}_v{cfg.vocab_size}_{len(text)}_clean_v2"
    cache = Path(cfg.cache_dir) / cache_key
    tok_path = cache / "tokenizer.json"

    if tokenizer is None:
        if cfg.tokenizer_path and Path(cfg.tokenizer_path).exists():
            tokenizer = BPETokenizer.load(cfg.tokenizer_path)
            if verbose:
                print(f"[data] loaded tokenizer {cfg.tokenizer_path} (vocab={tokenizer.vocab_size})")
        elif tok_path.exists():
            tokenizer = BPETokenizer.load(tok_path)
            if verbose:
                print(f"[data] loaded cached tokenizer {tok_path} (vocab={tokenizer.vocab_size})")
        else:
            if verbose:
                print(f"[data] training BPE tokenizer (vocab_size={cfg.vocab_size}) on {len(text):,} chars...")
            # Train on up to ~4M chars: enough to learn stable merges, bounded
            # cost.  Sample with a *stride* rather than the first N chars: the
            # corpus is source-ordered, so a prefix is all Shakespeare and
            # early code and never reaches the conversations at the end.
            if len(text) <= 4_000_000:
                sample = text
            else:
                stride = max(1, len(text) // 4_000_000)
                sample = text[::stride][:4_000_000]
            tokenizer = BPETokenizer().train(sample, vocab_size=cfg.vocab_size, min_frequency=2, verbose=verbose)
            tokenizer.save(tok_path)
            if verbose:
                print(f"[data] tokenizer saved to {tok_path} {tokenizer.stats()}")

    stats = CorpusStats(chars_train=int(len(text) * (1 - cfg.val_fraction)),
                        chars_val=int(len(text) * cfg.val_fraction), files=files)
    corpus = build_corpus(text, tokenizer, cfg.val_fraction, stats)
    cache.mkdir(parents=True, exist_ok=True)
    (cache / "corpus_stats.json").write_text(json.dumps(stats.to_dict(), indent=2), encoding="utf-8")
    if verbose:
        print(f"[data] corpus ready: {stats.tokens_train:,} train / {stats.tokens_val:,} val tokens "
              f"({stats.bytes_per_token:.2f} bytes/token)")
    return corpus, tokenizer


def _sft_holdout_rows(n_rows: int, cfg: DataConfig, path: Path) -> set:
    """Row indices withheld from pretraining because SFT evaluates on them.

    The row set comes from ``split_examples`` -- the same function the SFT
    trainer and the evaluator call -- so all three stages agree by construction.
    Using a *different* formula here (as an earlier version did) silently leaked
    11 of 12 evaluation rows into pretraining.
    """
    if not cfg.exclude_sft_holdout:
        return set()
    from ..data.build_instruct_v2 import build_examples, split_examples

    if path.name != "boxz_instruct_v2.jsonl":
        # legacy datasets: keep the older single-holdout behaviour
        from ..training.sft import holdout_indices

        return set(int(i) for i in
                   holdout_indices(n_rows, cfg.sft_holdout, seed=3))

    examples = build_examples()
    if len(examples) != n_rows:
        return set()
    _train, dev, test = split_examples(examples)
    held = {render_messages(ex["messages"]) for ex in (*dev, *test)}
    keep_idx: set = set()
    for i, ex in enumerate(examples):
        if render_messages(ex["messages"]) in held:
            keep_idx.add(i)
    return keep_idx


def _is_instruction_source(path: Path, cfg: DataConfig) -> bool:
    """True when this file is the SFT dataset whose rows must be withheld."""
    try:
        return path.resolve() == Path(cfg.sft_path).resolve()
    except OSError:
        return False


def _resolve_text(cfg: DataConfig) -> Tuple[str, str, List[str], str]:
    if isinstance(cfg.dataset, (list, tuple)):
        chunks: List[str] = []
        names: List[str] = []
        for name in cfg.dataset:
            sub = DataConfig(**{**cfg.__dict__, "dataset": name})
            text, src_name, files, _fmt = _resolve_text(sub)
            chunks.append(text)
            names.append(src_name)
        return "\n\n".join(chunks), "+".join(names), names, "mixed"
    name = cfg.dataset
    p = Path(name)
    if p.suffix == ".txt" and p.exists():
        return load_text(p), p.stem, [str(p)], "text"
    if p.suffix == ".jsonl" and p.exists():
        n_rows = sum(1 for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip())
        exclude = _sft_holdout_rows(n_rows, cfg, p) if _is_instruction_source(p, cfg) else None
        return _read_source(p, "jsonl", cfg.text_field, exclude), p.stem, [str(p)], "jsonl"
    # registered dataset
    src: DatasetSource = get_source(name)
    if not src.is_present():
        fetch_source(name)
    fmt = src.fmt
    exclude = None
    if _is_instruction_source(src.path(), cfg):
        n_rows = sum(1 for ln in src.path().read_text(encoding="utf-8").splitlines() if ln.strip())
        exclude = _sft_holdout_rows(n_rows, cfg, src.path())
    return (_read_source(src.path(), fmt, src.text_field or cfg.text_field, exclude),
            name, [str(src.path())], fmt)
