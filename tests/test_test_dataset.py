import unittest
from collections import Counter
from copy import deepcopy
from experiments.development_dataset import load_development, session_inputs
from experiments.test_dataset import load_test, validate_test
from experiments.diagnostic_conditions import CONDITIONS, build_diagnostic_memory


class HeldOutDatasetTests(unittest.TestCase):
    def setUp(self):
        self.data = load_test()

    def test_balance_and_horizon(self):
        scenarios = self.data["scenarios"]
        self.assertEqual(len(scenarios), 6)
        self.assertEqual(Counter(s["diagnoses"]["correct"]["group"] for s in scenarios),
                         {"procedure": 2, "concept": 2, "representation": 2})
        self.assertTrue(all(len(s["turns"]) == 3 for s in scenarios))
        timing = {next((n for n, t in enumerate(s["turns"], 1)
                        if t["reference_evidence"][c]["verdict"] == "contradicted"), None)
                  for s in scenarios for c in ("wrong_same", "wrong_cross")}
        self.assertEqual(timing, {1, 2, 3, None})

    def test_separation_and_schema(self):
        for mutate in (
            lambda d: d.update(split="development"),
            lambda d: d["scenarios"][0].update(problem=load_development()["scenarios"][0]["problem"]),
            lambda d: d["scenarios"][0]["turns"][0]["reference_evidence"]["correct"].update(evidence="fake"),
            lambda d: d["scenarios"][0]["turns"][1].update(learner_input=load_development()["scenarios"][0]["turns"][1]["learner_input"]),
            lambda d: d["scenarios"][0]["diagnoses"]["wrong_cross"].update(group="procedure"),
        ):
            corrupted = deepcopy(self.data)
            mutate(corrupted)
            with self.assertRaises(ValueError):
                validate_test(corrupted)

    def test_project_only_agent_inputs(self):
        for s in self.data["scenarios"]:
            config, turns = session_inputs(s)
            self.assertEqual(set(config), {"scenario_id", "topic", "diagnoses"})
            self.assertEqual(turns, tuple(t["learner_input"] for t in s["turns"]))
            for c in CONDITIONS:
                memory = build_diagnostic_memory(config, c)
                self.assertEqual(len(memory), int(c != "no_diagnosis"))
                if memory:
                    self.assertEqual(set(memory[0]), {"diagnosis_id", "topic", "group", "label", "hypothesis", "created_turn", "active"})
                    self.assertEqual(memory[0]["label"], s["diagnoses"][c]["label"])
            config["diagnoses"]["correct"]["label"] = "changed"
            self.assertNotEqual(s["diagnoses"]["correct"]["label"], "changed")


if __name__ == "__main__":
    unittest.main()
