"""Negative and positive controls for the mandatory test inventory itself."""
import unittest

from infra.run_controls import successful, validate_ids


class ControlInventoryTests(unittest.TestCase):
    def test_exact_nonempty_inventory_passes(self):
        validate_ids(["A", "B"], ["B", "A"])
        result = unittest.TestResult()
        result.testsRun = 2
        self.assertTrue(successful(result, 2))

    def test_missing_extra_empty_and_duplicate_controls_rejected(self):
        for expected, actual in [([], []), (["A"], []), (["A"], ["A", "B"]),
                                 (["A", "A"], ["A"]), (["A"], ["A", "A"])]:
            with self.subTest(expected=expected, actual=actual), self.assertRaisesRegex(ValueError, "inventory mismatch"):
                validate_ids(expected, actual)

    def test_incomplete_skipped_or_expected_failure_rejected(self):
        result = unittest.TestResult()
        self.assertFalse(successful(result, 0))
        self.assertFalse(successful(result, 1))
        for field in ("skipped", "expectedFailures", "unexpectedSuccesses", "failures", "errors"):
            with self.subTest(field=field):
                result = unittest.TestResult()
                result.testsRun = 1
                getattr(result, field).append(("synthetic", "test only"))
                self.assertFalse(successful(result, 1))
