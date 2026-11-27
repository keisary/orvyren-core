# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Everything below was read out of the files cited rather than inferred. Where something could
not be verified, it says so.

Subject: **ORVYREN-Core** — a decision engine with a verifiable audit trail, built for the
2026 Shenzhen International FinTech Competition (International Track, topic F — Agent Wallet
/ Autonomous On-chain Wallet). Prose docs are in French; code identifiers and docstrings are
mixed FR/EN.

Repository state this was verified against: branch `master`, commit `950dc11`, clean
worktree.

**There are no Cursor rules (`.cursorrules`, `.cursor/rules/`) and no Copilot instructions
(`.github/copilot-instructions.md`) in this repository** — verified absent. There is also no
linter or formatter configured: no `pyproject.toml`, `setup.cfg`, `.flake8`, `.pylintrc`,
`mypy.ini`, `ruff.toml`, `tox.ini`, `pytest.ini` or `.pre-commit-config.yaml`, and no lint
tool is referenced in CI. Style is enforced by review only; match the surrounding file.

---

## 1. Stack

| Aspect | Reality | Evidence |
|---|---|---|
| Language | Python 3. Stdlib only for the core. | `src/orvyren/**` imports are stdlib; `requirements.txt` |
| Runtime used to verify | CPython 3.14.7 (this machine). CI pins 3.11. | `.github/workflows/tests.yml:13` |
| The one third-party dep | `eth-account==0.14.0`, used only by the testnet demo kit. | `requirements.txt`; `LICENSES.md:16` |
| Packaging | **No** `pyproject.toml`, `setup.py`, `setup.cfg`, or `conftest.py`. Not installable as a package. | verified absent at repo root |
| Import bootstrap | Every entry point / test inserts `src/` on `sys.path` itself. | `run_quality.py:31`, `run_decision.py:27`, `run_audit.py:27`, `tests/test_decision.py:25` |
| Tests | `unittest` is the CI runner. `pytest` is declared in **no** manifest and is absent from the default interpreter; a gitignored local `.venv` (28 MB, untracked) happens to provide pytest 9.1.1. | `.github/workflows/tests.yml:19`; `requirements.txt`; both runners exercised |
| Storage | SQLite only (`sqlite3`). Postgres is design intent, not code. | `src/orvyren/graph/store.py:16,35` |
| Web | `http.server` from stdlib, read-only dossier server. | `src/orvyren/ui/server.py:26` |
| Not a dependency | `matplotlib` — required by the two figure scripts, declared nowhere, and not installed. | `figure_divergence.py:18`, `figure_cycle_complet.py:13` |

Dependency direction the code actually follows: `quality` (imports nothing local) →
`graph` → `decision`/`policy` → `execution` → `audit`. `src/orvyren/execution/chain.py` is the only
outbound network path in the core, and it is read-only by construction (`src/orvyren/execution/chain.py:5-8`
declares that no signing/broadcast method exists).

`ARCHITECTURE_V1.md` describes a broader target (`connectors/`, `branches/`, `research/`,
FastAPI, Postgres, `python -m orvyren.decide`). **None of those exist in the tree.** Treat
that document as design intent, not as a map of the code.

### Architecture at a glance

```
corpus/usdc_observations.csv   (520 archived rows, digest pinned in the decision output)
        |
   quality  ──►  evidence/graph.sqlite      append-only; triggers refuse UPDATE/DELETE
        |
   decision ──►  H1 / H2 / H3 verdicts ──► ACTION_RECOMMENDED | NO_ACTION | INCONCLUSIVE
        |            (pre-registered thresholds; a missing series forces INCONCLUSIVE)
   policy   ──►  ALLOW | DENY | REQUIRE_APPROVAL     deterministic, no LLM, structural fields only
        |
   execution ─►  unsigned instruction + read-only receipt verification (never signs)
        |
   audit    ──►  dossier .md/.html with a recomputable SHA-256 self-hash
```

