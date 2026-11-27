#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Write-path and INV-PIT guards for the evidence graph.

Each test here pins a defect that was found by reading the code and measuring
it, so that fixing it once is enough:

  * **R1** — the 34-kind catalogue and the 17-field validator existed and were
    tested, but no running system consulted them: the pipeline wrote four-field
    relations, any ``kind`` was accepted, and ``graph.catalog`` /
    ``graph.record`` / ``graph.temporal`` were unreachable from every entry
    point. The tests below check that the catalogue is enforced *at insert
    time*, that a non-conforming record writes nothing, and that the three
    modules are now in the import closure of the decision stage.
  * **R2** — INV-PIT was documented as an invariant of the decision engine and
    imported only by a test. The decision record now carries a PIT audit of its
    own input, and ``strict_pit`` can refuse the run.

Execution: ``python -m unittest discover -s tests -v``
"""

import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SRC = os.path.join(REPO, "src")
for candidate in (SRC, REPO):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

import run_quality  # noqa: E402
from orvyren.decision.engine import run_case  # noqa: E402
from orvyren.decision.scenarios import load_observations  # noqa: E402
from orvyren.graph.catalog import RELATION_CATALOG  # noqa: E402
from orvyren.graph.models import Claim, Hypothesis, Relation, Source  # noqa: E402
from orvyren.graph.record import RelationRecord, validate_relation_record  # noqa: E402
from orvyren.graph.store import (GraphStore, RelationRecordRejected,  # noqa: E402
                                 RelationRejected)
from orvyren.graph.temporal import (PitViolation, pit_at,  # noqa: E402
                                   pit_violations)

CORPUS = os.path.join(REPO, "corpus", "usdc_observations.csv")
WINDOW = ("2023-03-09T00:00:00+00:00", "2023-03-15T00:00:00+00:00")
SYSTEM_TIME = "2026-10-14T12:00:00+00:00"


def supporting_record(relation_id="rel-test", **overrides):
    """A conforming SUPPORTS record; ``overrides`` intentionally break it."""
    spec = RELATION_CATALOG["SUPPORTS"]
    fields = dict(
        relation_id=relation_id,
        family=spec.family,
        kind="SUPPORTS",
        src="claim-a",
        dst="H1",
        src_kind="CLAIM",
        dst_kind="HYPOTHESE",
        mechanism=run_quality.SUPPORT_MECHANISM,
        sign_prior="+",
        epistemic_status="STATISTICAL",
        lifecycle="ACTIVE",
        validation_status="PENDING",
        revision=1,
        inserted_at=SYSTEM_TIME,
        provenance_refs=("obs-1",),
        source_family_id="corpus:usdc_observations.csv",
        extract_method="RULE",
        confidence=1.0,
        payload={},
    )
    fields.update(overrides)
    return RelationRecord(**fields)


class TestCatalogueIsEnforcedOnTheWritePath(unittest.TestCase):
    """R1 — an unknown relation kind can no longer reach the graph."""

    def test_unknown_kind_is_refused_and_nothing_is_written(self):
        with GraphStore(":memory:") as store:
            with self.assertRaises(RelationRejected) as caught:
                store.insert_relation(Relation(id="rel-bad", src="a", dst="b",
                                               kind="supports_nothing_like"))
            self.assertIn("E_KIND_UNKNOWN", caught.exception.codes)
            self.assertEqual(store.current_row_count("relations"), 0)

    def test_legacy_lowercase_kind_still_resolves_to_the_catalogue(self):
        """The pipeline's historical vocabulary must keep working."""
        with GraphStore(":memory:") as store:
            store.insert_relation(Relation(id="rel-ok", src="claim-a", dst="H1",
                                           kind="supports"))
            self.assertEqual(store.current_row_count("relations"), 1)

    def test_empty_endpoint_is_refused(self):
        with GraphStore(":memory:") as store:
            with self.assertRaises(RelationRejected) as caught:
                store.insert_relation(Relation(id="rel-empty", src="", dst="H1",
                                               kind="supports"))
            self.assertIn("E_SRC_EMPTY", caught.exception.codes)

    def test_every_catalogue_kind_is_accepted_case_insensitively(self):
        with GraphStore(":memory:") as store:
            for index, kind in enumerate(sorted(RELATION_CATALOG)):
                store.insert_relation(Relation(id="rel-%d" % index, src="a",
                                               dst="b", kind=kind.lower()))
            self.assertEqual(store.current_row_count("relations"),
                             len(RELATION_CATALOG))


