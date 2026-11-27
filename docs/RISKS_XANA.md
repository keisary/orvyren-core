# Risks in ORVYREN-Core (`RISKS_XANA.md`)

Concrete, verified risks. Each entry names the file and line, what actually happens, how I
established it, and what it costs. Nothing here is a stylistic preference — every item is a
divergence between what the repository claims (in a docstring, a document, or a test) and
what the code does, or a mechanism that fails under a stated condition.

**Verified state:** branch `master`, commit `950dc11`, clean worktree, CPython 3.14.7.
Test suite: **423 tests, 4 skipped, 0 failures**.

**Fixes landed on `xana/r1-r2-graph-write-path`** (27/11/2026) — suite after the
change: **441 tests, 4 skipped, 0 failures**:

| Item | What changed | Evidence |
|---|---|---|
| **R1** | The catalogue is enforced at insert time: `GraphStore.insert_relation` refuses an unknown `kind`; the new `relation_records` table stores the validated 17-field record (`insert_relation_record`); `run_quality.py` now writes its four relations through the validator. `graph.catalog`, `graph.record` and `graph.temporal` are in the import closure of the decision stage. | `tests/test_write_path.py` (catalogue, record round-trip, non-conforming record writes nothing, import closure) |
| **R2** | The decision engine now consults INV-PIT: `graph.temporal.pit_violations` audits every input row against the decision instant, the audit is recorded as `"pit"` in the decision record, and `run_decision.py --strict-pit` refuses a run on look-ahead data. The graph also holds records with a real `inserted_at`, so `pit_at` can be fed from the store. | `tests/test_write_path.py` (audit, strict refusal, `pit_at` over stored records) |
| **R6 (partly)** | Source, claim, hypothesis and relation `inserted_at` can be pinned; the snapshot hash of `evidence/graph.sqlite` is now identical across two runs on the same corpus (it previously drifted with the wall clock). | `tests/test_write_path.py::TestGraphBuildIsReproducible`; two consecutive `run_pipeline.py` runs |
| **R7** | Captured stage output is repo-relativised before it reaches `evidence/pipeline_summary.json`; the committed summary no longer contains any absolute path. | `tests/test_write_path.py::TestCapturedOutputLeaksNoAbsolutePath` |
| **R8** | Test counts restated (441 / 4 skipped; demo kit alone 85) and the `pytest` invocation replaced by the zero-install `unittest` one that CI uses. | `README.md`, `SECURITY_SELF_ASSESSMENT.md`, `DEMO_KIT.md` |

**R3 is not fixed** — it changes a headline verdict (H2 `SUPPORTED` →
`INCONCLUSIVE`) and that is the team's call, not a merge. See the branch
`xana/r3-relative-pair` note at the end of this document.

Severity is my judgement of *consequence*, not of how hard the item is to fix. Several
MEDIUM items are one-line fixes; they rank where they do because of what a reader would
otherwise believe.

---

## Summary

| ID | Severity | Risk | Anchor |
|---|---|---|---|
| R1 | **HIGH** | The catalogue, 17-field validator and bitemporal layer are unreachable from the pipeline | `src/orvyren/graph/store.py:90-98` |
| R2 | **HIGH** | INV-PIT guards no runtime decision | `src/orvyren/graph/temporal.py:80-89` |
| R3 | **HIGH** | A *relative* USDC/USDT price is scored as an *absolute* peg deviation | `src/orvyren/decision/scenarios.py:70` |
| R4 | MEDIUM | The "only the signer imports third-party libs" guard is bypassed by `from … import …` | `tests/test_demo_kit.py:958-960` |
| R5 | MEDIUM | Two corpus loaders with opposite failure semantics; the quality gate does not gate the decision | `src/orvyren/quality/normalize.py:149` vs `src/orvyren/decision/scenarios.py:139` |
| R6 | MEDIUM | Only 2 of 6 evidence artefacts are byte-reproducible, and the pipeline cannot reproduce a dossier at all | `run_quality.py:190,246` |
| R7 | MEDIUM | A committed artefact embeds an absolute developer path and username | `evidence/pipeline_summary.json:131,141-143` |
| R8 | MEDIUM | Documentation asserts wrong test counts, and a runner that exists only inside a gitignored `.venv` | `README.md:7,26` |
| R9 | LOW | Dangling references to deleted/missing documents | `make_package.py:101` |
| R10 | LOW | `figures/` is documented but absent; its scripts need an undeclared dependency | `figure_divergence.py:18` |
| R11 | LOW | Three assertions cannot fail | `tests/test_decision.py:232` |
| R12 | LOW | One evidence writer is non-atomic | `scripts/reconstruct_usdc2023_episode.py:1073` |
| R13 | LOW | One demo script has no dry-run mode and always submits a real transaction | `scripts/demo/dao_assign_roles.py:52` |
| R14 | LOW | A masking helper would print Safe-owner private keys if it were ever called | `scripts/demo/common.py:508-519` |
| R15 | LOW | Private `eth-account` APIs are used and cannot be exercised here | `scripts/demo/setup_chain.py:332,340,1277` |
| R16 | LOW | An artefact-write failure during teardown is swallowed | `scripts/demo/setup_chain.py:1321-1324` |
| R17 | LOW | An internal count contradicts itself (9 vs 8 forecasts) | `frozen/README.md:35` |
| R18 | INFO | `ARCHITECTURE_V1.md` describes modules and dependencies that do not exist | `ARCHITECTURE_V1.md:22-33,81` |
| R19 | LOW | A missing field raises `TypeError` where the CLI only catches `ValueError` | `scripts/demo/verify_receipt.py:100,313` |
| R20 | INFO | Dead function in the preflight checker | `scripts/demo/preflight.py:79-86` |

---

## HIGH

### R1 — The bitemporal layer, the catalogue and the 17-field validator are unreachable from the pipeline

**Anchor:** `src/orvyren/graph/store.py:90-98`; `src/orvyren/graph/models.py:149-156`;
`src/orvyren/graph/record.py:85`

`GraphStore` creates its relation table with five content columns:

```sql
CREATE TABLE IF NOT EXISTS relations (
    row_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    relation_id TEXT NOT NULL,
    revision    INTEGER NOT NULL,
    src         TEXT NOT NULL,
    dst         TEXT NOT NULL,
    kind        TEXT NOT NULL,
    inserted_at TEXT NOT NULL
);
```

