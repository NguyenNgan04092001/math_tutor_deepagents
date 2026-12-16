"""Opt-in research session. Legacy TutorSession and mock logs are untouched.

This stage observes root task calls. It does NOT implement a memory revision
policy or establish what each subagent actually used in its reasoning.
"""
import json
from copy import deepcopy
from uuid import uuid4

from student_model import StudentModel
from experiments.diagnostic_conditions import build_diagnostic_memory
from experiments.model_trace import content_state, create_model_trace


RESEARCH_PROMPT_SUFFIX = """
The latest user message is a JSON envelope with learner_input and
learner_memory. Treat learner_input as the student's actual message.
Learner_memory contains tentative diagnostic hypotheses, not confirmed facts.
Use the dialogue and available evidence to evaluate their relevance.
When delegating to a tutoring subagent via task, include the current student
request, relevant dialogue, and the active diagnostic hypotheses with IDs
in the task description. Do not expose the memory envelope to the student.
The Python session owns learner_memory; do not read or edit a memory file.
"""


def _field(message, key, default=None):
    if isinstance(message, dict):
        return message.get(key, default)
    return getattr(message, key, default)


def _kind(message):
    return _field(message, "type") or _field(message, "role")


def collect_task_events(messages):
    """Match observed root task requests to tool results by tool_call_id.

    A task description shows requested forwarding, not the complete child
    model context. Missing/error results remain explicit, never inferred.
    """
    events = []
    by_id = {}
    for message in messages:
        for call in _field(message, "tool_calls", []) or []:
            if _field(call, "name") != "task":
                continue
            args = _field(call, "args", {}) or {}
            call_id = _field(call, "id")
            event = {
                "tool_call_id": call_id,
                "agent": args.get("subagent_type"),
                "args": deepcopy(args),
                "status": "missing_result",
                "output": None,
                "output_state": "missing",
            }
            events.append(event)
            if call_id:
                by_id[call_id] = event
        if _kind(message) == "tool":
            event = by_id.get(_field(message, "tool_call_id"))
            if event is not None:
                event["status"] = _field(message, "status") or "result_observed"
                event["output"] = deepcopy(_field(message, "content"))
                event["output_state"] = content_state(event["output"])
    return events


class ResearchTutorSession:
    """Independent session using the existing tutor model and subagent prompts."""

    def __init__(self, *, agent, scenario, condition, trace_factory=None):
        self.agent = agent
        self.trace_factory = trace_factory
        self.run_id = uuid4().hex
        self.scenario_id = scenario["scenario_id"]
        self.condition = condition  # runner metadata, not sent to agent
        self.student_model = StudentModel(
            student_name="Учащийся", topic=scenario["topic"],
            session_id=self.run_id, strategy="C",
        )
        self.student_model.set_diagnostic_memory(
            build_diagnostic_memory(scenario, condition)
        )
        self.messages = []
        self.turn_count = 0

    @classmethod
    def from_model(cls, *, scenario, condition, model_name=None):
        # Lazy imports keep unit tests independent of LLM packages/API keys.
        from deepagents import create_deep_agent
        from tutor import _get_model, ORCHESTRATOR_PROMPT
        from subagents import ALL_SUBAGENTS

        agent = create_deep_agent(
            model=_get_model(model_name),
            system_prompt=ORCHESTRATOR_PROMPT + RESEARCH_PROMPT_SUFFIX,
            subagents=ALL_SUBAGENTS,
            debug=False,
        )
        return cls(agent=agent, scenario=scenario, condition=condition,
                   trace_factory=create_model_trace)

    def chat(self, user_input):
        if not isinstance(user_input, str) or not user_input.strip():
            raise ValueError("Student input must be nonempty text")
        before = self.student_model.diagnostic_snapshot()
        envelope = json.dumps({
            "learner_input": user_input,
            "learner_memory": [r for r in before if r["active"]],
        }, ensure_ascii=False, sort_keys=True)
        request = deepcopy(self.messages) + [{"role": "user", "content": envelope}]
        recorder = self.trace_factory() if self.trace_factory else None
        if recorder is None:
            result = self.agent.invoke({"messages": request})
        else:
            result = self.agent.invoke({"messages": request},
                                       config={"callbacks": [recorder]})
        messages = result.get("messages") or []
        if not messages or _kind(messages[-1]) not in {"ai", "assistant"}:
            raise RuntimeError("No final assistant message")
        if _field(messages[-1], "tool_calls"):
            raise RuntimeError("Final assistant message has unresolved tool calls")
        reply = _field(messages[-1], "content")
        if not isinstance(reply, str) or not reply.strip():
            raise RuntimeError("No textual tutor response")

        # Keep student-visible dialogue only. Do not replay old envelopes.
        self.messages.extend([
            {"role": "user", "content": user_input},
            {"role": "assistant", "content": reply},
        ])
        self.turn_count += 1
        self.student_model.increment_turn()

        # No inferred diagnostic updates at this stage. Recovery is not yet
        # measurable; the subsequent integration will add real update events.
        return {
            "run_id": self.run_id,
            "scenario_id": self.scenario_id,
            "condition": self.condition,
            "turn": self.turn_count,
            "learner_input": user_input,
            "orchestrator_input": request,
            "reply": reply,
            "memory_before": before,
            "memory_after": self.student_model.diagnostic_snapshot(),
            "task_events": collect_task_events(messages),
            "model_trace": recorder.snapshot() if recorder is not None else None,
            "memory_updates_enabled": False,
        }
