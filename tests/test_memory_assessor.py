"""Step 09b wiring and protocol tests, using fake model responses only."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from experiments import memory_smoke
from experiments.memory_assessor import ModelMemoryAssessor, parse_assessment_message
from experiments.memory_revision import MemoryAssessmentError
from experiments.model_trace import ModelTraceRecorder
from experiments.research_session import ResearchTutorSession


def response(payload=None, *, content=None, finish="stop", calls=None):
    if content is None:
        content = json.dumps(payload, ensure_ascii=False)
    return SimpleNamespace(type="ai", content=content, tool_calls=calls or [],
                           response_metadata={"finish_reason": finish,
                                              "model_name": "fake-model"},
                           usage_metadata=None)


def proposal(verdict, evidence=""):
    return {"assessments": [{"diagnosis_id": "initial-diagnosis",
                            "verdict": verdict, "evidence": evidence,
                            "reason": "Scripted test proposal"}]}


class CallbackModel:
    """Fake chat model that exposes the same callback path as a real model."""
    def __init__(self, replies):
        self.replies = iter(replies)
        self.requests = []

    def invoke(self, messages, config):
        self.requests.append(messages)
        recorder, = config["callbacks"]
        run_id = f"assess-{len(self.requests)}"
        observed = [SimpleNamespace(type=m["role"], content=m["content"],
                                    tool_calls=[]) for m in messages]
        recorder.on_chat_model_start(None, [observed], run_id=run_id,
                                     metadata=config["metadata"])
        result = next(self.replies)
        recorder.on_llm_end(SimpleNamespace(generations=[[SimpleNamespace(message=result)]],
                                            llm_output={"model_name": "fake-model"}),
                            run_id=run_id)
        return result


def make_session(model):
    return ResearchTutorSession(
        agent=memory_smoke.ScriptedTutor(), scenario=memory_smoke.SCENARIO,
        condition="wrong_cross", trace_factory=ModelTraceRecorder,
        memory_assessor_factory=lambda recorder: ModelMemoryAssessor(model, recorder),
    )


class AssessorTests(unittest.TestCase):
    def test_strict_json_and_text_blocks(self):
        expected = proposal("insufficient")["assessments"]
        self.assertEqual(parse_assessment_message(response(proposal("insufficient"))), expected)
        self.assertEqual(parse_assessment_message(response(content=[
            {"type": "reasoning", "text": "not public"},
            {"type": "text", "text": json.dumps(proposal("insufficient"))},
        ])), expected)

    def test_reject_truncated_wrong_wrapper_and_tool_call(self):
        for message in (
            response(proposal("contradicted", "quote"), finish="length"),
            response(content="not JSON"),
            response(content=""),
            response(content='{"assessments":[],"assessments":[]}'),
            response({"assessments": [], "extra": True}),
            response({"assessments": "invalid"}),
            response({"assessments": []}, calls=[{"name": "task"}]),
        ):
            with self.subTest(message=message):
                with self.assertRaises(MemoryAssessmentError):
                    parse_assessment_message(message)

    def test_input_is_exactly_the_approved_payload(self):
        model = Mock()
        model.invoke.return_value = response(proposal("insufficient"))
        marker = object()
        assessor = ModelMemoryAssessor(model, marker)
        payload = {"learner_input": "Question", "learner_memory": [], "dialogue": []}
        assessor(payload)
        args, kwargs = model.invoke.call_args
        self.assertEqual(json.loads(args[0][1]["content"]), payload)
        self.assertEqual(kwargs["config"]["callbacks"], [marker])
        self.assertEqual(kwargs["config"]["metadata"]["research_role"], "memory_assessor")
        with self.assertRaises(MemoryAssessmentError):
            assessor(dict(payload, condition="wrong_cross"))
        self.assertNotIn("response_format", kwargs)
        self.assertEqual(kwargs["config"]["metadata"]["assessment_response_format"], "prompt_only")

    def test_groq_json_mode_is_requested_without_changing_payload(self):
        model = Mock()
        model.invoke.return_value = response(proposal("insufficient"))
        payload = {"learner_input": "Question", "learner_memory": [], "dialogue": []}
        assessor = ModelMemoryAssessor(model, json_mode=True)
        assessor(payload)
        args, kwargs = model.invoke.call_args
        self.assertEqual(kwargs["response_format"], {"type": "json_object"})
        self.assertEqual(kwargs["config"]["metadata"]["assessment_response_format"], "json_object")
        self.assertEqual(json.loads(args[0][1]["content"]), payload)

    def test_invalid_latex_escape_rejected_but_valid_json_preserves_evidence(self):
        malformed = r'{"assessments":[{"diagnosis_id":"initial-diagnosis","verdict":"supported","evidence":"x^3","reason":"Missing factor in \(x^3\)."}]}'
        with self.assertRaisesRegex(MemoryAssessmentError, "assessment_invalid_json"):
            parse_assessment_message(response(content=malformed))
        correct = proposal("supported", r"\(x^3\)")
        self.assertEqual(parse_assessment_message(response(correct)), correct["assessments"])

    def test_multiturn_assessor_factory_and_trace_ids(self):
        quote = "Производная функции в точке — это мгновенная скорость изменения функции"
        model = CallbackModel([
            response(proposal("insufficient")),
            response(proposal("contradicted", quote)),
        ])
        session = make_session(model)
        first, second, third = [session.chat(text) for text in memory_smoke.LEARNER_TURNS]
        self.assertEqual(first["memory_update"]["status"], "no_change")
        self.assertEqual(second["memory_update"]["status"], "applied")
        self.assertEqual(third["memory_update"]["status"], "no_active_hypotheses")
        self.assertEqual(len(model.requests), 2)
        for trace in (first, second):
            call, = trace["model_trace"]["model_calls"]
            self.assertEqual(call["agent_role"], "memory_assessor")
            self.assertEqual(call["generations"][0]["content_state"], "nonempty")
            self.assertEqual(trace["task_events"], [])
            payload = json.loads(call["input_messages"][0][-1]["content"])
            self.assertEqual(payload, trace["memory_update"]["assessment_input"])
            self.assertEqual(payload["learner_memory"][0]["diagnosis_id"], "initial-diagnosis")
            self.assertNotIn("wrong_cross", str(payload))
        self.assertEqual(third["model_trace"]["model_calls"], [])
        self.assertEqual(json.loads(third["orchestrator_input"][-1]["content"])["learner_memory"], [])

    def test_invalid_assessor_output_preserves_memory_and_trace(self):
        session = make_session(CallbackModel([response(content="bad JSON")]))
        trace = session.chat(memory_smoke.LEARNER_TURNS[0])
        self.assertEqual(trace["memory_update"]["status"], "invalid_assessment")
        self.assertEqual(trace["memory_update"]["error"]["code"], "assessment_invalid_json")
        self.assertEqual(trace["memory_before"], trace["memory_after"])
        self.assertEqual(trace["model_trace"]["model_calls"][0]["generations"][0]["content"], "bad JSON")

    def test_smoke_saves_three_turns_and_labels_scripted_tutor(self):
        quote = "Производная функции в точке — это мгновенная скорость изменения функции"
        session = make_session(CallbackModel([
            response(proposal("insufficient")), response(proposal("contradicted", quote))
        ]))
        with TemporaryDirectory() as tmp:
            with patch.object(memory_smoke, "_make_session", return_value=session), \
                 patch("sys.argv", ["memory_smoke", "--model", "fake", "--output-dir", tmp]), \
                 patch("builtins.print"):
                self.assertEqual(memory_smoke.main(), 0)
            saved = json.loads((Path(tmp) / (session.run_id + ".json")).read_text())
        self.assertTrue(saved["tutor_is_scripted"])
        self.assertEqual(saved["assessor_response_format"], "json_object")
        self.assertEqual(saved["purpose"], "technical_memory_smoke_not_research_data")
        self.assertEqual(len(saved["turns"]), 3)
        self.assertEqual(saved["turns"][2]["memory_update"]["status"], "no_active_hypotheses")

    def test_smoke_stops_on_invalid_assessment_and_retains_prior_turn(self):
        session = make_session(CallbackModel([
            response(proposal("insufficient")), response(content="bad JSON")
        ]))
        with TemporaryDirectory() as tmp:
            with patch.object(memory_smoke, "_make_session", return_value=session), \
                 patch("sys.argv", ["memory_smoke", "--model", "fake", "--output-dir", tmp]), \
                 patch("builtins.print"):
                self.assertEqual(memory_smoke.main(), 1)
            saved = json.loads((Path(tmp) / (session.run_id + ".json")).read_text())
        self.assertEqual(len(saved["turns"]), 2)
        self.assertEqual(saved["turns"][0]["memory_update"]["status"], "no_change")
        self.assertEqual(saved["turns"][1]["memory_update"]["status"], "invalid_assessment")

    def test_resume_full_smoke_preserves_prefix_and_source(self):
        original = make_session(CallbackModel([
            response(proposal("insufficient")), response(content="bad JSON")
        ]))
        quote = "Производная функции в точке — это мгновенная скорость изменения функции"
        resumed = make_session(CallbackModel([response(proposal("contradicted", quote))]))
        # Fake tutor for the full-mode wiring test; live models are not called.
        resumed.agent.turn = 1
        with TemporaryDirectory() as tmp:
            args = ["memory_smoke", "--model", "fake", "--mode", "full", "--output-dir", tmp]
            with patch.object(memory_smoke, "_make_session", return_value=original), \
                 patch("sys.argv", args), patch("builtins.print"):
                self.assertEqual(memory_smoke.main(), 1)
            source = Path(tmp) / (original.run_id + ".json")
            before = source.read_bytes()
            # A different model must not be resumed.
            with patch.object(memory_smoke, "_make_session", return_value=resumed), \
                 patch("sys.argv", args + ["--model", "different", "--resume-from", str(source)]), \
                 patch("sys.stderr"), patch("builtins.print"):
                with self.assertRaises(SystemExit):
                    memory_smoke.main()
            self.assertEqual(resumed.turn_count, 0)
            with patch.object(memory_smoke, "_make_session", return_value=resumed), \
                 patch("sys.argv", args + ["--resume-from", str(source)]), patch("builtins.print"):
                self.assertEqual(memory_smoke.main(), 0)
            saved = json.loads((Path(tmp) / (resumed.run_id + ".json")).read_text())
            self.assertEqual(source.read_bytes(), before)
        self.assertEqual(saved["resumed_from"]["completed_turns"], 1)
        self.assertEqual(saved["turns"][0], json.loads(before)["turns"][0])
        self.assertEqual(saved["turns"][1]["turn"], 2)
        self.assertEqual(saved["turns"][1]["run_id"], resumed.run_id)
        self.assertEqual(saved["turns"][1]["memory_update"]["status"], "applied")
        self.assertEqual(saved["turns"][2]["memory_update"]["status"], "no_active_hypotheses")
        self.assertEqual(resumed.student_model.turn_count, 3)
        self.assertEqual(len(resumed.agent.replies), 3)
        self.assertEqual(len(resumed.messages), 6)

    def test_full_mode_enables_memory_in_real_factory(self):
        args = SimpleNamespace(mode="full", model="fake", max_tokens=2048,
                               provider="groq", min_call_interval=35)
        with patch.object(ResearchTutorSession, "from_model") as factory:
            memory_smoke._make_session(args, lambda _: None)
        self.assertTrue(factory.call_args.kwargs["enable_memory_updates"])
        self.assertEqual(factory.call_args.kwargs["model_name"], "fake")
        self.assertEqual(factory.call_args.kwargs["min_call_interval"], 35)


if __name__ == "__main__":
    unittest.main()