That is the **4-field** `Relation` dataclass (`src/orvyren/graph/models.py:149-156`: `id, src, dst, kind`).
It does not match the **17-field** `RelationRecord` (`src/orvyren/graph/record.py:84-133`). There is no table
for `RelationRecord`, and `validate_relation_record` (`src/orvyren/graph/record.py:190`) is never called from
`src/orvyren/graph/store.py`, from any of the five root entry points, or from any stage of `run_pipeline.py`.

Import tracing is unambiguous — the three modules are referenced only by tests and by each
other:

- `src/orvyren/graph/catalog.py` → imported by `src/orvyren/graph/record.py`, `tests/test_graph_catalog.py`,
  `tests/test_graph_relations.py`
- `src/orvyren/graph/record.py` → imported by `src/orvyren/graph/temporal.py`, `tests/test_graph_relations.py`
- `src/orvyren/graph/temporal.py` → imported by `tests/test_graph_pit.py` only

**Reproduced by execution** (clean interpreter, no poisoning, `sys.path` = `src/`): after
running `run_quality.main()` and `run_decision.main()` in-process on the real corpus, the
only `orvyren.*` modules loaded are `decision.{baseline,engine,exposure,scenarios}`,
`graph.{models,provenance,store}`, `quality.{checks,normalize}` and their three package
`__init__`s — **`graph.catalog`, `graph.record` and `graph.temporal` are never imported at
all**, and neither is any pipeline stage's transitive closure (static closure from the nine
entry-point scripts: 19 modules, none of the three). Separately, with
`validate_relation_record` and `record_as_dict` replaced by raising stubs *before* the
stages were imported (so a `from … import …` binding would also have been intercepted), both
stages ran to completion — exit 0, 48 KB decision JSON, 213 KB SQLite — and **no stub ever
fired**.

`src/orvyren/graph/__init__.py` is a bare docstring, so the package re-exports nothing. The
`decision_nodes` table is likewise written by no stage (measured: 0 rows in
`evidence/graph.sqlite`), even though `DecisionNode` and its insert path exist
(`src/orvyren/graph/models.py:170-177`, `src/orvyren/graph/store.py:308-317`).

**Why it matters.** `FREEZE_V2.md:22` freezes the catalogue and the 17-field record as
delivered work ("Catalogue 34 relations / 4 familles + record 17 champs, enum
machine-vérifiable + tests de conformité. **GELÉ**"), and `tests/test_graph_relations.py`
exercises all 34 kinds against the validator. A reader is entitled to conclude that
relations flowing through the system are catalogue-checked. They are not: the **four**
relations the pipeline writes (`run_quality.py:224-240`, one `supports` edge per claim —
confirmed by `SELECT COUNT(*) FROM relations` → 4) carry only `id, src, dst, kind`, which is
why `run_quality.py:226-230` hand-builds them with `models.fingerprint` rather than going
through the validator.

**Concrete failure it enables.** Nothing prevents a relation with an unknown `kind`, a
disallowed endpoint kind, a `CORRELATES_WITH` claiming causality, or a quantity payload
without a unit or date from being persisted, because the code that would reject each of
those (`src/orvyren/graph/record.py:202-268`) is not on the write path.

**What would fix it:** either persist `RelationRecord` (add the table and call
`validate_relation_record` in `insert_relation`), or state in `FREEZE_V2.md` and the
catalogue docstring that the 34-kind catalogue governs a layer that is specified but not yet
in production use.

---

### R2 — INV-PIT guards no runtime decision

**Anchor:** `src/orvyren/graph/temporal.py:80-89`

`pit_at` is documented as "the intersection used by the decision engine"
(`src/orvyren/graph/temporal.py:10-13`). It is not used by the decision engine. The only importer is
`tests/test_graph_pit.py:23`.

The four-stage pipeline reads the corpus directly: `run_decision.py:84` calls
`engine.run_case`, which calls `scenarios.load_observations(csv_path)` on the **whole CSV**
and filters by the window bounds (`src/orvyren/decision/scenarios.py:139-173`, `src/orvyren/decision/engine.py:324-328`). It consults
no `inserted_at`, no `revision`, and no validity interval. The reproducibility that the
pipeline actually gets comes from `corpus_sha256` (`src/orvyren/decision/scenarios.py:176-190`) — a good
mechanism, but a *file-identity* guarantee, not a point-in-time one.

**Reproduced by execution.** Three checks, all on the real corpus:

1. Searching the decision layer source for `inserted_at`, `revision`, `superseded_by`,
   `valid_from`, `valid_to` and `pit_at` returns **no occurrence of any of the six**; the
   loader's required column set is exactly `{timestamp_utc, venue, metric, value, extra,
   retrieved_at}`.
2. `src/orvyren/graph/temporal.py` is **not imported** by a real quality+decision run (see
   R1's reproduction) — so its query modes cannot be reached, let alone consulted.
3. `pit_at`, `world_at` and `known_at` were replaced with raising stubs before the stages
   were imported; both stages completed with **no stub firing**.

**Why it matters.** The README's non-negotiable #2 is "Point-in-time: une analyse
historique n'utilise que ce qui était disponible à l'instant simulé" (`README.md:69`), and
`SECURITY_SELF_ASSESSMENT.md:14-15` asserts the archive is window-bounded and hashed. Both
are true as stated, but neither is INV-PIT as `src/orvyren/graph/temporal.py` defines it. The distinction is
not pedantic: the corpus was *collected on 2026-10-14* (`corpus/README.md:4`) for an episode
dated 2023-03. Every row's `retrieved_at` is 2026. A decision replayed "as of 2023-03-11"
is therefore reading data whose system time is three years later — exactly the situation
`pit_at` exists to make visible, and exactly the one nothing on the decision path checks.

**What would fix it:** route the decision input through `pit_at` over a store populated with
`inserted_at`, or state plainly that PIT discipline is currently a corpus-level property
(fixed file, fixed digest) rather than a query-level one.

---

### R3 — A relative price pair is scored as an absolute peg deviation

**Anchor:** `src/orvyren/decision/scenarios.py:70` (and `:305`), with
`src/orvyren/quality/normalize.py:57`

```python
# decision/scenarios.py:70
PRICE_METRICS = ("price_usd", "close_usd", "close_usdcusdt")
```

Binance's series is a **USDC/USDT** close — a ratio between two stablecoins. The quality
layer knows this and declares it as a separate unit:

```python
# quality/normalize.py:54-59
METRIC_UNITS = {
    "price_usd": "usd",
    "close_usd": "usd",
    "close_usdcusdt": "usdc_per_usdt",   # Binance pair: a relative price
    ...
}
```

The decision layer discards that distinction. `_price_series` (`src/orvyren/decision/scenarios.py:303-307`)
selects every metric in `PRICE_METRICS`, and `deviation_pct` then measures distance below an
**absolute** reference:

```python
# decision/scenarios.py:84-86
def deviation_pct(value):
    """Distance below peg of a USD price, in percent (positive means below 1.00)."""
    return (PEG_REFERENCE - value) / PEG_REFERENCE * 100.0   # PEG_REFERENCE = 1.0
