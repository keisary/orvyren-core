# Understanding ORVYREN-Core (`UNDERSTANDING_XANA.md`)

An evidence-grounded account of what this repository actually is and how it works, written
by reading every `.py` under the repository root, `src/`, `scripts/` and `tests/`, plus
`docs/` and `evidence/`.

**Verified state:** branch `master`, commit `950dc11`, clean worktree, CPython 3.14.7.

**What was executed, not merely read:**
- `python -m unittest discover -s tests -v` → `Ran 423 tests ... OK (skipped=4)`
- `python run_pipeline.py` in an isolated copy of the repo → exit `0`, full summary captured
- `python scripts/verify_frozen.py` → `VERDICT : paquet de gel CONFORME`
- `sha256sum -c` on the versioned audit packet → `OK`
- independent recomputation of the corpus digest and both dossier self-hashes → exact match

Anything I could not verify is marked **unverified** rather than asserted.

The name in this file's title is the requested one; the codebase, its documents and its
artefacts all identify themselves as **ORVYREN-Core** (`src/orvyren/__init__.py:2`,
`README.md:1`).

---

## 1. What the system is

A deterministic pipeline that turns public financial signals into **bounded, replayable
decisions**, plus the machinery to prove afterwards that the decision was computed the way
it claims. The doctrinal core, repeated in the README and in code docstrings, is the
separation of powers:

> No financial computation comes out of a language model. Agents structure and explain;
> deterministic functions compute, verify and refuse. (`README.md:68`)

The shipped vertical slice is one case: the March 2023 USDC depeg around the Silicon Valley
Bank failure (`corpus/usdc_observations.csv`). Three things are genuinely demonstrated
end-to-end on it: a pre-registered decision rule, an append-only provenance graph, and a
byte-stable audit dossier. The broader agent/wallet/organisation vision described in
`ORVYREN_DOC1..4` and `ARCHITECTURE_V1.md` is **not in this tree**.

---

## 2. Architecture

### 2.1 The dependency direction actually implemented

```
quality  ──►  graph  ──►  decision ──►  policy  ──►  execution ──►  audit
 (no local imports)                                    │
                                                   data (archive RPC)
                                                        │
                                                      ui (http.server)
```

Evidence for the direction: `src/orvyren/graph/models.py:32` imports `quality.normalize`;
`src/orvyren/graph/store.py:31` imports `quality.normalize`; `src/orvyren/decision/engine.py:34` imports
`decision.exposure` + `decision.scenarios`; `src/orvyren/policy/__init__.py` imports nothing local;
`src/orvyren/execution/chain.py:19` imports only `execution.guard`; `src/orvyren/audit/dossier.py` imports nothing
local except its own package. `src/orvyren/quality/__init__.py:5` states the rule explicitly
("`quality` imports nothing from `graph` or above").

### 2.2 Module map — code as it exists

| Package | Modules | Role |
|---|---|---|
| `src/orvyren/quality/` | `src/orvyren/quality/normalize.py` (231), `src/orvyren/quality/checks.py` (213) | CSV → typed `Observation`; hourly coverage + data gate |
| `src/orvyren/graph/` | `src/orvyren/graph/models.py`, `src/orvyren/graph/store.py`, `src/orvyren/graph/provenance.py`, `src/orvyren/graph/catalog.py`, `src/orvyren/graph/record.py`, `src/orvyren/graph/temporal.py` | Evidence graph, append-only store, provenance |
| `src/orvyren/decision/` | `src/orvyren/decision/exposure.py`, `src/orvyren/decision/scenarios.py`, `src/orvyren/decision/engine.py`, `src/orvyren/decision/baseline.py` | H1/H2/H3 classification → decision |
| `src/orvyren/policy/` | `__init__.py` (177) | Deterministic ALLOW / DENY / REQUIRE_APPROVAL |
| `src/orvyren/execution/` | `src/orvyren/execution/guard.py`, `src/orvyren/execution/chain.py`, `src/orvyren/execution/verify.py`, `src/orvyren/execution/intents.py` | Verdict enforcement, read-only RPC, receipt check |
| `src/orvyren/audit/` | `src/orvyren/audit/dossier.py` (876) | One-page Markdown + self-contained HTML dossier |
| `src/orvyren/data/` | `src/orvyren/data/rpc.py`, `src/orvyren/data/aave.py`, `src/orvyren/data/chainlink.py`, `src/orvyren/data/curve.py` | Archive-block readers for episode reconstruction |
| `src/orvyren/evaluation/` | `src/orvyren/evaluation/loss.py`, `src/orvyren/evaluation/comparators.py`, `src/orvyren/evaluation/calibration.py`, `src/orvyren/evaluation/windows.py`, `src/orvyren/evaluation/forecasts.py`, `src/orvyren/evaluation/outcomes.py` | Frozen evaluation layer (Sprint 0) |
| `src/orvyren/ui/` | `src/orvyren/ui/server.py` | Read-only dossier HTTP server |

Total: 27,152 lines of Python across the tree.

### 2.3 Where the documentation overstates the code

`ARCHITECTURE_V1.md` is cited by `run_pipeline.py:5` as the authority for stage order, and
it is accurate about the four stages. Its §2 module map, however, describes packages that
do not exist — `connectors/`, `branches/`, `research/` — and §5 lists `fastapi`, `pydantic`,
`psycopg`, `httpx` as dependencies. The tree has none of them; `requirements.txt` contains
exactly one line. §2 also names `python -m orvyren.decide` as the decision CLI; the real
entry point is `run_decision.py`. Storage is SQLite only (`src/orvyren/graph/store.py:35`), never Postgres.

This is not a contradiction to resolve but a boundary to respect: `ARCHITECTURE_V1.md` is
design intent, the module map above is the code.

---

## 3. The bitemporal data model

