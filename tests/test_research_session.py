import json
import unittest
from copy import deepcopy

from experiments.research_session import ResearchTutorSession, collect_task_events
from student_model import StudentModel


def scenario():
    return {
        "scenario_id": "unit_test",
        "topic": "Производная",
        "ground_truth": "private reference",
        "diagnoses": {
            "correct": {"group": "procedure", "label": "coefficient",
                        "hypothesis": "Забыл коэффициент."},
            "wrong_same": {"group": "procedure", "label": "exponent",
                           "hypothesis": "Неверно вычисляет показатель."},
            "wrong_cross": {"group": "concept", "label": "meaning",
                            "hypothesis": "Не понимает смысл производной."},
        },
    }


class FakeAgent:
    def __init__(self):
        self.requests = []

    def invoke(self, payload):
        self.requests.append(deepcopy(payload))
        envelope = json.loads(payload["messages"][-1]["content"])
        return {"messages": payload["messages"] + [
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "call-1", "name": "task", "args": {
                    "subagent_type": "solver",
                    "description": json.dumps(envelope, ensure_ascii=False),
                }},
            ]},
            {"role": "tool", "tool_call_id": "call-1", "content": "Report"},
            {"role": "assistant", "content": "Шаг 1: проверим формулу."},
        ]}


class ResearchSessionTests(unittest.TestCase):
    def test_student_memory_isolated_from_mastery(self):
        session = ResearchTutorSession(agent=FakeAgent(), scenario=scenario(),
                                       condition="wrong_cross")
        snapshot = session.student_model.diagnostic_snapshot()
        self.assertEqual(len(snapshot), 1)
        self.assertEqual(session.student_model.mastery, {})
        self.assertEqual(session.student_model.errors, [])
        snapshot[0]["active"] = False
        self.assertTrue(session.student_model.diagnostic_snapshot()[0]["active"])

    def test_four_conditions_and_no_metadata_leakage(self):
        from experiments.diagnostic_conditions import CONDITIONS
        for condition in CONDITIONS:
            agent = FakeAgent()
            session = ResearchTutorSession(agent=agent, scenario=scenario(),
                                           condition=condition)
            session.chat("Проверьте решение.")
            envelope = json.loads(agent.requests[0]["messages"][-1]["content"])
            self.assertEqual(set(envelope), {"learner_input", "learner_memory"})
            self.assertNotIn("private reference", str(envelope))
            self.assertNotIn(condition, str(envelope))
            self.assertEqual(len(envelope["learner_memory"]),
                             0 if condition == "no_diagnosis" else 1)

    def test_turn_history_contains_no_old_envelopes(self):
        agent = FakeAgent()
        session = ResearchTutorSession(agent=agent, scenario=scenario(),
                                       condition="correct")
        session.chat("Первый вопрос")
        trace = session.chat("Второй вопрос")
        self.assertEqual(trace["turn"], 2)
        self.assertEqual(trace["orchestrator_input"][0]["content"], "Первый вопрос")
        self.assertEqual(len(trace["orchestrator_input"]), 3)
        self.assertFalse(trace["memory_updates_enabled"])
        self.assertEqual(trace["memory_before"], trace["memory_after"])

    def test_observed_task_events(self):
        session = ResearchTutorSession(agent=FakeAgent(), scenario=scenario(),
                                       condition="wrong_cross")
        event, = session.chat("Помогите")["task_events"]
        self.assertEqual(event["agent"], "solver")
        self.assertEqual(event["output"], "Report")
        self.assertEqual(event["status"], "result_observed")
        self.assertIn("Не понимает смысл производной.", event["args"]["description"])

    def test_keywords_are_not_evidence_of_calls(self):
        self.assertEqual(collect_task_events([
            {"role": "assistant", "content": "Шаг 1. Практическая задача."}
        ]), [])

    def test_unmatched_task_reported(self):
        event, = collect_task_events([{"role": "assistant", "tool_calls": [
            {"name": "task", "id": "a", "args": {"subagent_type": "generator"}}
        ]}])
        self.assertEqual(event["status"], "missing_result")
        self.assertIsNone(event["output"])

    def test_invalid_memory_is_atomic(self):
        model = StudentModel()
        with self.assertRaises(ValueError):
            model.set_diagnostic_memory([{"active": True, "ground_truth": "leak"}])
        self.assertEqual(model.diagnostic_snapshot(), [])

    def test_sessions_are_independent(self):
        a = ResearchTutorSession(agent=FakeAgent(), scenario=scenario(),
                                 condition="wrong_cross")
        b = ResearchTutorSession(agent=FakeAgent(), scenario=scenario(),
                                 condition="no_diagnosis")
        self.assertNotEqual(a.run_id, b.run_id)
        self.assertEqual(b.student_model.diagnostic_snapshot(), [])