The load-bearing idea, and the reason the module boundaries are strict: **the agent never
holds a key, and no number comes from a model.** Deterministic functions compute, verify and
refuse; anything else only structures or explains. The system is authorised by **two
independent locks** — the off-chain policy engine (`src/orvyren/policy/`) and an on-chain
Zodiac Roles permission on a Safe (`scripts/demo/`) — so a bug in one does not by itself
permit a transfer. Evidence is append-only and content-addressed
(`src/orvyren/graph/store.py`), so a third party can recompute every figure back to a corpus
row.

Two structural facts that are only visible by tracing imports across several files:

- **The bitemporal relation layer is not wired into the pipeline.**
  `src/orvyren/graph/catalog.py`, `src/orvyren/graph/record.py` and
  `src/orvyren/graph/temporal.py` are imported only by tests and by each other; `GraphStore`
  persists the 4-field `Relation`, not the 17-field `RelationRecord`. So the 34-kind
  catalogue and INV-PIT guard no runtime decision. See `docs/RISKS_XANA.md` R1/R2.
- **There are two independent corpus loaders** with opposite failure semantics
  (`src/orvyren/quality/normalize.py:149` rejects and keeps; the decision side at
  `src/orvyren/decision/scenarios.py:139` raises). Quality's findings do not gate a decision.
  See `docs/RISKS_XANA.md` R5.

---

## 2. Entry points

Run from the repository root. All are stdlib-only and offline unless stated.

| Command | Does | Source |
|---|---|---|
| `python run_pipeline.py` | Orchestrator: quality → decision → policy → audit, as subprocesses. Writes `evidence/pipeline_summary.json`. Non-zero exit if any stage fails; downstream stages are marked `SKIPPED (upstream failure)`. | `run_pipeline.py:40-45,214-227` |
| `python run_pipeline.py --summary` | Summarise existing evidence only; runs nothing. | `run_pipeline.py:195` |
| `python run_pipeline.py --stage <quality\|decision\|policy\|audit>` | Run one stage. | `run_pipeline.py:196` |
| `python run_quality.py` | Validate the corpus, measure hourly coverage, rebuild `evidence/graph.sqlite`, verify provenance. | `run_quality.py:188-328` |
| `python run_decision.py` | Replay the `usdc-2023-03` case → `evidence/decision_usdc-2023-03.json` + `evidence/baseline_report.json`. | `run_decision.py:62-138` |
| `python run_execution_demo.py` | Policy verdicts + unsigned instruction + guard blocks → `evidence/policy_execution_demo.json`. Reads `ORVYREN_TX_HASH` if set to verify a receipt. | `run_execution_demo.py:186-199` |
| `python run_audit.py` | Build `evidence/dossier_usdc-2023-03.{md,html}`. `--generated-at` freezes the timestamp; `--serve` starts the HTTP server. | `run_audit.py:45-134` |
| `python collect_corpus.py --offline` | Replay the archived corpus, no network. Without `--offline` it recollects over the network (~4 min). | `collect_corpus.py:390-433` |
| `python scripts/reconstruct_{rseth,steth,usdc2023}_episode.py --from-cache` | Rebuild episode evidence from `fixtures/`. **Default is network**; `--from-cache` is opt-in. | `scripts/reconstruct_steth_episode.py:441,451-459` |
| `python scripts/verify_frozen.py` | Verify + byte-recompute the `frozen/` package. Offline. Exit 0 = conforming. | `scripts/verify_frozen.py`, verified green |
| `python scripts/demo/demo.py --run A..E --dry-run --session <dir>` | Testnet demo kit, dry-run by default. | `scripts/demo/demo.py:1222` |
| `python make_package.py` | Zip the working tree for review into `dist/`, with a secret deny-list and a re-scan of the finished archive. | `make_package.py:88-134` |