```

`binance` is one of the two `INDEPENDENT_VENUES` (`src/orvyren/decision/scenarios.py:68`), so its USDC/USDT ratio
feeds H1, H2 and H3 as if it were an independent USD price of the asset.

**Why the corpus itself warns about this.** `corpus/README.md:26` states the rule: "Un prix
d'agrégateur et un prix d'exchange ne sont pas deux preuves indépendantes par construction ;
la comparaison … est conservée pour mesurer les écarts **entre venues**." `src/orvyren/quality/normalize.py:74`
and `run_quality.py:55-57` repeat it for the same metric ("measures the price against another
stablecoin, i.e. a relative dislocation, not an absolute one"). In March 2023 USDT itself
traded off its peg, so a USDC/USDT ratio near 1.00 is consistent with USDC being *broken* or
with USDT being broken — the metric cannot separate the two, which is precisely the
attribution H2 claims to make ("broad stress on asset **or issuer**").

**Why it survives the tests.** `tests/test_decision.py` recomputes the *same* interpretation
independently with `Decimal` — it validates the arithmetic, not the measurement model. And
`deviation_exceeds` scoring 0.99 as *not* an alert (`src/orvyren/decision/scenarios.py:89-98`) is correct
arithmetic on a number whose semantics are the actual problem.

**Impact:** the committed rationale in `evidence/decision_usdc-2023-03.json` reads, verbatim:

> H2 broad stress on asset or issuer: SUPPORTED. 34 simultaneous hourly observation(s) more
> than 1.0% below peg on 2 independent venues (binance, bitstamp) from
> 2023-03-11T14:00:00+00:00 to 2023-03-13T08:00:00+00:00; deepest: bitstamp 0.86267 …
> (13.7330%); binance 0.91280 … (8.7200%); circulating supply moved −7.1722% in 24 h …

so a relative pair is one of the two venues the claim rests on. Whatever the true number is,
this figure does not mean what the rationale says it means.

**Reproduced by execution — and worse than the static reading suggests.** Re-running
`classify_hypotheses` on the real corpus and then on the same corpus with every `binance`
row deleted (83 of 520 rows):

| | full corpus | without `binance` |
|---|---|---|
| H2 verdict | `SUPPORTED` | **`INCONCLUSIVE`** |
| simultaneous alert hours | **34** | **0** |
| `venues_with_alerts` | `['binance','bitstamp']` | `['bitstamp']` |
| `missing_inputs` | none | `['binance hourly price series (independent venue)']` |

Not 17 of 34, or a reduced count — **every one of the 34 simultaneous hours disappears**
without the ratio venue, because "simultaneous" requires ≥ 2 venues and `bitstamp` alone
cannot satisfy it. (Removing `binance` also flips H1 from `REFUTED` to `INCONCLUSIVE`, so
the counterfactual is a whole-decision change, not a local one.) The practical consequence:
the sole evidence distinguishing H2 from H1 on this corpus is a pair of prices of which one
is a ratio between two stablecoins, in a month when both were off peg.

**What would fix it:** either exclude `close_usdcusdt` from the peg-deviation criteria and
document it as a cross-venue dispersion input only (which is how `corpus/README.md:26-27`
already frames it), or convert the ratio against a USDT reference before comparing to 1.00.

---

## MEDIUM

### R4 — The third-party import boundary is bypassed by `from … import …`

**Anchor:** `tests/test_demo_kit.py:958-960`; violated at
`scripts/demo/setup_chain.py:329,476,724,1255,1275`

The guard:

```python
# tests/test_demo_kit.py:950-960
NON_STDLIB = ("eth_account", "eth_keys", "web3", ...)
for name in sorted(os.listdir(DEMO_DIR)):
    if not name.endswith(".py") or name == "signer.py":
        continue
    source = open(...).read()
    for module in self.NON_STDLIB:
        self.assertNotIn("import {}".format(module), source, ...)