This is the most conceptually interesting part of the repository — and, as §3.6 shows, the
part least connected to the running system. It is worth understanding on its own terms, and
worth being precise about what it actually guarantees today.

### 3.1 Three independent time layers

The relation record deliberately keeps **world time** and **system time** separate
(`src/orvyren/graph/record.py:8-11`, `src/orvyren/graph/record.py:110-119`):

| Layer | Fields | Meaning |
|---|---|---|
| Identity / catalogue | `relation_id`, `family`, `kind`, `src`, `dst`, `src_kind`, `dst_kind` | What the fact is |
| World validity | `valid_from`, `valid_to` | When the fact was true **in the world**. Nullable ends = open/unknown (`src/orvyren/graph/temporal.py:46-51`) |
| System time | `revision`, `inserted_at`, `superseded_by` | When the system recorded it. Append-only: a revision inserts a row, never overwrites |

A third axis sits alongside them as three attributes that must never be conflated
(`src/orvyren/graph/record.py:8-11`):

- `epistemic_status` — what we believe we know (`FACT`, `REPORTED`, `STATISTICAL`, …,
  `src/orvyren/graph/catalog.py:429-432`)
- `lifecycle` — where the relation stands in its own cycle (`DISCOVERED` → … → `REJECTED`,
  `src/orvyren/graph/catalog.py:435-437`)
- `validation_status` — did it pass the gateway (`PENDING`, `VALIDATED`, `QUARANTINED`,
  `REJECTED`, `src/orvyren/graph/catalog.py:440-442`)

The invariant is stated in the docstring and tested: **an ACTIVE relation may remain
hypothetical** — the three are orthogonal, not a single progression. This is directly
tested (`tests/test_graph_relations.py`, "three attributes independent").

### 3.2 The 17-field record

`RelationRecord` (`src/orvyren/graph/record.py:84-133`) is a frozen dataclass organised into exactly 17
numbered field groups (`src/orvyren/graph/record.py:137-155`), adapted from a 10-field predecessor. Groups
with several members count once — group 4 is `src, dst, src_kind, dst_kind`; group 12 is
`revision, inserted_at, superseded_by`. `FIELD_GROUP_COUNT = 17` (`src/orvyren/graph/record.py:157`) and a
test asserts the declared groups cover the dataclass's fields exactly once
(`tests/test_graph_relations.py:106`).

### 3.3 The catalogue: 34 kinds, 4 families, machine-checked

`src/orvyren/graph/catalog.py` defines the normative enum — the docstring records that no public DeFi
relation catalogue was found, so **this one is the contribution** (`src/orvyren/graph/catalog.py:6-9`):

| Family | Constant | Count | Kinds |
|---|---|---|---|
| Preuve et dérivation | `FAMILY_PROOF` | 8 | `OBSERVED_FROM` … `SAME_AS` (1.1–1.8) |
| Structure et exposition | `FAMILY_STRUCTURE` | 15 | `IS_A` … `PRICED_BY` (2.1–2.15) |
| Mécanisme économique | `FAMILY_MECHANISM` | 3 | `AFFECTS`, `DEPENDS_ON`, `CORRELATES_WITH` (3.1–3.3) |
| Contrainte et permission | `FAMILY_CONSTRAINT` | 8 | `CONSTRAINS` … `REGULATED_BY` (4.1–4.8) |

8 + 15 + 3 + 8 = 34, matching `catalog_stats()` (`src/orvyren/graph/catalog.py:414-419`) and
`tests/test_graph_catalog.py` (which also checks the refs, the 14 M / 13 D / 7 N origin
split, and that every subject/object token resolves through `token_matches`).

Node kinds mix the 9 B2 classes (`ORGANISATION`, `ACTIF`, `CONTRAT`, `ADRESSE`, `CHAINE`,
`UNITE`, `PREUVE`, `DECISION`, `GOUVERNANCE`) with concrete kinds, and `KIND_CLASS` maps
concrete → class so that a token can match a class or a role (`src/orvyren/graph/catalog.py:157-232`).
Wildcards (`TOUT`, `SUJET`, `CIBLE`) and role sets (`ENTITE`, `AUTORITE`, `DROIT`) are
resolved by one function, `token_matches` (`src/orvyren/graph/catalog.py:224-232`).

### 3.4 Conformance: stable rejection codes

`validate_relation_record` (`src/orvyren/graph/record.py:190-305`) returns a tuple of stable `E_*` codes; an
empty tuple means conform. Each code encodes one golden rule, and each has a dedicated test:

| Code | Rule | Line |
|---|---|---|
| `E_KIND_UNKNOWN` / `E_FAMILY_MISMATCH` | catalogue placement | `src/orvyren/graph/record.py:202-207` |
| `E_SRC_KIND_NOT_ALLOWED` / `E_DST_KIND_NOT_ALLOWED` | typed endpoints | `src/orvyren/graph/record.py:209-216` |
| `E_SUPERSEDES_KIND_MISMATCH` | a revision replaces the same type | `src/orvyren/graph/record.py:218-219` |
| `E_LLM_EXTRACT_UNVERSIONED` | LLM extraction must carry `model_version` + `run_id` | `src/orvyren/graph/record.py:232-234` |
| `E_MECHANISM_CONDITIONS_MISSING` / `_HORIZON_MISSING` | family 3: conditions and horizon mandatory | `src/orvyren/graph/record.py:242-246` |
| `E_CORRELATION_NOT_STATISTICAL` | `CORRELATES_WITH` is never causal | `src/orvyren/graph/record.py:249-250` |
| `E_QUANTITY_NO_UNIT` / `E_QUANTITY_NO_DATE` | family 2: a quantity without unit/date is invalid | `src/orvyren/graph/record.py:254-263` |
| `E_NO_GRANT_PROOF` | family 4: always carry the grant proof | `src/orvyren/graph/record.py:266-268` |
| `E_ONCHAIN_NO_CHAIN_REF` | on-chain facts need their block anchor | `src/orvyren/graph/record.py:271-272` |
| `E_CONFIDENCE_RANGE` | confidence ∈ [0, 1] | `src/orvyren/graph/record.py:275-277` |
| `E_VALIDITY_ORDER` | `valid_from < valid_to` | `src/orvyren/graph/record.py:297-298` |
| `E_SYMMETRIC_ORDER` | `src <= dst` so the store stays dedupable | `src/orvyren/graph/record.py:302-303` |