class TestRelationRecordWritePath(unittest.TestCase):
    """R1 — the 17-field record is persisted and validated, not just specified."""

    def test_conforming_record_round_trips(self):
        record = supporting_record()
        self.assertEqual((), validate_relation_record(record))
        with GraphStore(":memory:") as store:
            store.insert_relation_record(record)
            stored = store.all_relation_records()
            self.assertEqual(len(stored), 1)
            self.assertEqual(stored[0].kind, "SUPPORTS")
            self.assertEqual(stored[0].relation_id, "rel-test")
            self.assertEqual(stored[0].provenance_refs, ("obs-1",))
            self.assertEqual(stored[0].inserted_at, SYSTEM_TIME)
            # The summary row is mirrored so the legacy read paths keep working.
            self.assertEqual(store.current_row_count("relations"), 1)
            mirrored = store.connection.execute(
                "SELECT kind FROM relations").fetchone()
            self.assertEqual(mirrored["kind"], "supports")

    def test_nonconforming_record_writes_nothing(self):
        record = supporting_record(mechanism="")  # E_MECHANISM_LABEL
        with GraphStore(":memory:") as store:
            with self.assertRaises(RelationRecordRejected) as caught:
                store.insert_relation_record(record)
            self.assertIn("E_MECHANISM_LABEL", caught.exception.codes)
            self.assertEqual(store.current_row_count("relation_records"), 0)
            self.assertEqual(store.current_row_count("relations"), 0)

    def test_pipeline_records_are_conforming(self):
        """The records the quality stage builds pass the validator."""
        claims = [
            Claim(id="claim-a", text="text a", refs=["obs-1"],
                  created_at=SYSTEM_TIME),
            Claim(id="claim-b", text="text b", refs=["obs-2", "obs-3"],
                  created_at=SYSTEM_TIME),
        ]
        hypothesis = Hypothesis(id="H1", statement="s", state="UNDER_TEST",
                                criteria_support=["x"], criteria_refute=["y"])
        records = run_quality.build_relation_records(claims, hypothesis,
                                                     SYSTEM_TIME)
        self.assertEqual(len(records), 2)
        for record in records:
            self.assertEqual((), validate_relation_record(record),
                             "record %s is not catalogue-conforming" % record.relation_id)
            self.assertEqual(record.kind, "SUPPORTS")
            self.assertEqual(record.src_kind, "CLAIM")
        with GraphStore(":memory:") as store:
            for record in records:
                store.insert_relation_record(record)
            self.assertEqual(store.current_row_count("relation_records"), 2)


class TestGraphBuildIsReproducible(unittest.TestCase):
    """Pinned system times make the snapshot hash independent of the run."""

    def _build(self):
        with GraphStore(":memory:") as store:
            store.insert_source(
                Source(id="s1", name="n", endpoint="e", retrieved_at=SYSTEM_TIME,
                       limits="l"),
                inserted_at=SYSTEM_TIME)
            store.insert_claim(
                Claim(id="claim-a", text="t", refs=["obs-1"],
                      created_at=SYSTEM_TIME),
                inserted_at=SYSTEM_TIME)
            store.insert_hypothesis(
                Hypothesis(id="H1", statement="s", state="UNDER_TEST",
                           criteria_support=["x"], criteria_refute=["y"]),
                inserted_at=SYSTEM_TIME)
            store.insert_relation_record(supporting_record())
            return store.snapshot()

    def test_two_builds_share_a_snapshot_hash(self):
        first = self._build()
        second = self._build()
        self.assertEqual(first["hash"], second["hash"])
        self.assertEqual(first["counts"], second["counts"])


