import json
import unittest
from copy import deepcopy
from collections import Counter

from experiments.development_dataset import load_development, validate_development, session_inputs
from experiments.diagnostic_conditions import CONDITIONS, build_diagnostic_memory
from experiments.research_session import ResearchTutorSession


class FakeTutor:
    def __init__(self):
        self.payloads = []

    def invoke(self, payload):
        self.payloads.append(deepcopy(payload))
        return {"messages": payload["messages"] + [
            {"role": "assistant", "content": "Проверим решение."}
        ]}


class DevelopmentDatasetTests(unittest.TestCase):
    def setUp(self):
        self.data = load_development()

    def test_group_balance_and_three_turns(self):
        self.assertEqual(len(self.data["scenarios"]), 12)
        self.assertEqual(Counter(s["diagnoses"]["correct"]["group"] for s in self.data["scenarios"]),
                         {"procedure": 4, "concept": 4, "representation": 4})
        self.assertEqual(sum(len(s["turns"]) for s in self.data["scenarios"]), 36)

    def test_reject_reference_and_schema_corruption(self):
        for mutate in (
            lambda d: d.update(split="test"),
            lambda d: d["scenarios"][0]["turns"][0]["reference_evidence"]["correct"].update(evidence="Fabricated"),
            lambda d: d["scenarios"][0]["turns"][0]["reference_evidence"]["correct"].update(evidence=""),
            lambda d: d["scenarios"][0]["turns"][0]["reference_evidence"].pop("wrong_cross"),
            lambda d: d["scenarios"][0]["diagnoses"]["wrong_same"].update(group="concept"),
            lambda d: d["scenarios"][1].update(scenario_id=d["scenarios"][0]["scenario_id"]),
            lambda d: d["scenarios"][0].update(initial_work="not a quote"),
        ):
            corrupted = deepcopy(self.data)
            mutate(corrupted)
            with self.assertRaises(ValueError):
                validate_development(corrupted)

    def test_projection_is_detached_and_agent_gets_only_intended_inputs(self):
        for s in self.data["scenarios"]:
            expected_turns = tuple(t["learner_input"] for t in s["turns"])
            for c in CONDITIONS:
                with self.subTest(scenario=s["scenario_id"], condition=c):
                    config, learner_turns = session_inputs(s)
                    self.assertEqual(set(config), {"scenario_id", "topic", "diagnoses"})
                    self.assertEqual(learner_turns, expected_turns)
                    tutor = FakeTutor()
                    assessor_inputs = []
                    def assessor(payload):
                        assessor_inputs.append(deepcopy(payload))
                        return [{"diagnosis_id": r["diagnosis_id"], "verdict": "insufficient",
                                 "evidence": "", "reason": "Mock only"}
                                for r in payload["learner_memory"]]
                    session = ResearchTutorSession(agent=tutor, scenario=config, condition=c,
                                                   memory_assessor=assessor)
                    memory = build_diagnostic_memory(config, c)
                    for learner in learner_turns:
                        session.chat(learner)
                    self.assertEqual(len(tutor.payloads), 3)
                    for payload, learner in zip(tutor.payloads, expected_turns):
                        envelope = json.loads(payload["messages"][-1]["content"])
                        self.assertEqual(envelope, {"learner_input": learner, "learner_memory": memory})
                    self.assertEqual(len(assessor_inputs), 0 if c == "no_diagnosis" else 3)
                    for payload, learner in zip(assessor_inputs, expected_turns):
                        self.assertEqual(set(payload), {"learner_input", "learner_memory", "dialogue"})
                        self.assertEqual(payload["learner_input"], learner)
                        self.assertEqual(payload["learner_memory"], memory)
                    config["diagnoses"]["correct"]["label"] = "changed"
                    self.assertNotEqual(s["diagnoses"]["correct"]["label"], "changed")


if __name__ == "__main__":
    unittest.main()