Two details show care: `E_LLM_EXTRACT_UNVERSIONED` means even a machine-extracted relation
must name its model and run; and `E_SYMMETRIC_ORDER` is a *storage* constraint expressed in
the validator, so a symmetric relation is stored once per unordered pair.

### 3.5 The three query modes and INV-PIT

`src/orvyren/graph/temporal.py` defines three formally distinct questions (`src/orvyren/graph/temporal.py:1-21`):

1. **`world_at(records, T)`** — "the world at T": every revision whose
   `[valid_from, valid_to)` contains T, null ends open (`src/orvyren/graph/temporal.py:45-51,67-71`). Answers
   *what was true*.
2. **`known_at(records, T)`** — "what was known at T": the **latest revision** of each
   relation whose `inserted_at <= T` (`src/orvyren/graph/temporal.py:54-64,74-77`). Answers *what was
   recorded*.
3. **`pit_at(records, T)`** — the intersection: latest revision known at T, then the
   world-validity filter (`src/orvyren/graph/temporal.py:80-89`). This is the set a point-in-time decision
   may use.

The invariant this buys is **INV-PIT**: *changing the future, or publishing a revision after
`as_of`, never changes a past decision.* It holds **by construction** here, because both
filters are pure functions of `inserted_at` and `revision`. `tests/test_graph_pit.py` proves
it four ways: mutating later records, adding later revisions, adding a later-discovered
relation, and reversing input order all leave `pit_at(base, T)` unchanged — while a later
revision *does* become visible after its publication time, and a correction on an expired
validity interval never enters the PIT set.

Note the ordering subtlety the tests pin down: `world_at` excludes an interval whose
`valid_to == T`, but `_covers` accepts `valid_from == T` — half-open at the top, closed at
the bottom.

### 3.6 The gap: the bitemporal layer is not connected

This is the single most important structural fact about the data model, and it is only
visible by following imports.

`GraphStore` persists a **different** relation type. `src/orvyren/graph/store.py:90-98` creates:

```sql
CREATE TABLE IF NOT EXISTS relations (
    row_id, relation_id, revision, src, dst, kind, inserted_at)
```

That is the 4-field `Relation` from `src/orvyren/graph/models.py:149-156` (`id, src, dst, kind`). There
is **no table** for `RelationRecord`, and `validate_relation_record` is never called from
`src/orvyren/graph/store.py`, from any entry point, or from any pipeline stage.

Import-tracing confirms the isolation:

| Module | Imported by |
|---|---|
| `src/orvyren/graph/catalog.py` | `src/orvyren/graph/record.py`, `tests/test_graph_catalog.py`, `tests/test_graph_relations.py` |
| `src/orvyren/graph/record.py` | `src/orvyren/graph/temporal.py`, `tests/test_graph_relations.py` |
| `src/orvyren/graph/temporal.py` | `tests/test_graph_pit.py` only |

Nothing in `run_pipeline.py`, `run_quality.py`, `run_decision.py`, `run_execution_demo.py`,
`run_audit.py`, the `scripts/` tree, or the `decision`/`policy`/`execution`/`audit` packages
imports any of the three. `src/orvyren/graph/__init__.py` is a docstring only, so it re-exports nothing.
`src/orvyren/graph/store.py` also has an empty `decision_nodes` table: the `DecisionNode` model
(`src/orvyren/graph/models.py:170-177`) and its insert path (`src/orvyren/graph/store.py:308-317`) exist, but no stage writes
one (measured: 0 rows in `evidence/graph.sqlite`).

This was confirmed at runtime, not only by reading imports. Running `run_quality.main()`
and `run_decision.main()` in a clean interpreter loads 13 `orvyren.*` modules — none of them
`graph.catalog`, `graph.record` or `graph.temporal`. With `validate_relation_record`,
`record_as_dict`, `pit_at`, `world_at` and `known_at` all replaced by raising stubs *before*
those stages were imported, both stages still ran to completion and **no stub fired**.
Details in `docs/RISKS_XANA.md` R1 and R2.

**Consequence.** The catalogue, the 17-field validator, and the bitemporal query modes are a
well-specified, well-tested *library* that the shipped decision path does not exercise.
INV-PIT therefore guards no runtime decision today. See `docs/RISKS_XANA.md` R1 and R2.

---

## 4. The corpus → evidence → decision pipeline

`run_pipeline.py` runs four stages as subprocesses of the same interpreter, in a fixed
order, and reports honestly: a failing stage stops the run and marks dependents
`SKIPPED (upstream failure)` rather than letting them build on stale inputs
(`run_pipeline.py:73-89,214-227`). The reason is written in the code as a past-review
finding (F05) — the previous behaviour ran policy and audit after a failed quality+decision.

Measured output of a real run:

```
corpus observations : 520 (rejected: 0)
provenance          : 4 claim(s) checked, all chains ok = True
coverage            : 145 h with >=2 independent price venues (window 145 h)
  H1 verdict       : REFUTED
  H2 verdict       : SUPPORTED
  H3 verdict       : REFUTED
decision            : ACTION_RECOMMENDED
  action            : transfer 100.0 USDC (test) treasury -> reserve
baseline A0         : 2 signal(s) in crisis window, 0 in control window (false signals: 0)
policy cases        : I1: ALLOW | I2: DENY | I3: REQUIRE_APPROVAL
```

