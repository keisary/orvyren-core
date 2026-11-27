#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Measurement model of the price series (finding R3).

A price in USD and a ratio between two stablecoins are two different
quantities. The peg criterion ("more than 1% below 1.00") is stated on the
first and was applied to both, because Binance's series in this corpus is a
USDC/USDT close.

These tests do not decide the question — they pin the two answers so the
decision cannot be made by accident:

  * the frozen default still reproduces the committed evidence (H2 SUPPORTED,
    ACTION_RECOMMENDED), so nothing moves until the team says so;
  * switching the measurement model to absolute-only turns every hypothesis
    INCONCLUSIVE and the decision to INCONCLUSIVE, because only one
    independent venue remains. That is the size of the choice, measured.

Execution: ``python -m unittest discover -s tests -v``
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SRC = os.path.join(REPO, "src")
for candidate in (SRC, REPO):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

from orvyren.decision import scenarios  # noqa: E402
from orvyren.decision.engine import INCONCLUSIVE, run_case  # noqa: E402
from orvyren.decision.scenarios import (ABSOLUTE_PRICE_METRICS,  # noqa: E402
                                        PRICE_METRIC_UNITS, PRICE_METRICS,
                                        RELATIVE_PRICE_METRICS,
                                        SUPPORTED, classify_hypotheses,
                                        load_observations)

CORPUS = os.path.join(REPO, "corpus", "usdc_observations.csv")
WINDOW = ("2023-03-09T00:00:00+00:00", "2023-03-15T00:00:00+00:00")


class TestPriceMetricUnits(unittest.TestCase):
    """Every price metric declares the unit its number is expressed in."""

    def test_every_price_metric_declares_a_unit(self):
        self.assertEqual(set(PRICE_METRICS), set(PRICE_METRIC_UNITS))
        self.assertNotIn(None, PRICE_METRIC_UNITS.values())
        self.assertNotIn("", PRICE_METRIC_UNITS.values())

    def test_absolute_and_relative_partition_the_metrics(self):
        self.assertEqual(
            set(PRICE_METRICS),
            set(ABSOLUTE_PRICE_METRICS) | set(RELATIVE_PRICE_METRICS))
        self.assertEqual(set(), set(ABSOLUTE_PRICE_METRICS) & set(RELATIVE_PRICE_METRICS))
        # The peg reference of 1.00 is a par value in USD: the relative pair is
        # the one metric that must not be in the absolute set.
        self.assertEqual(("close_usdcusdt",), RELATIVE_PRICE_METRICS)
        for metric in ABSOLUTE_PRICE_METRICS:
            self.assertEqual("usd", PRICE_METRIC_UNITS[metric])

    def test_the_relative_pair_is_the_binance_series(self):
        observations = load_observations(CORPUS)
        relative = {o.venue for o in observations
                    if o.metric in RELATIVE_PRICE_METRICS}
        self.assertEqual({"binance"}, relative)


class TestFrozenMeasurementModelIsUnchanged(unittest.TestCase):
    """The default must keep reproducing the committed evidence."""

    @classmethod
    def setUpClass(cls):
        cls.observations = load_observations(CORPUS)

    def test_default_model_reproduces_the_committed_verdicts(self):
        verdicts = classify_hypotheses(self.observations, *WINDOW)
        self.assertEqual(SUPPORTED, verdicts["H2"]["verdict"])
        self.assertEqual(["bitstamp", "binance"],
                         verdicts["H2"]["details"]["independent_venues_present"])
        self.assertTrue(verdicts["H2"]["details"]["concurrent_alerts"])
        self.assertEqual([], verdicts["H2"]["missing_inputs"])

        case = run_case(CORPUS, *WINDOW)
        self.assertEqual("ACTION_RECOMMENDED", case["decision"]["verdict"])
        self.assertIsNotNone(case["decision"]["action"])

    def test_default_and_explicit_false_agree(self):
        implicit = classify_hypotheses(self.observations, *WINDOW)
        explicit = classify_hypotheses(self.observations, *WINDOW,
                                       absolute_peg_only=False)
        self.assertEqual(implicit, explicit)


class TestAbsoluteOnlyMeasurementModel(unittest.TestCase):
    """What the units say the criterion is entitled to use — measured."""

    @classmethod
    def setUpClass(cls):
        cls.observations = load_observations(CORPUS)
        cls.verdicts = classify_hypotheses(cls.observations, *WINDOW,
                                           absolute_peg_only=True)

    def test_only_the_absolute_venue_remains(self):
        details = self.verdicts["H2"]["details"]
        self.assertEqual(["bitstamp"], details["independent_venues_present"])
        self.assertFalse(details["concurrent_alerts"])
        self.assertIn("binance hourly price series (independent venue)",
                      self.verdicts["H2"]["missing_inputs"])

    def test_every_hypothesis_becomes_inconclusive(self):
        for key in ("H1", "H2", "H3"):
            self.assertEqual(INCONCLUSIVE, self.verdicts[key]["verdict"], key)

    def test_the_decision_has_no_action(self):
        case = run_case(CORPUS, *WINDOW, absolute_peg_only=True)
        self.assertEqual(INCONCLUSIVE, case["decision"]["verdict"])
        self.assertIsNone(case["decision"]["action"])

    def test_the_pair_is_not_used_but_still_loaded(self):
        """Excluding the pair hides it from the criterion, not from the corpus."""
        self.assertTrue(scenarios.RELATIVE_PRICE_METRICS)
        relative_rows = [o for o in self.observations
                         if o.metric in RELATIVE_PRICE_METRICS]
        self.assertGreater(len(relative_rows), 0)


if __name__ == "__main__":
    unittest.main()
