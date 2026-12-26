# Boxz text skill libraries

All 31 uploaded text skill libraries are in [`libraries/`](libraries/). The
source files are preserved whole because most contain skills at several levels
and some have shared notes or cross-file dependencies. The level folders provide
**indexes into the original files**, not duplicate executable snippets:

- [`basic/`](basic/) — source `BASIC` entries.
- [`medium/`](medium/) — source `INTERMEDIATE` (or `MEDIUM`) entries.
- [`advanced/`](advanced/) — source `ADVANCED` and `ULTRA` entries; ULTRA is
  still marked in the index.
- [`unclassified/`](unclassified/) — entries with no recognized source level.
  The 169 legacy entries without level labels are not silently guessed.

Indexes are source-qualified: if two files define the same ID, both appear
separately. Labels describe the source, not verified difficulty, correctness,
or permission to run a snippet. The application still uses its reviewed,
hash-pinned plans and keeps conflicting editions isolated. To refresh the
indexes after a source change, run `python tools/index_text_skills.py` (or add
`--check` to verify they are up to date).

The separate `data/skills/` directory contains the existing executable
manifest-based skill packages. Those are not uploaded text libraries and remain
in place to preserve their existing loader and runtime behavior.