### Stage 1 — quality (`run_quality.py`)

`quality/normalize.load_observations` parses the CSV and makes an explicit decision about
**every row**, never dropping one silently (`src/orvyren/quality/normalize.py:1-6`):

| Condition | Outcome | Line |
|---|---|---|
| missing / non-numeric `value` | `REJECTED` | `src/orvyren/quality/normalize.py:177-185` |
| metric whose unit is not declared | `REJECTED` | `src/orvyren/quality/normalize.py:192-195` |
| missing venue, unparsable timestamp | `REJECTED` | `src/orvyren/quality/normalize.py:187-201` |
| price outside `[0.50, 1.50]` | `FLAG_PRICE_RANGE` — **kept** | `src/orvyren/quality/normalize.py:220-222` |
| duplicate `(venue, metric, ts_event)` | `FLAG_DUPLICATE` — **kept** | `src/orvyren/quality/normalize.py:213-218` |

Only `REJECTED` rows leave the list; flagged rows stay and are reported with their **1-based
physical CSV line number**, so any finding maps back to an exact line (`src/orvyren/quality/normalize.py:20-21`).
The recorded run had 520 kept, 0 rejected.

`src/orvyren/quality/checks.py` measures the window with hour slots **inclusive at both bounds** — 145
slots for 6 days plus the closing hour — and says why: the collector archived an observation
at the closing bound, and a half-open window would silently drop it (`src/orvyren/quality/checks.py:17-23`).
Coverage measured: bitstamp 145/145, defillama 145/145, binance 83/145 (57.2 %), both supply
series 7/145. `data_gate` answers "may a decision be taken on this hour?" with `OK` /
`INSUFFICIENT` plus the missing venues (`src/orvyren/quality/checks.py:192-213`).

A wording trap is documented in the code rather than left to the reader: `src/orvyren/quality/checks.py` counts
DeFiLlama as one of three "independent" price producers, while `src/orvyren/decision/scenarios.py`
reserves "independent venue" for the two **exchanges** and treats DeFiLlama as an
aggregator — the two counts answer different questions and must not be conflated
(`src/orvyren/quality/checks.py:10-15`, `src/orvyren/decision/scenarios.py:36-37`).

Then `run_quality.py` rebuilds `evidence/graph.sqlite` from scratch (it deletes the file
first — `run_quality.py:204-205`) with 4 sources, 520 observations, 4 claims, 4 relations, 1
hypothesis, and verifies the provenance chain of every claim (`run_quality.py:232-243`).

### Stage 2 — decision (`run_decision.py` → `decision/`)

**Pre-registered rule.** Three hypotheses are classified *before* any result is seen, with
hard-coded thresholds (`src/orvyren/decision/scenarios.py:54-65`): alert at > 1.0 % below peg, aggregator
tolerance 0.5 %, recovery tolerance 0.1 % within < 12 h, persistence > 12 h, supply drop
> 1 % within 24 h.

- **H1** *local liquidity perturbation* — support: one venue > 1 % down while the aggregator
  stays within 0.5 % and it recovers to ±0.1 % in < 12 h. Refutation: > 1 % for > 12 h on
  ≥ 2 independent venues (`src/orvyren/decision/scenarios.py:359-502`).
- **H2** *broad stress on asset or issuer* — support: > 1 % simultaneously on ≥ 2 venues
  **and** a > 1 % 24 h supply drop. Refutation: alerts on ≤ 1 venue and no supply move
  (`src/orvyren/decision/scenarios.py:549-668`).
- **H3** *data or market artifact* — support: a structural inconsistency (duplicate
  conflicting row, non-positive value, non-UTC timestamp) or an unexplained divergence.
  Refutation: ≥ 2 independent concordant sources (`src/orvyren/decision/scenarios.py:675-806`).

Two pieces of numerical care are worth noting. `deviation_exceeds` compares **in value
space** (`value < peg * (1 - pct/100)`) rather than comparing computed percentages, because
float arithmetic turns the corpus's exact 0.99 into `1.0000000000000009 %`, which would
wrongly count as an alert — boundary values are excluded, exactly as "> 1 %" reads
(`src/orvyren/decision/scenarios.py:89-98`). And `_simultaneous_alert_hours` counts alerts **per hour** rather
than intersecting alert sets, because with more than two venues an intersection would
silently require *every* venue to alert while the criterion says "at least two"
(`src/orvyren/decision/scenarios.py:526-546`).

Verdict assembly follows one rule: SUPPORTED wins over REFUTED; a criterion whose inputs are
missing is not evaluable and can never fire (`src/orvyren/decision/scenarios.py:326-352`).

**The decision rule** is quoted verbatim into every output (`src/orvyren/decision/engine.py:6-21`, `RULE_TEXT` at
`src/orvyren/decision/engine.py:61-66`), and its precedence is the design point:

1. H2 SUPPORTED and `available_to_move > 0` → `ACTION_RECOMMENDED` (transfer `min(100,
   available)` test-USDC treasury → reserve).
2. H1 SUPPORTED and H2 REFUTED → `NO_ACTION`.
3. Otherwise, when decidable → `NO_ACTION`.
4. **Any missing required series → `INCONCLUSIVE`**, `action = null` — and rule 4 is
   evaluated **first**, before rules 1–3, so the engine never produces an action on
   incomplete evidence (`src/orvyren/decision/engine.py:210-223`).

**Provenance.** Every number quoted in `rationale` comes from a verdict's `evidence_refs`,
and the union is de-duplicated on `(timestamp_utc, venue, value)` (`src/orvyren/decision/engine.py:75-83`,
`src/orvyren/decision/engine.py:302-304`). Missing inputs are collected across **all three** verdicts
(`src/orvyren/decision/engine.py:210-214`), not just the one that fired.

