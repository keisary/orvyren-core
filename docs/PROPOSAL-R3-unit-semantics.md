# Proposal — unit semantics of the price series (finding R3)

**Status: open, awaiting a team decision.** The code on branch
`xana/r3-relative-pair` adds a switch, not a new default. Nothing in
`evidence/` changes until someone decides.

**Verified state:** branch `xana/r3-relative-pair` off `950dc11`, CPython 3.14.7.
Suite: **432 tests, 4 skipped, 0 failures** (423 before, +9 new). The committed
`evidence/decision_usdc-2023-03.json` is still reproduced exactly by the default
path (checked structurally: `run_case(...) == committed record`).

---

## 1. What the code does today

`decision/scenarios.py` treats three metrics as one price series:

```python
PRICE_METRICS = ("price_usd", "close_usd", "close_usdcusdt")
```

`_price_series` selects any of them, `deviation_pct` measures distance below
`PEG_REFERENCE = 1.0`, and `deviation_exceeds(value, 1.0)` decides whether a
row is an alert. Both `INDEPENDENT_VENUES` (`bitstamp`, `binance`) feed H1, H2
and H3 through that path.

The quality layer, the corpus README and the source catalogue all say the
Binance series is a **ratio between two stablecoins** — a relative dislocation,
not an absolute price:

* `quality/normalize.py:57` — `"close_usdcusdt": "usdc_per_usdt"`
* `run_quality.py:55-57` — "measures the price against another stablecoin, i.e.
  a relative dislocation, not an absolute one"
* `corpus/README.md:26` — an exchange price and an aggregator price are not two
  independent proofs by construction; the comparison measures the differences
  **between venues**.

The decision layer discards that distinction. In March 2023 USDT itself was
off peg, so a USDC/USDT close near 1.00 is as consistent with USDC being broken
as with USDT being broken — which is precisely the attribution H2 claims to
make ("broad stress on asset **or issuer**").

## 2. What the switch does

```python
PRICE_METRIC_UNITS = {"price_usd": "usd",
                      "close_usd": "usd",
                      "close_usdcusdt": "usdc_per_usdt"}
ABSOLUTE_PRICE_METRICS = ("price_usd", "close_usd")
RELATIVE_PRICE_METRICS = ("close_usdcusdt",)
```

* `classify_hypotheses(..., absolute_peg_only=False)` — unchanged default.
* `classify_hypotheses(..., absolute_peg_only=True)` — the peg criteria see only
  the USD-unit series; the ratio stays in the corpus and stays available as
  cross-venue dispersion.
* `run_case(..., absolute_peg_only=...)` and `run_decision.py
  --absolute-peg-only` expose the same switch from the CLI.

## 3. The two answers, measured on the real corpus

Same corpus, same window (`2023-03-09 → 2023-03-15`), same code path — only
the measurement model differs:

| | default (ratio scored as absolute) | `--absolute-peg-only` |
|---|---|---|
| H1 local liquidity perturbation | REFUTED | **INCONCLUSIVE** |
| H2 broad stress on asset or issuer | **SUPPORTED** | **INCONCLUSIVE** |
| H3 data or market artifact | REFUTED | **INCONCLUSIVE** |
| independent venues with alerts | `bitstamp`, `binance` | `bitstamp` only |
| simultaneous alert hours | 34 | 0 |
| `missing_inputs` | — | `binance hourly price series (independent venue)` |
| decision | **ACTION_RECOMMENDED** (transfer 100 USDC) | **INCONCLUSIVE**, action `null` |

The decisive number is the last row: with the units respected, the corpus holds
**one** independent absolute-price venue. "At least two independent venues" is
satisfied only by counting a stablecoin-vs-stablecoin ratio as an independent
USD price. Removing the ratio does not shrink the alert count from 34 to 17 — it
removes all 34, because simultaneity needs two venues and one remains.

## 4. Why this is a team decision, not a merge

Both answers are defensible as engineering; they are not both defensible as
*claims*:

* Option A (keep the default, document it): the deliverable keeps its
  ACTION_RECOMMENDED decision, and the committed rationale must stop saying the
  ratio is a price "below peg" on an independent venue. Cheapest, honest if
  stated plainly in the dossier.
* Option B (make absolute-only the default): the demonstration decision becomes
  INCONCLUSIVE. Defensible — the engine then refuses to act on evidence that
  does not meet its own criterion, which is the behaviour `engine.py` rule 4 is
  written to have ("the engine never guesses") — but it changes the headline
  result of the submission.
* Option C (collect a second absolute venue): fixes the input instead of the
  model. Any exchange with a USDC/USD or USDC/EUR book inside the window would
  restore two independent absolute venues, and both models would then be
  evaluable. This is the only option that leaves the project with more evidence
  rather than less.

## 5. What I did not do

* Did not change the default, did not regenerate any artefact, did not touch
  `FREEZE_V2.md`.
* Did not build the USDT-reference conversion (`USDC/USDT × USDT/USD`). It would
  need a USDT price series that this corpus does not contain, so it cannot be
  evaluated here and would be a number without provenance.
* Did not estimate which option the competition submission should take. That
  depends on how the deliverable is scored, which is the team's call.
