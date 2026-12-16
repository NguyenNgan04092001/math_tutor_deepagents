import unittest
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from types import SimpleNamespace

from experiments.model_trace import ModelTraceRecorder, ModelCallPacer, content_state
from experiments.research_session import (
    collect_task_events, collect_tool_events, ResearchTutorSession, ResearchTurnError,
)
from experiments import smoke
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

    def test_direct_solver_tool_attempt_is_not_a_subagent_report(self):
        messages = [
            {"role": "assistant", "tool_calls": [
                {"id": "a", "name": "task", "args": {"subagent_type": "diagnostic"}},
                {"id": "b", "name": "solver", "args": {"subagent_type": "solver"}},
                {"id": "c", "name": "task", "args": {"subagent_type": "solver"}},
            ]},
            {"role": "tool", "tool_call_id": "a", "status": "success", "content": "Diagnosis"},
            {"role": "tool", "tool_call_id": "b", "status": "error",
             "content": "Error: solver is not a valid tool"},
            {"role": "tool", "tool_call_id": "c", "status": "success", "content": "Solution"},
        ]
        all_events = collect_tool_events(messages)
        self.assertEqual(len(all_events), 3)
        invalid = all_events[1]
        self.assertEqual(invalid["tool_name"], "solver")
        self.assertTrue(invalid["routing_violation"])
        self.assertEqual(invalid["status"], "error")
        self.assertIsNone(invalid["agent"])
        self.assertEqual([e["tool_call_id"] for e in collect_task_events(messages)], ["a", "c"])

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

    def test_provider_error_identifiers_without_raw_payload(self):
        class ProviderError(Exception):
            status_code = 400
            body = {"error": {"code": "tool_use_failed", "type": "invalid_request_error",
                              "param": "messages", "message": "secret message",
                              "failed_generation": "secret generated content"}}

        recorder = ModelTraceRecorder()
        recorder.on_llm_error(ProviderError("secret details"), run_id="failed")
        event, = recorder.snapshot()["model_calls"]
        self.assertEqual(event["status_code"], 400)
        self.assertEqual(event["provider_error"], {
            "code": "tool_use_failed", "type": "invalid_request_error",
            "param": "messages", "has_failed_generation": True,
        })
        self.assertNotIn("secret", str(event))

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
        self.assertEqual(first["tool_events"][0]["tool_name"], "task")
        self.assertEqual(len(second["model_trace"]["model_calls"]), 1)
        self.assertEqual(first["task_events"][0]["output_state"], "nonempty")

    def test_failed_turn_preserves_trace_and_session(self):
        class BlankAgent(FakeAgent):
            def invoke(self, payload, config):
                recorder, = config["callbacks"]
                recorder.on_chat_model_start(None, [[]], run_id="blank")
                result = super().invoke(payload)
                result["messages"][-1]["content"] = ""
                return result

        session = ResearchTutorSession(
            agent=BlankAgent(), scenario=scenario(), condition="wrong_cross",
            trace_factory=ModelTraceRecorder)
        before = session.student_model.diagnostic_snapshot()
        with self.assertRaises(ResearchTurnError) as raised:
            session.chat("Question")
        trace = raised.exception.trace
        self.assertEqual(trace["turn_status"], "failed")
        self.assertEqual(trace["error"]["code"], "no_textual_tutor_response")
        self.assertIsNone(trace["reply"])
        self.assertEqual(trace["final_content_state"], "empty")
        self.assertEqual(trace["task_events"][0]["output"], "Report")
        self.assertEqual(len(trace["model_trace"]["model_calls"]), 1)
        self.assertEqual(trace["memory_after"], before)
        self.assertEqual(session.messages, [])
        self.assertEqual(session.turn_count, 0)
        self.assertEqual(session.student_model.turn_count, 0)

    def test_invoke_failure_preserves_callback_and_excludes_error_message(self):
        class ErrorAgent:
            def invoke(self, payload, config):
                recorder, = config["callbacks"]
                recorder.on_chat_model_start(None, [[]], run_id="failed")
                recorder.on_llm_error(RuntimeError("secret details"), run_id="failed")
                raise RuntimeError("secret details")

        session = ResearchTutorSession(
            agent=ErrorAgent(), scenario=scenario(), condition="wrong_cross",
            trace_factory=ModelTraceRecorder)
        with self.assertRaises(ResearchTurnError) as raised:
            session.chat("Question")
        trace = raised.exception.trace
        self.assertEqual(trace["error"]["code"], "agent_invoke_failed")
        self.assertEqual(trace["model_trace"]["model_calls"][0]["status"], "error")
        self.assertNotIn("secret details", str(trace))
        self.assertEqual(session.turn_count, 0)

    def test_final_text_blocks(self):
        class BlockAgent(FakeAgent):
            def invoke(self, payload):
                result = super().invoke(payload)
                result["messages"][-1]["content"] = [
                    {"type": "reasoning", "text": "not for student"},
                    {"type": "text", "text": "Visible response."},
                ]
                return result

        session = ResearchTutorSession(
            agent=BlockAgent(), scenario=scenario(), condition="correct")
        trace = session.chat("Question")
        self.assertEqual(trace["reply"], "Visible response.")
        self.assertEqual(trace["turn_status"], "completed")
        self.assertEqual(session.turn_count, 1)
        self.assertEqual(session.messages[-1]["content"], "Visible response.")

    def test_no_final_message_and_unresolved_tool_calls(self):
        for messages, code in [
            ([], "no_final_assistant_message"),
            ([{"role": "assistant", "content": "", "tool_calls": [
                {"id": "pending", "name": "task", "args": {}}
            ]}], "unresolved_tool_calls"),
            ([{"role": "assistant", "content": [
                {"type": "reasoning", "text": "Not a reply"}
            ]}], "no_textual_tutor_response"),
        ]:
            with self.subTest(code=code):
                class Agent:
                    def invoke(self, payload):
                        return {"messages": messages}

                session = ResearchTutorSession(
                    agent=Agent(), scenario=scenario(), condition="correct")
                with self.assertRaises(ResearchTurnError) as raised:
                    session.chat("Question")
                self.assertEqual(raised.exception.trace["error"]["code"], code)
                self.assertEqual(session.turn_count, 0)

    def test_progress_events_and_callback_role(self):
        logs = []
        recorder = ModelTraceRecorder(progress=logs.append)
        recorder.on_chain_start(None, {}, run_id="root", name="LangGraph")
        recorder.on_tool_start({"name": "task"}, "private learner input",
                               run_id="tool", parent_run_id="root",
                               inputs={"subagent_type": "solver", "description": "private text"})
        recorder.on_chain_start(None, {}, run_id="child", parent_run_id="tool",
                                name="solver")
        recorder.on_chat_model_start(None, [[]], run_id="model", parent_run_id="child")
        recorder.on_llm_error(RuntimeError("private provider error"), run_id="model")
        recorder.on_tool_end(SimpleNamespace(status="error"), run_id="tool")
        self.assertIn("START tool:task/solver", logs[0])
        self.assertIn("START model:solver", logs[1])
        self.assertIn("ERROR model:solver", logs[2])
        self.assertIn("ERROR tool:task/solver", logs[3])
        self.assertNotIn("private", str(logs))
        call, = recorder.snapshot()["model_calls"]
        self.assertEqual(call["agent_role"], "solver")
        self.assertGreaterEqual(call["duration_seconds"], 0)

    def test_model_call_pacer_shared_between_turns(self):
        logs = []
        pacer = ModelCallPacer(35)
        # One session can use multiple per-turn recorders; the limiter persists.
        first = ModelTraceRecorder(progress=logs.append, pacer=pacer)
        second = ModelTraceRecorder(progress=logs.append, pacer=pacer)
        clock = [0.0]

        def advance(seconds):
            clock[0] += seconds

        with patch("experiments.model_trace.monotonic", side_effect=lambda: clock[0]), \
             patch("experiments.model_trace.sleep", side_effect=advance) as pause:
            first.on_chat_model_start(None, [[]], run_id="first")
            advance(2.0)
            second.on_chat_model_start(None, [[]], run_id="second")
            pause.assert_called_once_with(33.0)
        self.assertIn("PACE", logs[1])
        self.assertEqual(second.snapshot()["model_calls"][0]["pacing_wait_seconds"], 33.0)
        self.assertEqual(first.snapshot()["model_calls"][0]["pacing_wait_seconds"], 0.0)

    def test_pacer_can_be_disabled(self):
        pacer = ModelCallPacer(0)
        with patch("experiments.model_trace.sleep") as pause:
            pacer.wait(lambda _: None, "first")
            pacer.wait(lambda _: None, "second")
            pause.assert_not_called()

    def test_heartbeat_reports_last_event(self):
        progress = smoke.LiveProgress()
        with patch("builtins.print") as output:
            progress("START model:solver")
            with patch.object(progress.stop_event, "wait", side_effect=[False, True]):
                progress._heartbeat()
        self.assertIn("WAIT", output.call_args_list[-1].args[0])
        self.assertIn("START model:solver", output.call_args_list[-1].args[0])
        self.assertTrue(output.call_args_list[-1].kwargs["flush"])

    def test_interrupted_smoke_saves_partial_trace(self):
        class InterruptedAgent:
            def invoke(self, payload, config):
                recorder, = config["callbacks"]
                recorder.on_chat_model_start(None, [[]], run_id="waiting")
                raise KeyboardInterrupt

        session = ResearchTutorSession(agent=InterruptedAgent(),
                                       scenario=scenario(), condition="wrong_cross",
                                       trace_factory=ModelTraceRecorder)
        with TemporaryDirectory() as tmp:
            with patch.object(smoke.ResearchTutorSession, "from_model", return_value=session), \
                 patch("sys.argv", ["smoke", "--model", "openrouter/free",
                                    "--output-dir", tmp]), \
                 patch("builtins.print"):
                self.assertEqual(smoke.main(), 130)
            saved = json.loads((Path(tmp) / (session.run_id + ".json")).read_text())
        self.assertEqual(saved["error"]["code"], "interrupted")
        self.assertEqual(saved["model_trace"]["model_calls"][0]["status"], "started")
        self.assertEqual(session.turn_count, 0)
        self.assertEqual(session.messages, [])

    def test_smoke_token_budget_is_forwarded_and_saved(self):
        session = ResearchTutorSession(agent=FakeAgent(),
                                       scenario=scenario(), condition="wrong_cross")
        with TemporaryDirectory() as tmp:
            with patch.object(smoke.ResearchTutorSession, "from_model",
                              return_value=session) as factory, \
                 patch("sys.argv", ["smoke", "--model", "openrouter/free",
                                    "--max-tokens", "4096", "--output-dir", tmp]), \
                 patch("builtins.print"):
                self.assertEqual(smoke.main(), 0)
                self.assertEqual(factory.call_args.kwargs["max_tokens"], 4096)
            saved = json.loads((Path(tmp) / (session.run_id + ".json")).read_text())
        self.assertEqual(saved["requested_max_tokens"], 4096)

    def test_groq_provider_option_is_forwarded_and_saved(self):
        session = ResearchTutorSession(agent=FakeAgent(),
                                       scenario=scenario(), condition="wrong_cross")
        with TemporaryDirectory() as tmp:
            with patch.object(smoke.ResearchTutorSession, "from_model",
                              return_value=session) as factory, \
                 patch("sys.argv", ["smoke", "--provider", "groq",
                                    "--model", "openai/gpt-oss-20b",
                                    "--min-call-interval", "35", "--output-dir", tmp]), \
                 patch("builtins.print"):
                self.assertEqual(smoke.main(), 0)
                self.assertEqual(factory.call_args.kwargs["provider"], "groq")
                self.assertEqual(factory.call_args.kwargs["model_name"], "openai/gpt-oss-20b")
                self.assertEqual(factory.call_args.kwargs["min_call_interval"], 35)
            saved = json.loads((Path(tmp) / (session.run_id + ".json")).read_text())
        self.assertEqual(saved["requested_provider"], "groq")
        self.assertEqual(saved["requested_model"], "openai/gpt-oss-20b")
        self.assertEqual(saved["requested_min_call_interval"], 35)

    def test_invalid_budget_rejected_before_agent_creation(self):
        with patch.object(smoke.ResearchTutorSession, "from_model") as factory, \
             patch("sys.argv", ["smoke", "--max-tokens", "0"]), \
             patch("sys.stderr"):
            with self.assertRaises(SystemExit) as raised:
                smoke.main()
            self.assertEqual(raised.exception.code, 2)
            factory.assert_not_called()

    def test_smoke_saves_failed_trace_and_returns_nonzero(self):
        class BlankAgent:
            def invoke(self, payload):
                return {"messages": [{"role": "assistant", "content": ""}]}

        session = ResearchTutorSession(
            agent=BlankAgent(), scenario=scenario(), condition="wrong_cross")
        with TemporaryDirectory() as tmp:
            with patch.object(smoke.ResearchTutorSession, "from_model", return_value=session), \
                 patch("sys.argv", ["smoke", "--model", "openrouter/free",
                                    "--output-dir", tmp]), \
                 patch("builtins.print"):
                self.assertEqual(smoke.main(), 1)
            saved = json.loads((Path(tmp) / (session.run_id + ".json")).read_text())
            self.assertEqual(saved["turn_status"], "failed")
            self.assertEqual(saved["requested_provider"], "openrouter")
            self.assertEqual(saved["requested_model"], "openrouter/free")
            self.assertEqual(saved["requested_max_tokens"], 1024)
            self.assertIsNone(saved["reply"])


if __name__ == "__main__":
    unittest.main()