```

`assertNotIn("import eth_account", source)` matches only the **plain** import form. The kit
actually uses the `from` form:

```
scripts/demo/setup_chain.py:329:  from eth_account import Account  # import local : inutile en lecture seule
scripts/demo/setup_chain.py:476:  from eth_account import Account
scripts/demo/setup_chain.py:724:  from eth_account import Account
scripts/demo/setup_chain.py:725:  from eth_utils import to_checksum_address
scripts/demo/setup_chain.py:1275: from eth_account import Account
```

I reproduced the guard's exact logic over `scripts/demo/*.py`: it reports **no violation**
and passes. `"import eth_account" in "from eth_account import Account"` is `False`.

Verified by execution, three ways:

```
$ python -m unittest tests.test_demo_kit.TestKitConstraints.test_only_signer_may_import_external_libraries -v
Ran 1 test in 0.003s
OK
```

1. The **real test passes** on the current tree.
2. Running the assertion *as written* over `scripts/demo/*.py` finds **no violation**; running
   a corrected form — `re.search(r"^\s*(?:from|import)\s+eth_account\b", src, re.M)` — finds
   exactly one (`scripts/demo/setup_chain.py`). The blind spot is therefore the *sole* reason
   the test is green, not a coincidence of file contents.
3. `grep -nE "^[[:space:]]*from (eth_account|eth_utils) import" scripts/demo/setup_chain.py`
   returns exactly the five sites cited above, confirming the line numbers.

The claim it fails to protect appears twice:
`scripts/demo/__init__.py:14` ("la seule dépendance externe est `scripts/demo/signer.py`
(`eth-account`, isolé, jamais … [importé ailleurs])") and `scripts/demo/signer.py:6`
("Aucun autre module du kit ne l'importe").

**Why it matters.** This invariant is what lets `LICENSES.md:16` describe `eth-account` as
confined to "un service signataire isolé", and what lets `SECURITY_SELF_ASSESSMENT.md:42`
claim "Python standard library only (no runtime dependencies)" under R10
supply-chain risk. `scripts/demo/setup_chain.py` reads Safe-owner private keys directly
(`scripts/demo/setup_chain.py:444-458`) and signs with `Account._sign_hash` — it is the *most*
security-sensitive script in the kit, and it is the one outside the boundary the docs
describe.

**What would fix it:** match on a regex covering both forms, e.g.
`re.search(r"^\s*(?:from|import)\s+({})\b".format("|".join(NON_STDLIB)), source, re.M)`, then
either move the signing helpers into `scripts/demo/signer.py` or update the two docstrings and
`LICENSES.md` to name `scripts/demo/setup_chain.py` as a second consumer.

---

### R5 — Two corpus loaders with opposite failure semantics; the quality gate does not gate the decision

**Anchor:** `src/orvyren/quality/normalize.py:149` vs `src/orvyren/decision/scenarios.py:139`

Two functions share a name and a purpose and disagree about what a bad row means:

| | `quality/normalize.load_observations` | `decision/scenarios.load_observations` |
|---|---|---|
| Bad numeric `value` | `REJECTED`, row dropped, reported | `ValueError` raised (`src/orvyren/decision/scenarios.py:158`) |
| Unknown metric | `REJECTED` (`src/orvyren/quality/normalize.py:192-195`) | silently kept, metric unknown |
| Naive timestamp | read as UTC (`src/orvyren/quality/normalize.py:136-137`) | **`ValueError`** — "timestamp is not timezone-aware" (`src/orvyren/decision/scenarios.py:160`) |
| Out-of-band price | `FLAG_PRICE_RANGE`, kept | no such check |
| Duplicate key | `FLAG_DUPLICATE`, kept | no such check |
| Missing column | caught per row | whole-file check first (`src/orvyren/decision/scenarios.py:150-152`) |

`run_decision.py` imports the second (`run_decision.py:29-30`); `run_quality.py` imports the
first (`run_quality.py:37`). They are not the same reader applied twice — they are two
independent parsers of the same file with **incompatible** policies.

**Why it matters.** The stage ordering in `run_pipeline.py:40-45` (quality → decision)
suggests quality vets the data the decision then consumes. It does not. The decision
re-reads the raw CSV; quality's rejections, flags and coverage measurements have no
influence on it. Concretely: a corpus that the quality stage *flags* (a price outside
[0.50, 1.50], a conflicting duplicate) will still be fully scored by the decision engine,
and a corpus the quality stage accepts may make the decision stage raise, because their
acceptance rules differ.

**Reproduced by execution.** Five single-row corpora, each fed to **both** loaders:

| crafted input | `src/orvyren/quality/normalize.py:149` | `src/orvyren/decision/scenarios.py:139` |
|---|---|---|
| non-numeric `value` | `REJECTED: non_numeric_value` (kept 0) | **raises `ValueError`** |
| unknown metric | `REJECTED: unknown_metric_unit` (kept 0) | **kept, scored silently** |
| naive timestamp `2023-03-09T00:00:00` | accepted, read as UTC | **raises `ValueError`** |
| price `0.10` | `FLAG_PRICE_RANGE`, kept | kept, **no check** |
| duplicate `(venue, metric, ts)` | `FLAG_DUPLICATE`, kept | kept, **no check** |

The divergence runs **both ways**, which is what makes it a decoupling rather than a
stricter/looser pair: the quality layer rejects a row the decision layer will happily score
(unknown metric), and it accepts a row that makes the decision layer abort (naive
timestamp). Neither layer's verdict tells you anything about the other's.

Confirmed by import: the decision stage contains **no reference to `quality`** —
`grep -n "quality" run_decision.py src/orvyren/decision/*.py` returns nothing, and no module
under `src/orvyren/decision/` reads `evidence/quality_report.json` (only
`src/orvyren/audit/dossier.py:50` names it, as an optional file to hash and render).

**What would fix it:** have `decision` consume `quality.normalize`'s output (including the
report), or have `run_decision.py` refuse to run when `evidence/quality_report.json`'s corpus digest
does not match the file it is about to read.

---

### R6 — Only 2 of the 6 evidence artefacts are byte-reproducible, and the pipeline cannot reproduce a dossier

**Anchor:** `run_quality.py:190,246`; `run_execution_demo.py:136`;
`src/orvyren/audit/dossier.py:172-173,763`; `run_pipeline.py:40-45`

I ran the full pipeline in an isolated copy of the repo and diffed the outputs against the
committed artefacts:

| Artefact | Diff vs my run |
|---|---|
| `evidence/decision_usdc-2023-03.json` | **0 lines** — byte-identical |
| `evidence/baseline_report.json` | **0 lines** — byte-identical |
| `evidence/quality_report.json` | 1 line: `generated_at` (`2026-10-14T…` → `2026-10-16T…`) |
| `evidence/policy_execution_demo.json` | 1 line: `generated_at` |
| `evidence/dossier_usdc-2023-03.md` | differs (embeds `Generated (UTC)` + input hashes) |
| `evidence/dossier_usdc-2023-03.html` | differs (same) |

The two wall-clock sites are `run_quality.py:190` (`now_iso = _iso(datetime.now(...))`,
written at `:246`) and `run_execution_demo.py:136`
(`"generated_at": now.isoformat(...)`).

The dossier is *designed* to be reproducible — `run_audit.py:74-79,83-91` implements
`--generated-at`, and `tests/test_integrity_reproducibility.py:161` uses it to pin a build.
But `run_pipeline.py:40-45` invokes `run_audit.py` with **no arguments**, so
`dossier.build` falls back to `_iso_now()` (`src/orvyren/audit/dossier.py:172-173`, consumed at `:763`).
Running the documented orchestrator therefore cannot reproduce a byte-identical dossier, even
though the capability exists one layer down.

**Why it matters.** `README.md:63` says "Les artefacts de décision rejouent **byte-identiques**
; les dossiers se reconstruisent à l'identique avec un self-hash SHA-256 recalculable par
n'importe quel outil." The first clause holds only for the two decision artefacts; the second
holds only if you bypass `run_pipeline.py`. The self-hash mechanism itself is sound — I
recomputed both embedded self-hashes and they match exactly (`73399190…` for the md,
`7a609a14…` for the html) — but a self-hash proves *what was written*, not that a re-run
reproduces it.

**Reproduced by execution, end to end.** `cp -a` the repository to a temp directory, run
`python run_pipeline.py` there (exit 0), then compare all six artefacts against the committed
ones by LF-normalised SHA-256:

```
decision_usdc-2023-03.json      b65c0634be  b65c0634be  IDENTICAL
baseline_report.json            fa68d11f36  fa68d11f36  IDENTICAL
quality_report.json             5478728ceb  979c472275  DIFFERS
policy_execution_demo.json      3712a68321  3507bbf95a  DIFFERS
dossier_usdc-2023-03.md         f043bad856  e47e33faf2  DIFFERS
dossier_usdc-2023-03.html       3787ab6f18  0292a587eb  DIFFERS
```

Exactly **2 of 6 reproduce**. Diffing the two JSON artefacts field by field shows the *only*
differing key is the wall-clock `generated_at` — no computed value changes. The dossiers
differ for the same reason plus the input hashes they embed.

**What would fix it:** make the four non-deterministic artefacts either freeze their
timestamp from an input digest, or take a `--generated-at`/`SOURCE_DATE_EPOCH` value, and
have `run_pipeline.py` pass it through.

---

### R7 — A committed artefact embeds an absolute developer path and username

**Anchor:** `evidence/pipeline_summary.json:131,141-143`

```json
"evidence written: /home/unoriginaldude14/CALLY PARK/Ai/ecole/fintechathon/orvyren-core/evidence/policy_execution_demo.json"
"  decision input: /home/unoriginaldude14/CALLY PARK/Ai/ecole/fintechathon/orvyren-core/evidence/decision_usdc-2023-03.json",
"  markdown      : /home/unoriginaldude14/CALLY PARK/Ai/ecole/fintechathon/orvyren-core/evidence/dossier_usdc-2023-03.md",
"  html          : /home/unoriginaldude14/CALLY PARK/Ai/ecole/fintechathon/orvyren-core/evidence/dossier_usdc-2023-03.html",
```

These are the `stdout_tail`/`stderr_tail` arrays captured by `run_pipeline.run_stage`
(`run_pipeline.py:87-88`) from the policy and audit stages, then persisted verbatim into
`evidence/pipeline_summary.json` — which is a tracked file (`git log --oneline` places it in
`2308ae5`).

**Why it matters.** It leaks a personal username and local directory layout into a shipped
artefact. It also directly contradicts the design intent one layer down: `src/orvyren/audit/dossier.py`
has a dedicated `_display_path` (`src/orvyren/audit/dossier.py:95-110`) whose docstring says an absolute path
"must never leak into a hashed artefact, because it changes with the machine that built it" —
and the dossier honours that (verified: the committed dossier contains no absolute paths).
The dossier is careful; the summary that wraps it is not.

It is not a secret, and the path contains no credential. It is a disclosure and a
portability defect, and it makes `evidence/pipeline_summary.json` non-reproducible on any other
machine for reasons beyond time.

**Reproduced by execution.**

```
$ git ls-files evidence/pipeline_summary.json
evidence/pipeline_summary.json            # tracked, i.e. shipped
$ grep -n unoriginaldude14 evidence/pipeline_summary.json
131:  "evidence written: /home/unoriginaldude14/CALLY PARK/Ai/ecole/fintechathon/orvyren-core/evidence/policy_execution_demo.json"
141:  "  decision input: /home/unoriginaldude14/CALLY PARK/.../evidence/decision_usdc-2023-03.json",
142:  "  markdown      : /home/unoriginaldude14/CALLY PARK/.../evidence/dossier_usdc-2023-03.md",
143:  "  html          : /home/unoriginaldude14/CALLY PARK/.../evidence/dossier_usdc-2023-03.html",
$ grep -c unoriginaldude14 evidence/dossier_usdc-2023-03.md evidence/dossier_usdc-2023-03.html
0
0
```

So the leak is in a **tracked** file, and the artefact built by the layer that has a
dedicated guard against exactly this contains **zero** occurrences. The contrast is the
finding: `src/orvyren/audit/dossier.py` is disciplined, the summary that wraps it is not.

**What would fix it:** apply `_display_path`-style relativisation to captured stage output
before writing the summary — or stop capturing raw stdout tails into a tracked artefact.
Note that `make_package.py`'s secret deny-list (`make_package.py:31-38`) would not catch
this, since it screens file *names*, not file *contents*.

---

### R8 — Documentation asserts test counts that are wrong, and a runner the repo does not declare

**Anchors:** `README.md:7`, `README.md:26`, `README.md:52`,
`SECURITY_SELF_ASSESSMENT.md:61`, `DEMO_KIT.md:21`, `DEMO_KIT.md:195`

| Claim | Site | Measured |
|---|---|---|
| "380 verts, 3 sautés" | `README.md:7` | 423 tests, 4 skipped |
| "380 tests, hors-ligne" | `README.md:52` | 423 tests |
| "132 tests, all green (2 skipped…)" | `SECURITY_SELF_ASSESSMENT.md:61` | 423 tests, 4 skipped |
| "75 tests hors chaîne (suite complète : 380 verts)" | `DEMO_KIT.md:20-21` | suite: 423; `tests/test_demo_kit.py` **alone**: **85** (83 passed + 2 skipped) |
| `python -m pytest tests/ -q  # 380 verts attendus` | `README.md:26` | works **only** with a local `.venv` |
| `python -m pytest tests/test_demo_kit.py -q` | `DEMO_KIT.md:195` | same |

Verified for both runners — they agree:

```
$ python -m unittest discover -s tests -v
Ran 423 tests in 12.108s
OK (skipped=4)

$ ./.venv/bin/python -m pytest tests/ -q
419 passed, 4 skipped, 223 subtests passed in 68.14s
```

**The `pytest` half is subtler than it first looks, and I got it wrong on the first pass.**
`pytest` appears in no manifest (`requirements.txt` declares exactly one package,
`eth-account==0.14.0`), CI uses `unittest` (`.github/workflows/tests.yml:19`), and
`make_package.py:102` correctly says `run_tests: python -m unittest discover -s tests`. My
first reading was that the README's `pytest` command simply fails — `python -m pytest` does
raise `ModuleNotFoundError` on the default interpreter.

But a **28 MB gitignored, untracked `.venv/`** sits in the working tree
(`.gitignore:4`) and it contains `pytest 9.1.1`. So the README command works — for whoever
has that venv, and only for them. It is not part of the repository, so a clean clone gets
neither `pytest` nor `eth-account`, and `README.md:26` is then unfollowable as written. The
same venv lacks `matplotlib` (R10) and `eth-account`, so it does not close every gap either.

**Why it matters.** These are the first commands a newcomer runs. The counts are stale by a
factor of three in `SECURITY_SELF_ASSESSMENT.md:61` — in a document whose stated value is
that "everything claimed here was executed" (`SECURITY_SELF_ASSESSMENT.md:5`) — and the
runner the README names is available only through an artefact deliberately excluded from the
repository.

**Reproduced by execution** — the four commands, run on the current tree:

```
$ python -m unittest discover -s tests            ->  Ran 423 tests ... OK (skipped=4)
$ ./.venv/bin/python -m pytest tests/ -q          ->  419 passed, 4 skipped, 223 subtests passed
$ ./.venv/bin/python -m pytest tests/test_demo_kit.py -q  ->  83 passed, 2 skipped
```

Every count asserted in the docs is therefore wrong: `380` → 423 (suite), `3 sautés` → 4,
`132` → 423, and the demo kit's `75` → 85 for that file alone. Two independent runners agree
on 423, so this is not a runner artifact.

**What would fix it:** restate the counts, point both commands at
`python -m unittest discover -s tests -v` (zero-install, matches CI), and either declare a
dev/test extra or stop documenting a `pytest` invocation the repository cannot guarantee.
Ideally CI asserts the count so it cannot drift again silently.

---

## LOW

### R9 — Dangling references to deleted or missing documents

**Anchors:** `make_package.py:101`; ~15 sites citing `FREEZE_V1.md`

- `make_package.py:101` writes `start_here: docs/REVIEW_KIT.md` into every package's
  `PACKAGE_INFO.txt`. **`docs/REVIEW_KIT.md` does not exist** — and the package built by this
  script is the artefact a competition reviewer is told to open.
- `FREEZE_V1.md` does not exist either. It was deleted in commit `75f5e4a` ("références
  mortes corrigées" — dead references corrected), yet it is still cited in
  `run_decision.py:5,36`, `src/orvyren/decision/engine.py:9,60`, `src/orvyren/decision/scenarios.py:7,37`,
  `src/orvyren/decision/baseline.py:5`, `src/orvyren/decision/exposure.py:13`, `src/orvyren/policy/__init__.py:9`,
  `src/orvyren/execution/guard.py:10`, `src/orvyren/evaluation/comparators.py:16`,
  `src/orvyren/evaluation/windows.py:12`, `src/orvyren/quality/checks.py:12`, and
  `SECURITY_SELF_ASSESSMENT.md:44,48` — and, recursively, into the rendered
  `evidence/dossier_usdc-2023-03.md` (four occurrences).

**Why it matters.** The freeze registry that supersedes it is explicit —
`FREEZE_V2.md:3`: "Ce document remplace `FREEZE_V1.md` (périmé par les corrections
successives)". A reader following the code's own provenance trail to `FREEZE_V1.md` finds
nothing, and the cleanup commit that removed the file did not finish the job. The decisions
cited by *number* (D5, D6, D8, D9) are recoverable from `FREEZE_V2.md`'s E/F sections and
from in-code text, so the loss is navigational rather than substantive.

**What would fix it:** rewrite the citations to `FREEZE_V2.md` equivalents and correct
`make_package.py:101`.

---

### R10 — `figures/` is documented but absent; its scripts need an undeclared dependency

**Anchors:** `README.md:56`; `figure_divergence.py:18,24-25`;
`figure_cycle_complet.py:13,19`

`README.md`'s repository-structure block lists `figures/`. The directory does not exist in
the worktree. Both figure scripts import `matplotlib` (absent, and declared in no manifest)
and write into `figures/`, creating it via `os.makedirs` only if they run:

```
$ python -c "import matplotlib"
ModuleNotFoundError: No module named 'matplotlib'
```

**Why it matters.** It is a small overstatement in the README's map, and it means neither
figure can be regenerated from a clean checkout of this repository. The scripts are not
referenced by the test suite or by CI, so nothing catches it.

**What would fix it:** add `matplotlib` as an optional/dev dependency and commit the two PNGs,
or drop `figures/` from the README structure.

---

### R11 — Three assertions cannot fail

**Anchors:** `tests/test_decision.py:232`; `tests/test_evaluation_loss.py:106`;
`tests/test_evaluation_calibration.py:97`

```python
# tests/test_decision.py:232
self.assertEqual([], decision["missing_inputs"] if expected == ACTION_RECOMMENDED else [])
# both ternary branches are the literal []

# tests/test_evaluation_loss.py:106
self.assertAlmostEqual(20.0 - 10.0, 100.0 * (1.0 - 0.90), places=12)
# pure arithmetic; no production function is called

# tests/test_evaluation_calibration.py:97
self.assertLess(C.mcnemar_exact(5, 1), C.mcnemar_exact(4, 2) + 1.0)  # monotone en déséquilibre
# both operands are p-values in [0,1]; the +1.0 makes it vacuous
```

**Why it matters.** Each one reads as coverage of something real: that a recommended
decision has no missing inputs, that a specific loss bug is pinned, that McNemar is
monotone in imbalance. None of the three can fail. `tests/test_decision.py:232` is the most
misleading, because `missing_inputs` emptiness is exactly the property that would catch a
regression in Rule 4's precedence (`src/orvyren/decision/engine.py:210-223`).

**What would fix it:** drop the ternary and assert the branch actually under test
(`assertEqual([], decision["missing_inputs"])` inside the `ACTION_RECOMMENDED` branch);
compare two calls to the production loss function rather than two literals; and assert a
strict inequality that the function can violate (e.g. construct a case where the p-values
are close enough that a wrong implementation would invert them).

---

### R12 — One evidence writer is non-atomic

**Anchor:** `scripts/reconstruct_usdc2023_episode.py:1071-1076`

```python
if out_path:
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(document, fh, indent=1, sort_keys=False, ensure_ascii=False)
        fh.write("\n")
```

The shared helper exists and is used by the sibling scripts:
`recon_common.dump_json_atomic` (`scripts/recon_common.py:85-95`, tmp file + `os.replace`) is called
at `scripts/reconstruct_steth_episode.py:181,201,471` and
`scripts/reconstruct_rseth_episode.py:229,271,723`. This third script — 1,133 lines, the largest of
the three — does not use it.

**Why it matters.** An interruption (Ctrl-C, OOM, timeout) during the write leaves a
truncated `evidence/episode_usdc_2023-03.json` in place, silently replacing a good artefact.
`tests/test_data_layer.py` would then fail on a shape assertion rather than on the real
cause. The window is small, but the artefact is 126 KB and is read by tests and by the USDC
episode suite.

**What would fix it:** import and call `dump_json_atomic`.

---

### R13 — One demo script has no dry-run mode and always submits a real transaction

**Anchor:** `scripts/demo/dao_assign_roles.py:52`

```
scripts/demo/dao_assign_roles.py:43:  parser.add_argument("--enable", required=True, choices=("true","false"), ...)
scripts/demo/dao_assign_roles.py:52:                            out_dir=args.out_dir, execute=True)
```

`execute=True` is hardcoded; the script exposes no `--dry-run`/`--execute` switch. Every
other script in the kit defaults to dry-run: `scripts/demo/demo.py:1222`
(`MODE_EXECUTE if args.execute else MODE_DRY`), `scripts/demo/setup_chain.py:1195`,
`scripts/demo/preflight.py:891`, `scripts/demo/signer.py:261`.

**Why it matters.** It is the DAO-side kill-switch tool — `DEMO_KIT.md:262,277` invokes it as
`python scripts/demo/dao_assign_roles.py --enable false` — so it is meant to be run by a human
under time pressure, and it cannot be rehearsed. `--enable` is `required=True` with only two
choices, which limits the blast radius to enabling/disabling the `AGENT` role, and the script
does simulate via `eth_call` before submitting. Still, the inconsistency with the rest of the
kit (whose default-safety posture is the point) is a real trap.

**What would fix it:** add the standard `--dry-run`/`--execute` pair defaulting to dry-run.

---

### R14 — A masking helper would print Safe-owner private keys if it were ever called

**Anchor:** `scripts/demo/common.py:508-519`

```python
def safe_env_view(env):
    view = {"secret_env_names_present": list(present_secret_env_names(env))}
    for key in sorted(env):
        if key in ("ORVYREN_PRIVATE_KEY", "ORVYREN_SIGNER_KEY", "ORVYREN_SIGNER_KEYFILE",
                   "ORVYREN_MNEMONIC", "ORVYREN_SEED"):
            view[key] = "<présente — jamais lue ni affichée>" if env[key] else ""
        elif "RPC" in key.upper():
            view[key] = mask_rpc_url(env[key])
        else:
            view[key] = env[key]          # <-- everything else is returned in clear
    return view
```

`scripts/demo/setup_chain.py:444-458` reads `ORVYREN_OWNER1_PRIVATE_KEY`,
`ORVYREN_OWNER2_PRIVATE_KEY` and `ORVYREN_OWNER3_PRIVATE_KEY` from `owners.env`. Those names
are **not** in the masking tuple, and they do not contain `"RPC"`, so they would fall to the
`else` branch and be returned verbatim.

**This is currently latent, not live.** I traced the call sites: `safe_env_view` is reached
only from `scripts/demo/common.py:567` (inside `safe_view`'s own body), and `safe_view` has **no caller**
anywhere under `scripts/`. So nothing leaks today. It is one wiring decision away from
leaking, in a module whose stated purpose (`scripts/demo/common.py:509`) is that values are never shown.

**What would fix it:** invert the default — return a mask for anything not on an explicit
allowlist — and add the `ORVYREN_OWNER*_PRIVATE_KEY` names to the tuple.

---

### R15 — Private `eth-account` APIs are used and cannot be exercised here

**Anchor:** `scripts/demo/setup_chain.py:332,340,1277`

`Account._sign_hash` (`:332`) and `Account._recover_hash` (`:340`, `:1277`) are
underscore-prefixed internals. `eth-account` is absent in this environment, so these paths
skip or are unreachable: `tests/test_demo_kit.py:779,793` skip with `eth-account absent`.

**Why it matters.** Underscore-prefixed APIs carry no compatibility promise, and
`requirements.txt` pins `0.14.0` — the pin protects the current checkout but means any version
bump needs a manual re-verification of these three call sites. The code partly compensates:
`sign_safe_tx_hash` self-verifies through `_recover_hash` and raises on mismatch
(`scripts/demo/setup_chain.py:340-343`), and the EIP-712 hash is cross-checked against on-chain
`Safe.getTransactionHash` before submission (`scripts/demo/setup_chain.py:942-956`) — so a silent
mis-signature is unlikely. But the failure mode of a future version change is an
`AttributeError` at the moment of signing, in the script that handles owner keys.

**What would fix it:** migrate to the public `eth_account.messages.encode_typed_data` /
`Account.sign_message` API. I did not verify which public call replaces each internal one —
that requires the library present.

---

### R16 — An artefact-write failure during teardown is swallowed

**Anchor:** `scripts/demo/setup_chain.py:1321-1324` (and `:1329-1332`)

```python
except SetupError as exc:
    setup.artifacts["error"] = str(exc)
    try:
        setup.write_artifacts()
    except Exception:  # pragma: no cover
        pass
```

Both handlers, on the error path, try to persist partial evidence and then discard any
failure to do so. The comment on the sibling handler (`:1327`, "erreur inattendue : on écrit
quand même les preuves") shows the intent is to maximise evidence retention. When the write
itself fails — the very case where the operator most needs to know — the failure is silent
and the process still returns 2 (or re-raises).

**Why it matters.** It is the only `except Exception: pass` in the tree (I verified zero bare
`except:` and no other `except Exception: pass`), and it sits on the diagnostic path. It is
marked `# pragma: no cover`, so no test exercises it.

**What would fix it:** print the write failure to stderr before continuing.

---

### R17 — An internal count contradicts itself

**Anchor:** `frozen/README.md:35`

```
* **GELÉ** : les six documents, leurs empreintes, les 9 prévisions DEV (hash chaîné) et leurs
  résolutions déterministes ;
```

Measured: `frozen/forecasts_dev.jsonl` holds **8** records, `frozen/outcomes_dev.jsonl` holds
**8**. `scripts/verify_frozen.py` reports "forecasts_dev.jsonl : 8 prévisions, chaîne
vérifiée" and "8/8" links, and `docs/decisions/ADR-0001-gel-g1-g6-v1.md:38` says 8 as well. So the README of
the freeze package is the single outlier.

**Why it matters.** In a package whose entire purpose is that numbers are exact and
checkable, the index says nine where the payload holds eight. It is the kind of error that
costs a reviewer's trust disproportionately.

**What would fix it:** correct to 8, or have the line generated from the files.

---

## INFO

### R18 — `ARCHITECTURE_V1.md` describes modules and dependencies that do not exist

**Anchor:** `ARCHITECTURE_V1.md:22-33,81`; cited as authority at `run_pipeline.py:5`

The document's §2 module map lists `connectors/` (`defillama.py`, `exchanges.py`, `src/orvyren/data/rpc.py`),
`branches/` and `research/`; §5 lists `fastapi`, `pydantic`, `psycopg[binary]` and `httpx` as
dependencies and names `python -m orvyren.decide` as the decision CLI. None of these exist:
there is no `src/orvyren/connectors/`, no `branches/`, no `research/`; `requirements.txt` has
one line; the decision CLI is `run_decision.py`; storage is SQLite
(`src/orvyren/graph/store.py:35`).

**Why this is INFO, not a defect.** The document is dated 14 October 2026 and describes a
target, and `ARCHITECTURE_V1.md:3` frames it as a proposal with items "☐ à valider par
l'équipe". Its stage ordering for the four implemented stages is accurate. The risk is purely
navigational: `run_pipeline.py:5` calls it "the order fixed by ARCHITECTURE_V1.md", and
`README.md:19` lists it as "carte des modules du code" (map of the code modules) — which it
is not. I record the actual module map in `docs/UNDERSTANDING_XANA.md` §2.2 for that reason.

**What would fix it:** retitle it as a target architecture, or add a short "implemented vs
planned" column to its §2 table.

---

### R19 — A missing field raises `TypeError` where the CLI only catches `ValueError`

**Anchor:** `scripts/demo/verify_receipt.py:100,313`

```python
# :100
amount_base_units = int(intent.get("amount_base_units"))
# :313
except ValueError as exc:
```

`int(None)` raises `TypeError`, not `ValueError`. An intent file lacking
`amount_base_units` therefore produces an uncaught traceback instead of the intended
`EXIT_USAGE` message (`EXIT_USAGE = 2` at `:61`). The docstring at `:17` documents the field
as required, so this is a malformed-input path rather than a normal one.

**Why it matters.** `DEMO_KIT.md:335-341` publishes a table of exit codes and their meanings;
code 2 is "usage / configuration invalide". On this path that contract is not honoured and
the operator gets a Python traceback. It affects only hand-edited intent files, which is
exactly what a runbook tells a human to produce.

**What would fix it:** catch `(TypeError, ValueError)`, or validate the field's presence
before the conversion.

---

### R20 — Dead function in the preflight checker

**Anchor:** `scripts/demo/preflight.py:79-86`

`_weights(values)` is defined once and called nowhere (verified by grep: a single hit, the
definition). `scripts/demo/preflight.py` is the 958-line safety checker whose 12 controls and 10 drift
checks gate every demo run, so a reader auditing that gate has to rule this function out.

**Why it matters.** Minimal — no behaviour changes. Recorded for completeness because the
module is security-relevant and the function's name (`_weights`) suggests it might influence
a scoring path.

**What would fix it:** delete it.

---

## Cross-cutting observations

Three patterns connect the HIGH and MEDIUM items, and are worth naming because the fix for
each is a policy rather than a patch:

1. **Specified-and-tested is not the same as wired-in.** R1 and R2 both describe
   well-tested library code (`tests/test_graph_relations.py` 22 tests,
   `tests/test_graph_pit.py` 9 tests) whose subject no running system consults. The test
   suite cannot detect this class of gap, because it faithfully tests what it was pointed at.
   A useful check would be an import-graph assertion — every module under `src/orvyren/`
   reachable from at least one entry point, or explicitly marked as a library.

2. **The documents assert invariants that the tests do not enforce.** R4 (import boundary),
   R8 (test counts) and R17 (forecast count) are all cases where a claim lives in prose and
   the corresponding check is either absent, stale, or too weak to fire. The `frozen/`
   package shows the strong alternative: it binds its documents to code **hashes**, so the
   claim cannot drift from the artefact without `scripts/verify_frozen.py` failing. That pattern is
   worth extending to the things currently asserted only in Markdown.

3. **Path and reproducibility hygiene is applied inconsistently.** `src/orvyren/audit/dossier.py:95-110`
   relativises paths meticulously; `evidence/pipeline_summary.json:141-143` leaks an absolute
   path (R7). `recon_common.dump_json_atomic` is used by two reconstruct scripts and skipped
   by the third (R12). `run_audit.py` supports pinned rebuilds and `run_pipeline.py` does not
   pass the flag (R6). In each case the right mechanism already exists in the repo and is
   simply not applied at one call site.

---

## What is *not* a risk here

Recorded so the absence of noise is not read as incomplete analysis. I checked each of these
and found the code doing the careful thing:

- **Secret handling.** Values are never read for sensitive names (`src/orvyren/execution/guard.py:107-110`); RPC
  URLs are deny-by-default masked on every path segment (`src/orvyren/execution/guard.py:95-104`, regression F08);
  `repr()` of a config goes through `safe_dict` (`src/orvyren/execution/guard.py:216-217`); `.env`, `owners.env`
  and `*.key`/`*.pem` are git-ignored (`.gitignore:8-13`, verified with `git check-ignore`);
  `make_package.py` applies a deny-list *and* re-scans the finished archive before shipping
  (`make_package.py:111-125`).
- **Injection surfaces.** No `eval`/`exec`/`pickle`/`shell=True`/`os.system` anywhere in the
  tree. `Intent.justification` is recorded and never parsed (`src/orvyren/policy/__init__.py:38-47`).
  Subprocess calls in `run_pipeline.py:78-81` use argument lists, not shells. HTML output is
  escaped on the way out (`src/orvyren/audit/dossier.py:249`, `_h`).
- **SQL.** Uses parameterised placeholders throughout `src/orvyren/graph/store.py`; the `%`-interpolations at
  `src/orvyren/graph/store.py:184-185,190-191,204-206` interpolate only internal constants from `_TABLES`
  (`src/orvyren/graph/store.py:39-46`), never caller input.
- **Numeric honesty.** NaN and infinity are rejected before any cap comparison
  (`src/orvyren/policy/__init__.py:75-83`, F07); undefined statistics return `None` rather than a number
  (`src/orvyren/evaluation/loss.py:365-411`, `src/orvyren/evaluation/calibration.py:305-314`); the `liquidation` convention refuses to
  compute without a measured depth curve (`src/orvyren/evaluation/loss.py:100-106`); a missing required series
  yields `INCONCLUSIVE`, never a guess (`src/orvyren/decision/engine.py:210-223`, F03).
- **Boundary semantics.** The exact 0.99 boundary is compared in value space to avoid a
  float-percentage false alert (`src/orvyren/decision/scenarios.py:89-98`); duplicate-action suppression in the
  baseline is per-episode with an explicit hourly-contiguity break (`src/orvyren/decision/baseline.py:19-26`).
- **Arithmetic-identity checking.** The Murphy decomposition verifies `REL − RES + UNC = BS`
  and raises if it drifts past 1e-9 — a binning-bug detector in normal operation
  (`src/orvyren/evaluation/calibration.py:196-200`).
- **Freeze integrity.** The `frozen/` package recomputes byte-identically offline and binds
  its documents to code hashes; `scripts/verify_frozen.py` exits non-zero on any drift. Verified
  conforming.
