# AGENTS.md — triggertrail

Guidance for agents working in this repository. The repo is a public Apache-2.0
Python package; keep it offline, deterministic and honest.

## Commands

```sh
uv sync --extra dev
uv run ruff check .
uv run pytest -m 'not live' -q          # offline unit tests
uv run pytest -q                        # offline + live (real SQLite FTS5)
uv run python experiments/run_scan.py   # regenerate reports/ deterministically
uv run python experiments/run_scan.py --check
uv run triggertrail info
```

Runtime is stdlib only (`sqlite3`, `argparse`, `json`, `csv`, `hashlib`,
`random`, `dataclasses`, `pathlib`, `re`). Dev dependencies are pinned through
`uv.lock` (`pytest`, `ruff`). No services, ports, secrets, network calls, GPUs
or paid APIs. FTS5 must be enabled in the Python's `sqlite3`.

## Layout

- `src/triggertrail/config.py` — `Config` dataclass, JSON parsing, schema validation (rejects out-of-scope shapes).
- `src/triggertrail/generator.py` — deterministic, state-aware write-sequence generator.
- `src/triggertrail/oracle.py` — executes sequences, runs FTS5 `integrity-check(rank=1)`, compares MATCH/snippet against a rebuilt reference index.
- `src/triggertrail/minimize.py` — ddmin + greedy pass; committed txns are flattened, rollbacks stay atomic.
- `src/triggertrail/sqlgen.py` — identifiers/literals, standalone repro rendering, statement splitting.
- `src/triggertrail/classify.py` — finding classes, search impacts, integrity-error markers.
- `src/triggertrail/corpus.py` — 39 authored defects + 39 paired hardened controls in `_SPECS`.
- `src/triggertrail/runner.py`, `report.py`, `cli.py` — scan/summary, JSON/CSV/Markdown, CLI.
- `experiments/run_scan.py` — the only supported way to produce `reports/`.
- `tests/` — unmarked = offline unit; `pytest.mark.live` = real SQLite triggers/scan/CLI.
- `examples/humemdb243/` — schema + config user-input example.

## Invariants

- **Never hand-edit generated files** in `reports/` (`scan.json`, `scan.csv`, `scan.md`, `findings.md`, `repros/*.sql`). Change code, rerun `experiments/run_scan.py`, commit the output. `--check` must pass on the committed tree.
- **Every defect gets a paired control** (`control__<defect_id>`) with the same main/FTS tables and `hardened_triggers`. All controls must stay clean under both `recursive_triggers` settings and every generated operation. If a control flags, fix the control pattern or generator bug; do not weaken assertions.
- **Unsupported schema shapes are rejected, never counted as findings**: contentless/ordinary FTS5, custom `tokenize=`/`prefix=`, `WITHOUT ROWID`, non-`INTEGER PRIMARY KEY` rowids, composite or tokenized unique keys, `NOT NULL` tokenized columns without `nullable_columns`. They raise `UnsupportedConfigError` in `validate_config`.
- **Live tests use real SQLite FTS5**; do not mock the oracle in live tests. Offline tests must not require FTS5 or SQLite execution.
- **Integrity errors vary**: observed messages are `database disk image is malformed` and `fts5: checksum mismatch for table "..."`. Use `classify.is_integrity_check_error` in tests instead of a single literal.
- **Seeding is deterministic**: `stable_seed(config_id, seed, rt)` uses SHA-256; don't switch to `hash()`. Ops are immutable; add new op kinds only with matching handling in the oracle, minimizer, repro renderer and tests.
- **Reports/README snapshot numbers**: generator, seed budget, corpus or classifier changes alter counts. Regenerate reports, then update snapshot numbers in `README.md`, `docs/methodology.md` (and `CHANGELOG.md` if releasing) from the new `reports/scan.json` summary.
- **Honesty rules**: the corpus is authored (not sampled from real applications); HumemDB #243 is a reproduction of a public maintainer-authored report with independently written trigger SQL; no real public schema scan was performed in v0.1.0; no maintainer contact or upstream issue/PR filing. Never claim new disclosures or unverified novelty. Keep `sqlite-fts5-check`, `sqlite-utils`, SQLite docs and HumemDB citations intact.
- **No third-party code without license**: do not copy code from HumemDB or sqlite-fts5-check; keep the independent implementations.

## Adding or changing a defect

1. Add trigger SQL and a `_DefectSpec` in `corpus._specs()` with a unique id, family, category, description, and attribution if derived from a public report. Controls are generated automatically from `hardened_triggers(family)`.
2. Keep the id stable: repro filenames, tests and `results` keys derive from it.
3. Use an existing category from `docs/methodology.md` §6 when possible; if adding one, update the taxonomy section and README table.
4. Run `uv run pytest -q` — the parameterized live tests pick up new ids automatically.
5. Run `uv run python experiments/run_scan.py`, update snapshot numbers in README/methodology, then `--check`, `ruff check .`, full `pytest`.

## Releasing

- Bump version in `pyproject.toml` and `src/triggertrail/__init__.py`, add a `CHANGELOG.md` entry, regenerate reports, `uv lock` if deps changed, `uv build`, tag `vX.Y.Z`, push, create a GitHub release with notes, and wait for CI (offline + live jobs) to pass.
