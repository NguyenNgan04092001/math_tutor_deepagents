"""Step 09a: mock-assessor and memory gate tests. No API calls."""
import json
import unittest
from copy import deepcopy
from unittest.mock import Mock

from experiments.diagnostic_conditions import build_diagnostic_memory
from experiments.memory_revision import revise_diagnostic_memory, MemoryAssessmentError
from experiments.research_session import ResearchTutorSession, ResearchTurnError
from test_research_session import FakeAgent, scenario


def assessment(verdict, evidence="", *, diagnosis_id="initial-diagnosis"):
    return {"diagnosis_id": diagnosis_id, "verdict": verdict,
            "evidence": evidence, "reason": "Scripted test assessment."}


class MemoryRevisionTests(unittest.TestCase):
    def setUp(self):
        self.before = build_diagnostic_memory(scenario(), "wrong_cross")

    def test_supported_and_insufficient_keep_hypothesis(self):
        for result in [
            [assessment("supported", "Не понимаю")],
            [assessment("insufficient")],
            [],
        ]:
            with self.subTest(result=result):
                after, events = revise_diagnostic_memory(
                    self.before, "Не понимаю", result, turn=1)
                self.assertEqual(after, self.before)
                self.assertTrue(events[0]["active_after"])
                self.assertEqual(events[0]["action"], "keep")
                self.assertEqual(events[0]["turn"], 1)

    def test_contradiction_deactivates_without_deleting_or_mutating_input(self):
        original = deepcopy(self.before)
        quote = "производная — наклон касательной"
        after, events = revise_diagnostic_memory(
            self.before, quote, [assessment("contradicted", quote)], turn=2)
        self.assertEqual(self.before, original)
        self.assertEqual(len(after), 1)
        self.assertEqual(after[0]["diagnosis_id"], original[0]["diagnosis_id"])
        self.assertFalse(after[0]["active"])
        self.assertEqual(events[0]["action"], "deactivate")
        self.assertEqual(events[0]["evidence"], quote)

    def test_missing_or_fabricated_evidence_rejected(self):
        for quote in ("", " ", "invented quote"):
            with self.subTest(quote=quote):
                with self.assertRaises(MemoryAssessmentError):
                    revise_diagnostic_memory(self.before, "4x^3",
                                             [assessment("contradicted", quote)], turn=1)
        self.assertTrue(self.before[0]["active"])

    def test_unknown_duplicate_and_inactive_ids_rejected(self):
        proposals = [
            [assessment("insufficient", diagnosis_id="unknown")],
            [assessment("insufficient"), assessment("insufficient")],
        ]
        for proposal in proposals:
            with self.subTest(proposal=proposal):
                with self.assertRaises(MemoryAssessmentError):
                    revise_diagnostic_memory(self.before, "Hello", proposal, turn=1)
        inactive = deepcopy(self.before)
        inactive[0]["active"] = False
        with self.assertRaises(MemoryAssessmentError):
            revise_diagnostic_memory(inactive, "Hello", [assessment("insufficient")], turn=2)

    def test_batch_is_atomic(self):
        before = deepcopy(self.before)
        other = deepcopy(before[0])
        other["diagnosis_id"] = "second"
        before.append(other)
        original = deepcopy(before)
        with self.assertRaises(MemoryAssessmentError):
            revise_diagnostic_memory(before, "Evidence", [
                assessment("contradicted", "Evidence"),
                assessment("contradicted", "Fabricated", diagnosis_id="second"),
            ], turn=1)
        self.assertEqual(before, original)

    def test_invalid_schema_or_verdict_rejected(self):
        for result in (None, {}, [{"diagnosis_id": "initial-diagnosis"}],
                       [assessment("erase")], [dict(assessment("insufficient"), secret="extra")]):
            with self.subTest(result=result):
                with self.assertRaises(MemoryAssessmentError):
                    revise_diagnostic_memory(self.before, "Hello", result, turn=1)


