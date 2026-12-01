#!/usr/bin/env python
"""Pre-flight a Boxz training run — and prepare the Kaggle upload folder.

Two jobs, both read-only with respect to your data:

1. ``check`` (default): verify the corpus, the tokenizer, the config and the
   checkpoint directory *before* spending GPU hours.  Every check prints
   PASS/FAIL with the real numbers it measured.

2. ``kaggle-dataset``: copy the corpus + tokenizer manifest into a folder laid
   out exactly the way a Kaggle Dataset must be, so it can be uploaded and
   attached to a notebook.  Nothing is deleted or moved.

    python tools/preflight_kaggle.py
    python tools/preflight_kaggle.py --config configs/kaggle-8m.json
    python tools/preflight_kaggle.py kaggle-dataset --out /tmp/boxz-corpus

Exit code 0 = GO, 1 = NO-GO (a required check failed).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

CORPUS = Path("data/processed/live_corpus.txt")
MANIFEST = Path("data/corpus_manifest.json")


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    required: bool = True


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest()


def run_checks(config_path: str) -> list[Check]:
    out: list[Check] = []
    man = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}

    # -- 1. corpus present ------------------------------------------------
    if not CORPUS.exists():
        out.append(Check("corpus_present", False,
                         f"{CORPUS} missing. The corpus is gitignored; attach it as a "
                         f"Kaggle Dataset (see: tools/preflight_kaggle.py kaggle-dataset)."))
        return out                      # nothing else can be checked
    out.append(Check("corpus_present", True, f"{CORPUS} ({CORPUS.stat().st_size:,} bytes)"))

    # -- 2. corpus integrity ----------------------------------------------
    got = _sha(CORPUS)
    want = man.get("sha256")
    out.append(Check("corpus_sha256", got == want,
                     f"{got[:16]}… vs manifest {str(want)[:16]}…"))

    # -- 3. tokenizer ------------------------------------------------------
    from boxz.config import TrainConfig
    cfg = TrainConfig.load(config_path)
    tok_path = cfg.data.tokenizer_path
    if not tok_path:
        out.append(Check("tokenizer_path_set", False,
                         "config has no tokenizer_path: prepare_dataset will RETRAIN a "
                         "tokenizer with the same vocab size but different ids"))
    else:
        p = Path(tok_path)
        exists = p.exists()
        out.append(Check("tokenizer_present", exists, str(p)))
        if exists:
            tm = json.loads(Path("data/tokenizers/live-2048/manifest.json").read_text())
            out.append(Check("tokenizer_sha256", _sha(p) == tm["sha256"],
                             f"{_sha(p)[:16]}… vs {tm['sha256'][:16]}…"))

    # -- 4. the corpus + tokenizer reproduce the recorded token counts -----
    from boxz.data.corpus import prepare_dataset
    # On a laptop the config's Kaggle paths (/kaggle/working/...) are not
    # writable; redirect the cache to a temp dir so the check still measures
    # the real token counts.
    import tempfile
    from copy import deepcopy
    dcfg = deepcopy(cfg.data)
    try:
        Path(dcfg.cache_dir).mkdir(parents=True, exist_ok=True)
    except OSError:
        dcfg.cache_dir = tempfile.mkdtemp(prefix="boxz-preflight-")
        out.append(Check("cache_dir_redirected", True,
                         f"{cfg.data.cache_dir} not writable here; using {dcfg.cache_dir}",
                         required=False))
    corpus, tok = prepare_dataset(dcfg, verbose=False)
    tr, va = corpus.n_tokens("train"), corpus.n_tokens("val")
    exp = man.get("tokenizer", {})
    out.append(Check(
        "token_counts", (tr, va) == (exp.get("tokens_train"), exp.get("tokens_val")),
        f"{tr:,} train / {va:,} val (expected {exp.get('tokens_train'):,} / {exp.get('tokens_val'):,})"
        if exp else f"{tr:,} train / {va:,} val"))
    out.append(Check("vocab_matches_config", tok.vocab_size == cfg.model.vocab_size,
                     f"tokenizer {tok.vocab_size} vs model cfg {cfg.model.vocab_size}"))

    # -- 5. architecture sanity -------------------------------------------
    m = cfg.model
    out.append(Check("heads_divide_d_model", m.d_model % m.n_head == 0,
                     f"d_model {m.d_model} % n_head {m.n_head} = {m.d_model % m.n_head}"))
    out.append(Check("val_split_nonempty", va > cfg.model.context_length * 2,
                     f"{va:,} val tokens vs ctx {m.context_length}"))

    # -- 6. checkpoint dir writable ---------------------------------------
    ck = Path(cfg.checkpoint_dir)
    if str(ck).startswith("/kaggle/"):
        out.append(Check("checkpoint_dir_writable", True,
                         f"{ck} (created by Kaggle at run time; not testable here)",
                         required=False))
        ck = Path(tempfile.mkdtemp(prefix="boxz-ckpt-"))
    try:
        ck.mkdir(parents=True, exist_ok=True)
        probe = ck / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        out.append(Check("checkpoint_dir_writable", True, str(ck)))
    except OSError as exc:
        out.append(Check("checkpoint_dir_writable", False, f"{ck}: {exc}"))

    # -- 7. nothing accidentally pointed at production weights ------------
    protected = Path("checkpoints/live-sft5m/best")
    overlap = protected.exists() and protected.parent.parent.resolve() in ck.resolve().parents
    out.append(Check("does_not_write_production", not overlap,
                     f"ckpt dir {ck} vs protected {protected}"))

    # -- 8. torch runtime --------------------------------------------------
    try:
        import torch
        dev = "cuda" if torch.cuda.is_available() else "cpu"
        out.append(Check("torch_available", True,
                         f"torch {torch.__version__} device={dev}"
                         + ("" if dev == "cuda" else "  (no GPU: fine for a CPU smoke run)")))
    except ImportError:
        out.append(Check("torch_available", False, "torch is not installed"))
    return out


def build_kaggle_dataset(out_dir: Path) -> int:
    """Write the exact folder to upload as a Kaggle Dataset."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for src in (CORPUS, MANIFEST,
                Path("data/tokenizers/live-2048/tokenizer.json"),
                Path("data/tokenizers/live-2048/tokenizer.vocab.txt"),
                Path("data/tokenizers/live-2048/manifest.json")):
        if not src.exists():
            print(f"  MISSING {src}", file=sys.stderr)
            return 1
        dst = out_dir / src.name
        shutil.copy2(src, dst)
        print(f"  {src} -> {dst} ({dst.stat().st_size:,} bytes)")
    (out_dir / "README.txt").write_text(
        "Boxz training data for one Kaggle Dataset upload.\n\n"
        "Attach this dataset to the notebook, then the corpus is at\n"
        "  /kaggle/input/<dataset-name>/live_corpus.txt\n"
        "and the tokenizer at\n"
        "  /kaggle/input/<dataset-name>/tokenizer.json\n\n"
        "Verify with: python tools/preflight_kaggle.py\n", encoding="utf-8")
    total = sum(p.stat().st_size for p in out_dir.iterdir() if p.is_file())
    print(f"\n{out_dir}: {total/1e6:.2f} MB ready to upload as a Kaggle Dataset")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Boxz pre-training preflight / Kaggle data prep")
    ap.add_argument("command", nargs="?", default="check", choices=["check", "kaggle-dataset"])
    ap.add_argument("--config", default="configs/kaggle-8m.json")
    ap.add_argument("--out", default="kaggle_upload/boxz-corpus")
    a = ap.parse_args(argv)

    if a.command == "kaggle-dataset":
        return build_kaggle_dataset(Path(a.out))

    print(f"Boxz preflight — config {a.config}\n" + "=" * 66)
    checks = run_checks(a.config)
    for c in checks:
        mark = "PASS" if c.ok else ("FAIL" if c.required else "WARN")
        print(f"  [{mark}] {c.name:26s} {c.detail}")
    failed = [c for c in checks if not c.ok and c.required]
    print("=" * 66)
    if failed:
        print(f"NO-GO: {len(failed)} required check(s) failed:")
        for c in failed:
            print(f"  - {c.name}: {c.detail}")
        return 1
    print("GO: every required check passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
