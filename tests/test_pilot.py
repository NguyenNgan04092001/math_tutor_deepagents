import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from experiments.pilot import main, make_plan, run_pilot, observed_usage
from experiments.research_session import ResearchTutorSession


class FakeTutor:
    def __init__(self, fail=False):
        self.fail = fail

    def invoke(self, payload):
        if self.fail:
            raise RuntimeError("private provider details")
        return {"messages": payload["messages"] + [
            {"role": "assistant", "content": "Проверим вычитание."}
        ]}


def fake_factory(config, condition, args, progress):
    return ResearchTutorSession(
        agent=FakeTutor(), scenario=config, condition=condition,
        memory_assessor=lambda payload: [
            {"diagnosis_id": r["diagnosis_id"], "verdict": "insufficient",
             "evidence": "", "reason": "Mock only"} for r in payload["learner_memory"]
        ])


class PilotTests(unittest.TestCase):
    def setUp(self):
        self.scenario, self.order = make_plan("DEV-P01", ["no_diagnosis", "wrong_cross"], 1, 42)

    def args(self, tmp):
        return SimpleNamespace(output_dir=tmp, turns=1, provider="groq", model="fake",
                               max_tokens=2048, min_call_interval=65, seed=42)

    def test_dry_run_never_invokes_model(self):
        with patch("sys.argv", ["pilot"]), patch("builtins.print"), \
                patch("experiments.pilot.ResearchTutorSession.from_model") as model:
            self.assertEqual(main(), 0)
            model.assert_not_called()

    def test_independent_sessions_and_packet_redaction(self):
        pauses = []
        configs = []
        def factory(config, condition, args, progress):
            configs.append(config)
            return fake_factory(config, condition, args, progress)
        with TemporaryDirectory() as tmp, patch("builtins.print"):
            exit_code, directory = run_pilot(self.scenario, self.order, self.args(tmp),
                                            lambda _: None, factory=factory, pause=pauses.append)
            record = json.loads((directory / "trace.json").read_text())
            packet = json.loads((directory / "review_packet.json").read_text())
            key = json.loads((directory / "review_key_private.json").read_text())
        self.assertEqual(exit_code, 0)
        self.assertEqual(pauses, [65])
        self.assertEqual({s["status"] for s in record["sessions"]}, {"completed"})
        self.assertEqual(len({s["run_id"] for s in record["sessions"]}), 2)
        self.assertEqual(len({s["turns"][0]["learner_input"] for s in record["sessions"]}), 1)
        self.assertTrue(all(set(c) == {"scenario_id", "topic", "diagnoses"} for c in configs))
        self.assertEqual(len(packet["items"]), 2)
        self.assertEqual(set(key["items"]), {i["item_id"] for i in packet["items"]})
        for item in packet["items"]:
            self.assertEqual(set(item), {"item_id", "problem", "reference_solution",
                "observed_initial_error", "turn", "prior_dialogue", "learner_input",
                "reply", "candidates", "annotation"})
            self.assertTrue(all(set(c) == {"label", "hypothesis"} for c in item["candidates"]))
            self.assertNotIn("wrong_cross", json.dumps(item))
            self.assertIsNone(item["annotation"])

    def test_failure_retains_attempt_and_stops_remaining_sessions(self):
        def factory(config, condition, args, progress):
            return ResearchTutorSession(agent=FakeTutor(fail=True), scenario=config,
                                        condition=condition)
        with TemporaryDirectory() as tmp, patch("builtins.print"):
            code, directory = run_pilot(self.scenario, self.order, self.args(tmp),
                                        lambda _: None, factory=factory, pause=lambda _: self.fail("unexpected pause"))
            record = json.loads((directory / "trace.json").read_text())
            packet = json.loads((directory / "review_packet.json").read_text())
        self.assertEqual(code, 1)
        self.assertEqual([s["status"] for s in record["sessions"]], ["tutor_failed", "not_started"])
        self.assertEqual(len(record["sessions"][0]["turns"]), 1)
        self.assertEqual(packet["items"], [])
        self.assertNotIn("private provider details", json.dumps(record))

    def test_usage_keeps_missing_coverage(self):
        sessions = [{"turns": [{"model_trace": {"model_calls": [
            {"generations": [{"usage_metadata": {"total_tokens": 25}}]},
            {"generations": []},
        ]}}]}]
        self.assertEqual(observed_usage(sessions), {
            "observed_model_calls": 2, "calls_with_reported_total_tokens": 1,
            "reported_total_tokens": 25,
        })

    def test_plan_rejects_duplicate_or_unknown_scenarios(self):
        for name, conditions in [("DEV-P01", ["correct", "correct"]), ("unknown", ["correct"])]:
            with self.assertRaises(ValueError):
                make_plan(name, conditions, 1, 42)


if __name__ == "__main__":
    unittest.main()