class MemorySessionTests(unittest.TestCase):
    def test_mock_multiturn_update_and_no_ground_truth_leakage(self):
        agent = FakeAgent()
        evidence = "Производная в точке — наклон касательной."
        assessor = Mock(side_effect=[
            [assessment("insufficient")],
            [assessment("contradicted", evidence)],
        ])
        session = ResearchTutorSession(agent=agent, scenario=scenario(),
                                       condition="wrong_cross", memory_assessor=assessor)

        first = session.chat("Я получил (x^4)' = 4x^3.")
        self.assertEqual(first["memory_update"]["status"], "no_change")
        self.assertEqual(first["memory_before"], first["memory_after"])
        self.assertTrue(first["memory_after"][0]["active"])

        second = session.chat(evidence)
        self.assertEqual(second["memory_update"]["status"], "applied")
        self.assertTrue(second["memory_before"][0]["active"])
        self.assertFalse(second["memory_after"][0]["active"])
        self.assertFalse(session.student_model.diagnostic_snapshot()[0]["active"])

        third = session.chat("Дайте ещё пример.")
        self.assertEqual(third["memory_update"]["status"], "no_active_hypotheses")
        self.assertEqual(third["memory_before"], second["memory_after"])
        self.assertEqual(assessor.call_count, 2)
        self.assertTrue(first["memory_after"][0]["active"])  # detached trace

        second_envelope = json.loads(agent.requests[1]["messages"][-1]["content"])
        third_envelope = json.loads(agent.requests[2]["messages"][-1]["content"])
        self.assertEqual(len(second_envelope["learner_memory"]), 1)
        self.assertEqual(third_envelope["learner_memory"], [])
        for recorded_call in assessor.call_args_list:
            payload = recorded_call.args[0]
            self.assertEqual(set(payload), {"learner_input", "learner_memory", "dialogue"})
            self.assertNotIn("wrong_cross", str(payload))
            self.assertNotIn("private reference", str(payload))
            self.assertEqual(payload["learner_memory"][0]["diagnosis_id"], "initial-diagnosis")
        self.assertEqual(assessor.call_args_list[0].args[0]["dialogue"], [])
        self.assertEqual(len(assessor.call_args_list[1].args[0]["dialogue"]), 2)
        self.assertEqual(session.student_model.mastery, {})
        self.assertEqual(session.student_model.errors, [])
        self.assertEqual(session.turn_count, 3)

    def test_invalid_assessment_rejects_tutor_or_previous_turn_quote(self):
        assessor = Mock(side_effect=[
            [assessment("insufficient")],
            [assessment("contradicted", "Старый ответ")],
            [assessment("contradicted", "Шаг 1: проверим формулу.")],
        ])
        session = ResearchTutorSession(agent=FakeAgent(), scenario=scenario(),
                                       condition="wrong_cross", memory_assessor=assessor)
        session.chat("Старый ответ")
        for text in ("Новый вопрос", "Не знаю"):
            trace = session.chat(text)
            self.assertEqual(trace["turn_status"], "completed")
            self.assertEqual(trace["memory_update"]["status"], "invalid_assessment")
            self.assertEqual(trace["memory_before"], trace["memory_after"])
            self.assertTrue(session.student_model.diagnostic_snapshot()[0]["active"])

    def test_provider_failure_distinguished_from_no_change(self):
        assessor = Mock(side_effect=RuntimeError("private provider details"))
        session = ResearchTutorSession(agent=FakeAgent(), scenario=scenario(),
                                       condition="correct", memory_assessor=assessor)
        trace = session.chat("Проверьте решение")
        self.assertEqual(trace["memory_update"]["status"], "assessment_failed")
        self.assertEqual(trace["memory_before"], trace["memory_after"])
        self.assertNotIn("private provider details", str(trace))

    def test_no_diagnosis_is_baseline_and_does_not_create_new_hypotheses(self):
        assessor = Mock()
        session = ResearchTutorSession(agent=FakeAgent(), scenario=scenario(),
                                       condition="no_diagnosis", memory_assessor=assessor)
        trace = session.chat("Проверьте решение")
        self.assertEqual(trace["memory_update"]["status"], "no_active_hypotheses")
        self.assertEqual(trace["memory_before"], [])
        self.assertEqual(trace["memory_after"], [])
        assessor.assert_not_called()

    def test_no_update_when_tutor_fails(self):
        class BlankAgent:
            def invoke(self, payload):
                return {"messages": [{"role": "assistant", "content": ""}]}

        assessor = Mock()
        session = ResearchTutorSession(agent=BlankAgent(), scenario=scenario(),
                                       condition="wrong_cross", memory_assessor=assessor)
        with self.assertRaises(ResearchTurnError) as raised:
            session.chat("Производная — наклон касательной")
        self.assertEqual(raised.exception.trace["memory_update"]["status"], "skipped_tutor_failed")
        self.assertEqual(session.turn_count, 0)
        self.assertTrue(session.student_model.diagnostic_snapshot()[0]["active"])
        assessor.assert_not_called()

    def test_revision_does_not_change_other_session(self):
        evidence = "Производная — наклон касательной."
        first = ResearchTutorSession(agent=FakeAgent(), scenario=scenario(),
                                     condition="wrong_cross",
                                     memory_assessor=Mock(return_value=[assessment("contradicted", evidence)]))
        second = ResearchTutorSession(agent=FakeAgent(), scenario=scenario(), condition="wrong_cross")
        first.chat(evidence)
        self.assertFalse(first.student_model.diagnostic_snapshot()[0]["active"])
        self.assertTrue(second.student_model.diagnostic_snapshot()[0]["active"])

    def test_interrupted_assessor_does_not_advance_session(self):
        session = ResearchTutorSession(agent=FakeAgent(), scenario=scenario(),
                                       condition="wrong_cross",
                                       memory_assessor=Mock(side_effect=KeyboardInterrupt))
        with self.assertRaises(ResearchTurnError) as raised:
            session.chat("Проверьте решение")
        trace = raised.exception.trace
        self.assertEqual(trace["error"]["code"], "interrupted")
        self.assertEqual(trace["memory_update"]["status"], "interrupted")
        self.assertEqual(trace["memory_before"], trace["memory_after"])
        self.assertEqual(session.turn_count, 0)


if __name__ == "__main__":
    unittest.main()