class TestInvPitGuardsARuntimeDecision(unittest.TestCase):
    """R2 — INV-PIT is consulted by the decision engine, not only by a test."""

    def test_lookahead_rows_are_counted(self):
        entries = [("bitstamp", "2026-10-14T15:44:29+00:00"),
                   ("binance", "2026-10-14T15:40:00+00:00"),
                   ("old", "2023-03-10T00:00:00+00:00")]
        audit = pit_violations(entries, "2023-03-15T00:00:00+00:00")
        self.assertFalse(audit["clean"])
        self.assertEqual(audit["rows"], 3)
        self.assertEqual(audit["violating_rows"], 2)
        self.assertEqual(audit["violating_labels"], {"binance": 1, "bitstamp": 1})
        self.assertEqual(audit["max_system_time"], "2026-10-14T15:44:29+00:00")

    def test_clean_audit_when_every_row_was_known_in_time(self):
        audit = pit_violations([("bitstamp", "2023-03-14T00:00:00+00:00")],
                               "2023-03-15T00:00:00+00:00")
        self.assertTrue(audit["clean"])
        self.assertEqual(audit["violating_rows"], 0)

    def test_unparsable_system_time_is_not_a_violation(self):
        audit = pit_violations([("bitstamp", ""), ("binance", "not-a-date")],
                               "2023-03-15T00:00:00+00:00")
        self.assertTrue(audit["clean"])
        self.assertEqual(audit["rows"], 2)
        self.assertIsNone(audit["max_system_time"])

    def test_decision_record_carries_its_pit_audit(self):
        case = run_case(CORPUS, WINDOW[0], WINDOW[1])
        pit = case["pit"]
        self.assertEqual(pit["discipline"], "corpus-digest")
        self.assertEqual(pit["as_of"], "2023-03-15T00:00:00+00:00")
        # The archived corpus was collected in 2026 for a 2023 episode: every
        # row is look-ahead relative to the decision instant, and the record now
        # says so instead of leaving it implicit.
        observed = load_observations(CORPUS)
        self.assertEqual(pit["rows"], len(observed))
        self.assertEqual(pit["violating_rows"], len(observed))
        self.assertFalse(pit["clean"])

    def test_strict_pit_refuses_the_run(self):
        with self.assertRaises(PitViolation) as caught:
            run_case(CORPUS, WINDOW[0], WINDOW[1], strict_pit=True)
        self.assertEqual(caught.exception.details["violating_rows"],
                         caught.exception.details["rows"])

    def test_graph_records_can_be_queried_point_in_time(self):
        """pit_at is fed from the store, so the two paths are connected."""
        with GraphStore(":memory:") as store:
            store.insert_relation_record(
                supporting_record(valid_from="2023-03-01T00:00:00+00:00",
                                  valid_to="2023-04-01T00:00:00+00:00"),
                inserted_at="2023-03-05T00:00:00+00:00")
            records = store.all_relation_records()
            self.assertEqual(len(pit_at(records, "2023-03-10T00:00:00+00:00")), 1)
            self.assertEqual(len(pit_at(records, "2023-04-02T00:00:00+00:00")), 0)
            self.assertEqual(len(pit_at(records, "2023-03-02T00:00:00+00:00")), 0)


class TestModulesReachableFromThePipeline(unittest.TestCase):
    """The import-graph check R1 asked for: nothing lives in a test-only island."""

    def test_catalogue_validator_and_temporal_are_in_the_decision_closure(self):
        code = (
            "import sys;"
            "sys.path.insert(0, %r);"
            "import orvyren.decision.engine;"
            "import orvyren.graph.store;"
            "print(sorted(m for m in ('orvyren.graph.catalog',"
            "'orvyren.graph.record','orvyren.graph.temporal')"
            " if m in sys.modules))" % SRC
        )
        result = subprocess.run([sys.executable, "-c", code],
                                capture_output=True, text=True, check=True)
        self.assertIn("orvyren.graph.catalog", result.stdout)
        self.assertIn("orvyren.graph.record", result.stdout)
        self.assertIn("orvyren.graph.temporal", result.stdout)


class TestCapturedOutputLeaksNoAbsolutePath(unittest.TestCase):
    """R7 — the tracked summary must not carry a developer's paths."""

    def test_scrub_paths_relativises_local_and_foreign_roots(self):
        import run_pipeline
        local = os.path.join(REPO, "evidence", "x.json")
        foreign = "/home/unoriginaldude14/CALLY PARK/Ai/ecole/fintechathon/orvyren-core/evidence/y.json"
        # The origin is the decoy: neither a local username nor a home path may
        # survive scrubbing, but a URL must be left alone.
        text = ("written: %s\nforeign: %s\nurl: https://github.com/keisary/orvyren-core"
                % (local, foreign))
        scrubbed = run_pipeline.scrub_paths(text)
        self.assertNotIn(os.path.dirname(REPO), scrubbed)
        self.assertNotIn("unoriginaldude14", scrubbed)
        self.assertIn("evidence/x.json", scrubbed)
        self.assertIn("https://github.com/keisary/orvyren-core", scrubbed)

    def test_committed_summary_has_no_absolute_paths(self):
        path = os.path.join(REPO, "evidence", "pipeline_summary.json")
        if not os.path.exists(path):
            self.skipTest("summary not built yet")
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        self.assertNotIn("/home/", text)
        self.assertNotIn(os.path.expanduser("~"), text)


if __name__ == "__main__":
    unittest.main()