`figure_divergence.py` and `figure_cycle_complet.py` **cannot run here** (`matplotlib`
missing) and write to a `figures/` directory that does not exist in the tree.

---

## 3. Tests

Run everything from the repository root. There is no build step and nothing to install —
the core is stdlib-only.

```bash
python -m unittest discover -s tests -v          # the CI command: all 423
```

Narrow to one file or one test (verified working; `tests/` has no `__init__.py`, so
`unittest` resolves it as a namespace package — both the dotted and the path form work):

```bash
python -m unittest tests.test_policy                          # one file       -> 12 tests
python -m unittest tests/test_policy.py                       # same, path form
python -m unittest tests.test_decision.TestExposure           # one TestCase    ->  3 tests
python -m unittest tests.test_decision.TestExposure.test_demonstration_parameters_are_frozen -v   # one method -> 1 test

python -m unittest discover -s tests -p "test_graph_*.py"     # by file pattern -> 40 tests
python -m unittest discover -s tests -p "test_evaluation_*.py" #               -> 75 tests
python -m unittest discover -s tests -f                       # stop on first failure
```

`python -m unittest tests.<module>` requires the **dotted** form with no `.py`; passing a
path to a single module also works, but a path plus a class does not.

Measured on this machine at commit `950dc11`. Both runners give the same verdict:

```
$ python -m unittest discover -s tests -v
Ran 423 tests in 12.108s
OK (skipped=4)

$ ./.venv/bin/python -m pytest tests/ -q
419 passed, 4 skipped, 223 subtests passed in 68.14s
```

419 + 4 = 423, so the two runners agree. Zero failures, zero errors. The 4 skips are
2 × `eth-account absent` (`tests/test_demo_kit.py:779,793`) and 2 × `ORVYREN_LIVE_RPC`
opt-in (`tests/test_execution.py:394,400`). 18 test files, ~6,000 lines.

**Prefer `unittest`.** It is what CI runs and it needs nothing installed. `pytest` is
declared in no manifest and is absent from the default interpreter — the `pytest` numbers
above come from a gitignored local `.venv` (`pytest 9.1.1`). A clean clone has neither
`pytest` nor `eth-account`, so `README.md:26` and `DEMO_KIT.md:195` cannot be followed
as written.

**The counts asserted in the docs are stale.** `README.md:7,26,52` claim 380 green / 3
skipped; `SECURITY_SELF_ASSESSMENT.md:61` claims 132 / 2; `DEMO_KIT.md:21` claims 380.

---

## 4. Data model

Three layers, deliberately separate. Only the first two are on the live pipeline path.

### 4.1 Corpus (input)

`corpus/usdc_observations.csv` — 6 columns
(`timestamp_utc, venue, metric, value, extra, retrieved_at`), **520 rows**, main window
2023-03-09→03-15 plus control window 2023-02-15→02-18. Archived and window-bounded; the
collector refuses to write rows outside declared windows (`collect_corpus.py:129-156`).
Its SHA-256 is recorded in the decision output and reproduced exactly by
`src/orvyren/decision/scenarios.py:176-190` (LF-normalised).

### 4.2 Evidence graph (`src/orvyren/graph/`)

Frozen dataclasses (`src/orvyren/graph/models.py`) with canonical-JSON SHA-256 fingerprints truncated to 16
hex chars (`src/orvyren/graph/models.py:52,74-83`):

- `Source`, `Observation` (re-exported from `quality.normalize`), `Claim`, `Relation`
  (4 fields: `id, src, dst, kind` — `src/orvyren/graph/models.py:149-156`), `Hypothesis`, `DecisionNode`.