**Exposure envelope.** Three demonstration constants and one pure function:
`available_to_move = max(0, min(desired, exposure - floor))` with 500 / 350 / 100 USDC
(`src/orvyren/decision/exposure.py:20-40`). The function cannot return negative, so an exposure already below the
floor yields 0.0 and never a forced move. Every serialised envelope carries `DEMO_NOTE` so
no consumer can mistake these for a real position (`src/orvyren/decision/exposure.py:26-29`).

**Baseline A0** exists to be measured, not to be right: one fixed rule, one threshold, no
hypotheses, no provenance (`src/orvyren/decision/baseline.py:1-8`). The rule fires on the observation completing
two consecutive hourly prints below 0.99, and — importantly — **one signal per maximal
episode**, so a persistent dislocation cannot trigger duplicate actions; an episode breaks
on any value ≥ 0.99 **or a gap > 1 h** (`src/orvyren/decision/baseline.py:19-26,62-100`). Every signal on the
control window is a false positive by construction, because no dislocation is known there
(`src/orvyren/decision/baseline.py:24-26`) — measured: 2 signals in the crisis window, 0 in control.

### Stage 3 — policy (`run_execution_demo.py` → `policy/`)

Eight rules, evaluated in order, each producing a stable reason code
(`src/orvyren/policy/__init__.py:9-17,86-167`):

| Rule | Check | Code |
|---|---|---|
| R1 | chain in allowlist | `CHAIN_NOT_ALLOWED` |
| R2 | asset in allowlist | `ASSET_NOT_ALLOWED` |
| R3 | recipient in allowlist | `RECIPIENT_NOT_ALLOWED` |
| R4 | amount finite, > 0, ≤ cap | `AMOUNT_NOT_FINITE` / `AMOUNT_INVALID` / `AMOUNT_ABOVE_TX_CAP` |
| R5 | cumulative ≤ period cap | `AMOUNT_ABOVE_PERIOD_CAP` |
| R6 | permission present and unexpired | `PERMISSION_MISSING` / `PERMISSION_EXPIRED` |
| R7 | `intent_id` not already seen | `INTENT_ALREADY_PROCESSED` |
| R8 | action scope | `ACTION_UNKNOWN` (DENY) / `ACTION_NEEDS_HUMAN_APPROVAL` (REQUIRE_APPROVAL) |

The contract is structural-only: `evaluate` reads `Intent` dataclass fields. A
`justification` string is carried and recorded but **never parsed as an instruction**
(`src/orvyren/policy/__init__.py:38-47`; attack #7 in `tests/test_policy.py` injects text and asserts it
is ignored). Address comparison is case-insensitive via `_norm`
(`src/orvyren/policy/__init__.py:71-72`).

R4's first check is the subtle one, and it is there because of a review finding. In IEEE
floating point, `float('nan') > 100` and `float('nan') <= 100` are **both False**, so a NaN
amount would fall through every cap comparison and pass. `_finite_number` rejects NaN, ±inf
and `bool` before any comparison (`src/orvyren/policy/__init__.py:75-83,122-124`). The same guard covers
the cumulative counter (`src/orvyren/policy/__init__.py:133-134`).

Measured verdicts: `I1` 100 USDC → `ALLOW`; `I2` 500 USDC → `DENY`
(`AMOUNT_ABOVE_TX_CAP`, `AMOUNT_ABOVE_PERIOD_CAP` — both, because R4 and R5 evaluate
independently); `I3` `change_policy` → `REQUIRE_APPROVAL`. On `ALLOW`, the demo emits a
complete but **unsigned** ERC-20 instruction (token contract + calldata) for a human to
execute (`run_execution_demo.py:56-60`).

### Stage 4 — audit (`run_audit.py` → `src/orvyren/audit/dossier.py`)

The dossier is built from the machine-readable artefacts and makes three promises in its
docstring (`src/orvyren/audit/dossier.py:12-21`):

- **Deterministic** — identical inputs *and an identical `generated_at`* give byte-identical
  Markdown and HTML.
- **Verifiable** — every input file actually read is listed with its SHA-256, and the
  dossier carries a **reproducible self-hash**: the SHA-256 of the file computed with its own
  64-hex self-hash field replaced by 64 `0` characters (`src/orvyren/audit/dossier.py:37,499-506`,
  `src/orvyren/audit/dossier.py:809-815`). I recomputed both: they match.
- **Honest** — an absent, unreadable or invalid input is reported verbatim as
  `Missing input: <path>` and never invented on the input's behalf (`src/orvyren/audit/dossier.py:144-169`).

