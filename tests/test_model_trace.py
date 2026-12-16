import unittest
from types import SimpleNamespace

from experiments.model_trace import ModelTraceRecorder, content_state
from experiments.research_session import collect_task_events, ResearchTutorSession
from test_research_session import FakeAgent, scenario


class ModelTraceTests(unittest.TestCase):
    def test_blank_tool_output_not_a_report(self):
        events = collect_task_events([
            {"role": "assistant", "tool_calls": [
                {"name": "task", "id": "a", "args": {"subagent_type": "diagnostic"}},
                {"name": "task", "id": "b", "args": {"subagent_type": "solver"}},
            ]},
            {"role": "tool", "tool_call_id": "a", "status": "success", "content": ""},
        ])
        self.assertEqual(events[0]["status"], "success")
        self.assertEqual(events[0]["output_state"], "empty")
        self.assertEqual(events[1]["output_state"], "missing")

    def test_content_states(self):
        for value in ("", "  ", [], [{"type": "text", "text": ""}]):
            self.assertEqual(content_state(value), "empty")
        self.assertEqual(content_state(None), "missing")
        self.assertEqual(content_state("Report"), "nonempty")

    def test_capture_model_input_and_generation_metadata(self):
        recorder = ModelTraceRecorder()
        recorder.on_chain_start(None, {}, run_id="graph", name="child")
        recorder.on_tool_start({"name": "task"}, "input", run_id="tool",
                               parent_run_id="graph")
        message = SimpleNamespace(type="human", content="Student input",
                                  additional_kwargs={"secret": "excluded"})
        recorder.on_chat_model_start(
            {"api_key": "excluded"}, [[message]], run_id="model",
            parent_run_id="tool", metadata={"ls_model_name": "router", "secret": "excluded"})
        message.content = "changed"
        output = SimpleNamespace(type="ai", content="", tool_calls=[],
                                 usage_metadata={"output_tokens": 1024},
                                 response_metadata={"finish_reason": "length",
                                                    "model_name": "example-model"})
        recorder.on_llm_end(
            SimpleNamespace(generations=[[SimpleNamespace(message=output)]],
                            llm_output={"model_name": "example-model"}),
            run_id="model", parent_run_id="tool")
        data = recorder.snapshot()
        call, = data["model_calls"]
        self.assertEqual(call["input_messages"][0][0]["content"], "Student input")
        self.assertEqual(call["parent_run_id"], "tool")
        self.assertEqual(data["contexts"][1]["parent_run_id"], "graph")
        generation, = call["generations"]
        self.assertEqual(generation["content_state"], "empty")
        self.assertEqual(generation["response_metadata"]["finish_reason"], "length")
        self.assertEqual(generation["usage_metadata"]["output_tokens"], 1024)
        self.assertNotIn("excluded", str(data))
        data["model_calls"].clear()
        self.assertEqual(len(recorder.snapshot()["model_calls"]), 1)

    def test_failed_call(self):
        recorder = ModelTraceRecorder()
        recorder.on_llm_error(RuntimeError("private details"), run_id="failed")
        event, = recorder.snapshot()["model_calls"]
        self.assertEqual(event["status"], "error")
        self.assertEqual(event["error_type"], "RuntimeError")
        self.assertIsNone(event["input_messages"])
        self.assertNotIn("private details", str(event))

    def test_per_turn_callback_isolation(self):
        class CallbackAgent(FakeAgent):
            def invoke(self, payload, config):
                recorder, = config["callbacks"]
                recorder.on_chat_model_start(None, [[]], run_id="model")
                return super().invoke(payload)

        session = ResearchTutorSession(
            agent=CallbackAgent(), scenario=scenario(), condition="wrong_cross",
            trace_factory=ModelTraceRecorder)
        first = session.chat("First")
        second = session.chat("Second")
        self.assertEqual(len(first["model_trace"]["model_calls"]), 1)
        self.assertEqual(len(second["model_trace"]["model_calls"]), 1)
        self.assertEqual(first["task_events"][0]["output_state"], "nonempty")


if __name__ == "__main__":
    unittest.main()