- `GraphStore` (`src/orvyren/graph/store.py`) — SQLite, **append-only enforced by triggers**, not by
  convention: `BEFORE UPDATE`/`BEFORE DELETE` on all 6 tables call `RAISE(ABORT, ...)`
  (`src/orvyren/graph/store.py:130-135`). Logical id = content fingerprint for observations
  (`src/orvyren/graph/store.py:228`). Reads return the highest revision (`src/orvyren/graph/store.py:188-191`).
  `schema_version = 1`; `graph_version = "orvyren-graph-v1"` (`src/orvyren/graph/store.py:35-36`).
- `provenance.verify_chain` resolves every claim ref to an existing observation **and**
  to that observation's source (`src/orvyren/graph/provenance.py:45-72`).
- `snapshot_hash` drops `row_id` and `inserted_at` so the digest depends only on content
  (`src/orvyren/graph/provenance.py:27,30-42`).

### 4.3 Bitemporal relation layer — **not wired into the pipeline**

`src/orvyren/graph/catalog.py` (34 relation kinds in 4 families: 8/15/3/8), `src/orvyren/graph/record.py`
(17-field `RelationRecord` + `validate_relation_record` returning stable `E_*` codes), and
`src/orvyren/graph/temporal.py` (`world_at` / `known_at` / `pit_at`) are imported **only by tests and
by each other**. `GraphStore` has no table for `RelationRecord` and never calls the
validator. So INV-PIT (`src/orvyren/graph/temporal.py:80-89`) is a property of a library that nothing on the
decision path uses. See `docs/RISKS_XANA.md` R1/R2.

### 4.4 Decision artefacts (`evidence/`)

`decision_<case>.json` → `{case, window, inputs_summary, hypothesis_verdicts, decision,
calibration}` (`src/orvyren/decision/engine.py:343-350`). `calibration` is `None` in v1. Every rationale number
carries an `evidence_refs` entry of `{timestamp_utc, venue, value}`
(`src/orvyren/decision/scenarios.py:118-124`), de-duplicated at `src/orvyren/decision/engine.py:75-83`.

---

## 5. Invariants

These are the load-bearing rules. Each is checked either by code or by a named test.

1. **No claim without a traceable parent.** `store.insert_claim` raises `ValueError` when
   `claim.refs` is empty (`src/orvyren/graph/store.py:271-272`).
2. **No number without provenance.** Every figure in the decision rationale carries an
   `evidence_refs` entry pointing at a corpus row; `provenance.verify_all` re-resolves the
   chains (`src/orvyren/graph/provenance.py:75-91`). 4/4 claims verified in the recorded run.
3. **Append-only history.** SQLite triggers refuse `UPDATE`/`DELETE` (`src/orvyren/graph/store.py:130-135`).
4. **INCONCLUSIVE beats action.** Rule 4 fires before rules 1–3: any missing required
   series → `INCONCLUSIVE`, `action = null`. The engine never acts on incomplete evidence
   (`src/orvyren/decision/engine.py:210-223`).
5. **The agent never holds a key.** No signing or broadcast code exists in the core;
   `src/orvyren/execution/guard.py:5-8` states it, and `src/orvyren/execution/chain.py` exposes only `eth_chainId`,
   `eth_blockNumber`, `eth_getTransactionReceipt`, `eth_call` (`src/orvyren/execution/chain.py:103-171`).
6. **Nothing executes without an explicit `ALLOW`.** `guard.assert_allowed` raises
   `PolicyViolationError` for any other verdict (`src/orvyren/execution/guard.py:227-233`).
