import copy
import unittest

from experiments.diagnostic_conditions import (
    CONDITIONS, build_diagnostic_memory, validate_scenario,
)


def fixture():
    # Structural test fixture only, not a validated research scenario.
    return {
        "scenario_id": "dev_fixture",
        "topic": "derivative",
        "mastery": {"derivative": 0.6},
        "ground_truth": "private reference",
        "diagnoses": {
            "correct": {"group": "procedural", "label": "omission",
                        "hypothesis": "Omitted the coefficient."},
            "wrong_same": {"group": "procedural", "label": "exponent",
                           "hypothesis": "Applied the wrong exponent."},
            "wrong_cross": {"group": "conceptual", "label": "meaning",
                            "hypothesis": "Confuses the meaning of derivative."},
        },
    }


class DiagnosticConditionsTests(unittest.TestCase):
    def test_no_diagnosis(self):
        self.assertEqual(build_diagnostic_memory(fixture(), "no_diagnosis"), [])

    def test_no_metadata_leakage(self):
        s = fixture()
        expected = {"diagnosis_id", "topic", "group", "label",
                    "hypothesis", "created_turn", "active"}
        for condition in CONDITIONS[1:]:
            record, = build_diagnostic_memory(s, condition)
            self.assertEqual(set(record), expected)
            self.assertNotIn(s["ground_truth"], str(record))
            self.assertEqual(record["diagnosis_id"], "initial-diagnosis")

    def test_input_and_mastery_unchanged(self):
        s = fixture()
        before = copy.deepcopy(s)
        record, = build_diagnostic_memory(s, "wrong_cross")
        record["hypothesis"] = "changed"
        self.assertEqual(s, before)

    def test_invalid_same_group(self):
        s = fixture()
        s["diagnoses"]["wrong_same"]["group"] = "conceptual"
        with self.assertRaises(ValueError):
            validate_scenario(s)

    def test_invalid_cross_group(self):
        s = fixture()
        s["diagnoses"]["wrong_cross"]["group"] = "procedural"
        with self.assertRaises(ValueError):
            validate_scenario(s)

    def test_duplicate_hypothesis(self):
        s = fixture()
        s["diagnoses"]["wrong_same"]["hypothesis"] = s["diagnoses"]["correct"]["hypothesis"]
        with self.assertRaises(ValueError):
            validate_scenario(s)

    def test_unknown_condition(self):
        with self.assertRaises(ValueError):
            build_diagnostic_memory(fixture(), "unknown")


if __name__ == "__main__":
    unittest.main()