Two design details are worth copying. `_display_path` renders repo-relative POSIX paths so an
absolute path (a Windows drive, a reviewer's home directory) never leaks into a hashed
artefact, because it would change with the machine (`src/orvyren/audit/dossier.py:95-110`). And all text
digests are computed over **LF-normalised bytes** (`src/orvyren/audit/dossier.py:113-136`, same rule at
`src/orvyren/decision/scenarios.py:176-190` and `run_pipeline.py:48-60`) so a Windows checkout with CRLF on disk
still reproduces the recorded digest; `.gitattributes` (`* text=auto eol=lf`) is the belt to
that bra. The HTML is fully self-contained — inline CSS, no scripts, no external resources
(`src/orvyren/audit/dossier.py:22-23`, asserted in `tests/test_audit.py`).

### The out-of-band pipeline: episode reconstruction

Separately from the four stages, `scripts/reconstruct_*.py` rebuild past episodes from
**archive-block** reads and write `evidence/episode_*.json`. The data layer is built for
this: `src/orvyren/data/rpc.py` walks two free public archive endpoints with fallback, retry, a
block↔timestamp search seeded from measured anchors and cached (so a series costs ~2-3 calls
per point), and `eth_getLogs` paginated to the measured 10,000-block free-tier ceiling
(`src/orvyren/data/rpc.py:19-33,66-87,407-514`). `src/orvyren/data/aave.py` decodes the packed reserve configuration word
including the **`isFrozen` bit 57** (`src/orvyren/data/aave.py:97-116`) and binary-searches the exact freeze
block (`src/orvyren/data/aave.py:228-270`). `src/orvyren/data/curve.py` reads `get_dy`, the only price in the project that
is actually executable, which is what separates "the price displayed" from "the price
obtainable" (`src/orvyren/data/curve.py:1-9`). `src/orvyren/data/chainlink.py` documents a measured ABI quirk: Aave's
capped rsETH feed reverts on `latestRoundData()`, so freshness falls back to
`latestAnswer()` (`src/orvyren/data/chainlink.py:21-27`).

Note the default posture: these three scripts run **against the network by default**;
`--from-cache` is opt-in (`scripts/reconstruct_steth_episode.py:441,451-459`).

---

## 5. Invariant and guard design

The guards are layered so that no single mistake defeats them. Reading from the outside in:

**Layer 0 — no key exists.** The strongest control is architectural: there is no signing or
broadcast code in the core at all. `src/orvyren/execution/guard.py:5-8` states the layer "never holds a
signing key", and `src/orvyren/execution/chain.py:5-8` states "there is deliberately no signing or
broadcast method in this module". On an `ALLOW`, the agent produces an *unsigned*
instruction and a human executes it. This is why `SECURITY_SELF_ASSESSMENT.md:50` can say
the key-management story is "by design there is no key to manage".

**Layer 1 — secrets are named, never read.** `SENSITIVE_ENV_NAMES` (`src/orvyren/execution/guard.py:38-46`) is
matched **by name only**; `present_secret_env_names` returns names, and the docstring is
explicit that values are never read into memory nor emitted (`src/orvyren/execution/guard.py:107-110`).
`mask_rpc_url` is **deny-by-default on path segments** — only version-like tokens (`v2`) stay
visible, everything else is masked — because the earlier "keep the first segment" behaviour
leaked a credential placed at the front of a path (regression **F08**,
`src/orvyren/execution/guard.py:95-104`). `ExecutionConfig.__repr__` returns `safe_dict`, so even `repr()` of a
config cannot print a value (`src/orvyren/execution/guard.py:201-217`).

**Layer 2 — nothing executes without ALLOW.** `assert_allowed` raises
`PolicyViolationError` carrying the verdict and reason codes for anything but `ALLOW`
(`src/orvyren/execution/guard.py:222-233`). The demo runs this over all three intents and records the blocks:
`guard blocked intents: I2, I3`.

**Layer 3 — the policy is deterministic and text-blind.** Covered in §4 stage 3. The
corollary stated in the architecture is that an LLM (if ever used) is confined to research
and never produces a number (`SECURITY_SELF_ASSESSMENT.md:12`).

**Layer 4 — the receipt is checked, not trusted.** `src/orvyren/execution/verify.py` is a pure function:
it decodes the ERC-20 `Transfer` log and compares it against what the policy allowed on
**chain id, token contract, sender, recipient and exact base units** (`src/orvyren/execution/verify.py:144-227`),
with stable mismatch codes (`NO_TRANSFER_LOG`, `TOKEN_CONTRACT_MISMATCH`, `SENDER_MISMATCH`,
`RECIPIENT_MISMATCH`, `AMOUNT_MISMATCH`, `TRANSACTION_FAILED`, `RECEIPT_STATUS_MISSING`,
`CHAIN_ID_MISSING`, `CHAIN_ID_MISMATCH`, `CHAIN_ID_INVALID`, `src/orvyren/execution/verify.py:26-36`). Amounts go
through `Decimal`, not float, and a sub-unit amount is refused rather than rounded
(`src/orvyren/execution/verify.py:39-50`). Missing status, a failed status, a missing transfer log and a missing
chain id all **fail closed** (`src/orvyren/execution/verify.py:114-130,171-191`). Uniqueness matters: it picks the
best-matching transfer log and compares that one, so an ambiguous receipt is resolved
predictably rather than by luck (`src/orvyren/execution/verify.py:189-212`; the demo kit surfaces the ambiguous
case as `LOG_COUNT_AMBIGUOUS`).

**Layer 5 — the graph refuses untraceable content.** A claim with no observation reference
raises (`src/orvyren/graph/store.py:271-272`); `verify_chain` reports a ref whose observation — or whose
observation's source — is missing, rather than ignoring it (`src/orvyren/graph/provenance.py:59-66`).

**Layer 6 — the store refuses to rewrite history.** Append-only is enforced by SQLite
triggers, not by caller discipline: six tables × (`BEFORE UPDATE`, `BEFORE DELETE`) each
`RAISE(ABORT, 'append-only table: ...')` (`src/orvyren/graph/store.py:130-135`). A revision inserts a row with
a higher `revision`; reads take the highest (`src/orvyren/graph/store.py:182-191`). Tests assert the trigger
fires and that revision 1 survives (`tests/test_quality_graph.py`, `TestStoreAppendOnly`).

**Layer 7 — the decision refuses to guess.** Rule 4's precedence (`src/orvyren/decision/engine.py:210-223`) plus
"a criterion with missing inputs is not evaluable and can never fire"
(`src/orvyren/decision/scenarios.py:326-334`) mean the absence of data produces abstention, never a number. Three
regression tests cover the missing-series paths (binance, bitstamp, aggregator, single
supply) and assert `INCONCLUSIVE` with the input named (`tests/test_hardening_review.py`,
regression F03).

**Layer 8 — the evaluation refuses to run unfrozen.** Any forecast/outcome/EVAL write
requires a present, matching `frozen/G1..G6.sha256`; `verify_frozen_package` raises
`FreezeGateError` on absent, empty, missing-referenced-file or mismatched digests
(`src/orvyren/evaluation/windows.py:321-348`). `eval_run_gate` additionally refuses a second EVAL run
without `--force`, and when forced returns the mandatory mention
"évaluation ré-exécutée (invalide pour la revendication)" (`src/orvyren/evaluation/windows.py:351-366`). I ran
`scripts/verify_frozen.py`: `VERDICT : paquet de gel CONFORME`, with a byte-identical offline
recalculation of 19 files in 0.37 s.

**Layer 9 — the freeze is bound to the code.** This is the neatest mechanism in the
repository. The G1–G6 documents carry the **hashes of the evaluation code**, so editing
`src/orvyren/evaluation/loss.py` or `src/orvyren/evaluation/windows.py` silently invalidates the freeze, and `scripts/verify_frozen.py` will say
so. `frozen/README.md:59-64` states it as policy: a freeze that no longer matches the code is
not a freeze. The honest flip side is that `G4` and `G6` are marked **PROPOSÉ (en attente de
signature)** — the evaluation cannot be claimed before signature
(`docs/decisions/ADR-0001-gel-g1-g6-v1.md:33-34`).

### The evaluation layer itself

`evaluation/` is the Sprint 0 contribution: a frozen, pre-registered evaluation protocol. Its
distinguishing feature is that it is built to make **disagreement and absence visible**
rather than to produce favourable numbers:

- **Loss (G1)** — `wealth_keep` / `wealth_sell` / `loss` / `regret` with two valuation
  conventions that are never mixed. Under the `liquidation` convention the function **refuses
  to compute** without a supplied depth curve, rather than silently falling back to `P_T`:
  `ValuationError` (`src/orvyren/evaluation/loss.py:20-23,100-106`). Persona variants: DAO (no re-entry,
  conditionally-avoided loss published as two separate terms) and desk (re-entry modelled).
  Sharpe/Sortino/MaxDD return `None` instead of an arbitrary number when undefined
  (`src/orvyren/evaluation/loss.py:365-411`).
- **Comparators (G2)** — `A0` no-action, `A1` threshold rule, `A2` the agent, `B0` a
  **matched placebo** (same number and sizes of actions, uniformly drawn timestamps,
  `M ≥ 200`, fixed seed; the full distribution is published, never a mean alone), `AX0` the
  frozen repo rule **delegated** to `decision/baseline.detect_signals` so the rule exists in
  exactly one place (`src/orvyren/evaluation/comparators.py:175-205`), and `O` the feasible ex-post oracle. Two
  sentences are pre-written and shipped to be published *if* the agent fails to beat a
  comparator (`src/orvyren/evaluation/comparators.py:63-69`).
- **Calibration (G5)** — Brier, Murphy decomposition (`BS = REL − RES + UNC` on the *same*
  bins as the ECE, with the identity **checked** and an error raised if it drifts beyond
  1e-9 — a binning-bug detector, `src/orvyren/evaluation/calibration.py:179-201`), ECE on 10 bins frozen in advance,
  Wilson intervals, a deterministic block bootstrap (10,000 reps, fixed seed), and a cascade
  that labels an under-powered result "NON CALCULÉ" or "non conclusionnel" instead of ever
  returning "calibrated" (`src/orvyren/evaluation/calibration.py:347-378`). A mandatory phrase must accompany any
  "0 success": 0/6 is compatible with a true rate up to ≈ 39 % (`src/orvyren/evaluation/calibration.py:65-68`).
- **Windows and embargos (G3)** — a DEV/EVAL window registry, a 24 h data embargo, a
  cross-calibration embargo, and the freeze gate. What is **not** derivable is listed as
  `NOT DONE` with a written reason rather than invented (`src/orvyren/evaluation/windows.py:194-214`).
- **Forecasts/outcomes** — append-only JSONL chained by `prev_hash`, self-carried `sha256`,
  `p` unmodifiable after freeze (`ForecastError` on re-registration with different content,
  `src/orvyren/evaluation/forecasts.py:229-236`), and a resolver with a code guard that an outcome cannot be written
  before its horizon (`ResolutionTooEarly`, `src/orvyren/evaluation/outcomes.py:75-77,228-235`) and that the
  forecast↔outcome link is by **recomputed hash** (`src/orvyren/evaluation/outcomes.py:330-340`).

I verified the frozen DEV set: **8 forecasts, 8 outcomes**, chain valid, 8/8 hash-linked,
`y` values `[0,0,0,1,0,1,1,1]` (ȳ = 0.5, the "non conclusionnel" label). Note:
`frozen/README.md:35` says "les 9 prévisions DEV" — the file's own count is 8, and
`ADR-0001` also says 8.

---

## 6. Test coverage

`python -m unittest discover -s tests -v` → **423 tests, 4 skipped, 0 failures, 0 errors**
(12.1 s). 18 files, ~6,000 lines. CI runs the same command plus the full pipeline plus an
offline corpus replay (`.github/workflows/tests.yml:19-23`).

A second runner confirms it. A gitignored local `.venv/` carries `pytest 9.1.1`, and
`./.venv/bin/python -m pytest tests/ -q` reports **419 passed, 4 skipped, 223 subtests
passed** — 419 + 4 = 423, the same total. `pytest` is declared in no manifest and is absent
from the default interpreter, so on a clean clone only the `unittest` command works
(see `docs/RISKS_XANA.md` R8).

| File | ~Tests | What it pins down |
|---|---|---|
| `tests/test_quality_graph.py` | 26 | Real-corpus load (520 rows), each normalisation rule, measured coverage, **append-only triggers refuse UPDATE/DELETE**, provenance chain, snapshot stability |
| `tests/test_data_layer.py` | 44 | ABI codec incl. int128 sign extension, RPC fallback/pagination, Aave config bit-decoding, Curve discount reproduction, Chainlink `latestAnswer` fallback, evidence-file shape |
| `tests/test_decision.py` | 26 | Frozen thresholds, corpus extrema, H2 regression (34 simultaneous alert hours, −7.17 % supply), boundary semantics recomputed independently with `Decimal`, byte-identical re-runs |
| `tests/test_execution.py` | 44 | Decimal→base-units, exact calldata, receipt mismatch matrix, guard allow/deny, secret masking incl. `repr` |
| `tests/test_policy.py` | 12 | Nominal ALLOW + 7 pre-declared attacks + injection ignored + cumulative cap |
| `tests/test_graph_relations.py` | 22 | 17 groups cover the dataclass once; every kind has a conform record; one test per rejection code |
| `tests/test_graph_catalog.py` | 9 | 34 kinds / 4 families, refs, origin split, token matching |
| `tests/test_graph_pit.py` | 9 | The three query modes + INV-PIT proven four ways |
| `test_evaluation_{loss,calibration,comparators,forecasts,windows}.py` | 12/18/13/17/15 | The six loss properties, KAT vector (BS = REL−RES+UNC = 0.10), McNemar, bootstrap determinism, comparators vs recorded baseline, freeze-gate refusals, the sustained-depeg resolver |
| `tests/test_integrity_reproducibility.py` | 16 | CRLF≡LF digests, portable dossier paths, pinned rebuild via `--generated-at`, **the 855-row Bitstamp window incident**, "≥ 2 venues" is per-hour not an intersection |
| `tests/test_audit.py` | 8 | Dossier self-hash recomputes, no absolute paths, HTML self-contained, UI server routes incl. 503 |
| `tests/test_hardening_review.py` | 15 | Regressions **F03/F05/F07/F08**: missing-series abstention, pipeline halts and skips dependents, non-finite amounts, masking + packaging deny-list |
| `tests/test_demo_kit.py` | 85 | Keccak vectors, append-only journal tamper detection, preflight P1–P12 / drift D1–D10, dry-run runs A–E, audit-packet verifier |
| `tests/test_usdc_episode_2023.py` | 32 | Venue parsers, derived signals reproducing W2-B's own figures (dispersion 870.068 bps), block search against an independent ground-truth sweep |

The suite's character is worth naming: it is heavy on **negative and boundary** evidence —
refusals, mismatch codes, `None` instead of invented numbers, byte-stability, and offline
reproduction of published figures — and light on mocking. Most tests read real committed
artefacts (`corpus/`, `frozen/`, `evidence/`, `fixtures/`) rather than synthetic doubles,
which is what makes them meaningful and also what makes them coupled to the committed files.

**Weak spots I verified myself** (they do not invalidate the suite, but they are not tests):

- `tests/test_decision.py:232` — `assertEqual([], decision["missing_inputs"] if expected ==
  ACTION_RECOMMENDED else [])`. **Both ternary branches are the literal `[]`**, so this is
  `assertEqual([], [])` and can never fail on any data.
- `tests/test_evaluation_loss.py:106` — `assertAlmostEqual(20.0 - 10.0, 100.0 * (1.0 -
  0.90), places=12)`. Pure arithmetic identity; no production function is called, so the
  claimed "bug identity" is never exercised.
- `tests/test_evaluation_calibration.py:97` — `assertLess(mcnemar_exact(5,1),
  mcnemar_exact(4,2) + 1.0)`. Both operands are p-values ≤ 1, so the `+ 1.0` makes the
  inequality vacuous; it does not test the monotonicity the comment claims.
- `tests/test_evaluation_windows.py:36` — asserts nothing directly; it relies on
  `check_no_overlap` not raising. Intentional and documented, but it is an
  absence-of-exception test.
- `tests/test_demo_kit.py:953-960` — the external-library boundary guard matches only the
  substring `"import {module}"`, so `from eth_account import Account` slips through. This is
  not academic: `scripts/demo/setup_chain.py` imports `eth_account` at lines 329, 476, 724,
  1275 and `eth_utils` at 725, while `scripts/demo/__init__.py:14` and
  `scripts/demo/signer.py:6` claim no other module does. I reproduced the guard's logic: it
  passes. See `docs/RISKS_XANA.md` R4.

Two structural notes: `tests/test_graph_pit.py:22` imports `make_record` from
`tests/test_graph_relations.py`, so the two files are coupled; and 11 distinct skip reasons
exist across the suite, all guarded by `skipUnless` or `skipTest`, none hiding a failure.

---

## 7. What this analysis does **not** establish

Stated plainly, because the system's own discipline is to name its gaps:

- **The testnet runs were not re-executed.** `evidence/audit_packets/README.md` documents 5
  on-chain runs (A–E) on Base Sepolia on 2026-10-16, and `docs/demo/SETUP_RESULTS.md`
  documents a 9-transaction Safe 2/3 + Zodiac Roles deployment. I verified the packet's zip
  digest (`sha256sum -c` → `OK`) but did **not** re-read any transaction on-chain, so the
  on-chain claims themselves are unverified by me.
- **`eth-account` is absent here.** The two signer dry-run tests skip, and
  `scripts/demo/setup_chain.py` cannot execute. Its private-API usage
  (`Account._sign_hash`, `Account._recover_hash` at `scripts/demo/setup_chain.py:332,340,1277`) is
  therefore unexercised in this environment and fragile across `eth-account` releases.
- **The page-limit claim is unverified.** The dossier is designed as a "one-page" document
  (`src/orvyren/audit/dossier.py:39`); the committed Markdown is 23 KB. Whether it actually prints to one page
  is a rendering judgement I did not make.
- **French-language procedural claims are not audited.** Several documents assert a threshold
  was "frozen before looking at results" (`src/orvyren/decision/scenarios.py:7-8`, `frozen/README.md`). I can
  verify the constants are hard-coded and that a hash gate exists; I cannot verify the
  *ordering of intention* from the repository.
- **`fixtures/raw_w2a` and `raw_w2b` are 40 archived JSON files** of raw provider responses.
  I read their README and the tests that consume them, not all 40 payloads.