7. **Policy is deterministic and outside any LLM.** `policy.evaluate` reads structured
   `Intent` fields only; `justification` text is never parsed (`src/orvyren/policy/__init__.py:86-167`;
   attack #7 in `tests/test_policy.py`).
8. **Non-finite amounts are refused, not compared.** `float('nan') > 100` and `<= 100` are
   both False, so NaN would silently pass a cap check; `_finite_number` rejects it first
   (`src/orvyren/policy/__init__.py:75-83,122-130`, regression F07).
9. **Secrets are never read or printed.** Sensitive env vars are detected by *name* only
   (`src/orvyren/execution/guard.py:38-46,107-110`); `mask_rpc_url` is deny-by-default on path segments
   (`src/orvyren/execution/guard.py:95-104`); `ExecutionConfig.__repr__` is `safe_dict` (`src/orvyren/execution/guard.py:216-217`).
10. **Freeze before evaluation.** Any forecast/outcome/EVAL write requires a present,
    matching `frozen/G1..G6.sha256`; a mismatch raises `FreezeGateError`
    (`src/orvyren/evaluation/windows.py:321-348`, `src/orvyren/evaluation/forecasts.py:224-225`).
11. **Two distinct clocks.** `valid_from`/`valid_to` = world time; `revision`/`inserted_at`/
    `superseded_by` = system time; `epistemic_status` / `lifecycle` / `validation_status`
    are never conflated (`src/orvyren/graph/record.py:8-11,110-119`).
12. **Testnet only.** Chain pinned to Base Sepolia 84532 (`src/orvyren/policy/__init__.py:28`);
    `ORVYREN_ALLOW_MAINNET=1` makes `--execute` refuse to start
    (`scripts/demo/demo.py:184-187`).

---

## 6. Conventions that will bite you

- **`sys.path` is the import mechanism.** Adding a package under `src/orvyren/` needs no
  registration, but running a core module as a bare script fails unless it bootstraps
  `src/` itself.
- **`evidence/` is both output and committed fixture.** `run_pipeline.py` overwrites it in
  place, and several tests read the committed files. Do not run the pipeline to "check"
  something on a tree you care about — copy the repo first.
- **Only 2 of the 6 evidence artefacts are byte-reproducible.** `decision_*.json` and
  `evidence/baseline_report.json` are. `evidence/quality_report.json`, `evidence/policy_execution_demo.json` and both
  dossiers embed a wall-clock `generated_at` and change on every run
  (`run_quality.py:190`, `run_execution_demo.py:136`, `src/orvyren/audit/dossier.py:172-173,763`).
- **`run_pipeline.py` never passes `--generated-at`** to `run_audit.py`, so a pipeline run
  cannot reproduce a byte-identical dossier even though `run_audit.py:74-79` supports it.
- **Two independent corpus loaders exist.** `src/orvyren/quality/normalize.py:149` rejects bad rows and
  keeps flagged ones; `src/orvyren/decision/scenarios.py:139` raises on malformed input. The decision
  path never calls the quality loader, so quality findings do not gate a decision.
- **Changes to `evaluation/{loss,comparators,windows,calibration,forecasts,outcomes}.py`
  invalidate `frozen/`** and require `python scripts/freeze_sprint0.py`. `scripts/verify_frozen.py`
  will tell you (it compares code hashes).
- **`FREEZE_V1.md` no longer exists** (deleted in commit `75f5e4a`), but ~10 code files and
  `SECURITY_SELF_ASSESSMENT.md` still cite it. The authority now is `FREEZE_V2.md:3`, which
  states it supersedes V1.
- Zero `TODO`/`FIXME`/`HACK`, zero bare `except:`, zero `eval`/`exec`/`pickle`/`shell=True`
  anywhere in the tree (verified by grep). Broad `except Exception` is used deliberately in
  the reconstruct/preflight scripts to *record* a failure rather than swallow it.

---

## 7. Where to read next

- `docs/UNDERSTANDING_XANA.md` — architecture, bitemporal model, pipeline, guards, tests.
- `docs/RISKS_XANA.md` — concrete risks, each tied to a file and line.
- `ARCHITECTURE_V1.md` — target design (larger than what exists).
- `FREEZE_V2.md` — the frozen decision registry; the authority over other docs.
- `SECURITY_SELF_ASSESSMENT.md` — permission tiers T0–T4 and risk register R1–R12.
- `docs/decisions/ADR-0001-gel-g1-g6-v1.md` — the evaluation freeze.
