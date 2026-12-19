"""Opt-in research session. Legacy TutorSession and mock logs are untouched.

Observes root task calls and supports opt-in, evidence-gated diagnostic
revision through an injected assessor. Real-model smoke defaults to no revision.
"""
import json
from copy import deepcopy
from uuid import uuid4

from student_model import StudentModel
from experiments.diagnostic_conditions import build_diagnostic_memory
from experiments.model_trace import content_state, create_model_trace, ModelCallPacer
from experiments.memory_revision import revise_diagnostic_memory, MemoryAssessmentError
from experiments.memory_assessor import ModelMemoryAssessor
from experiments.diagnostic_json import LEGACY_MODE, configure_subagents


RESEARCH_PROMPT_SUFFIX = """
The latest user message is a JSON envelope with learner_input and
learner_memory. Treat learner_input as the student's actual message.
Learner_memory contains tentative diagnostic hypotheses, not confirmed facts.
Use the dialogue and available evidence to evaluate their relevance.
Delegation uses the exact tool name task. Agent names diagnostic, solver,
generator and evaluator are values of the subagent_type argument, not tool
names. For example, to delegate to solver call task with arguments
{"subagent_type": "solver", "description": "..."}.
Never call a tool named solver, diagnostic, generator or evaluator directly.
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


def collect_tool_events(messages):
    """Match all observed root tool requests to results by tool_call_id.

    A task description shows requested forwarding, not the complete child
    model context. Missing/error results remain explicit, never inferred.
    """
    events = []
    by_id = {}
    for message in messages:
        for call in _field(message, "tool_calls", []) or []:
            name = _field(call, "name")
            args = _field(call, "args", {}) or {}
            call_id = _field(call, "id")
            event = {
                "tool_call_id": call_id,
                "tool_name": name,
                "agent": args.get("subagent_type") if name == "task" else None,
                "routing_violation": name in {"diagnostic", "solver", "generator", "evaluator"},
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


def collect_task_events(messages):
    """Report only real task requests, never direct agent-name tool attempts."""
    return [event for event in collect_tool_events(messages)
            if event["tool_name"] == "task"]


def _reply_text(content):
    """Extract only explicit public text, never reasoning or tool blocks."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif (isinstance(part, dict) and part.get("type") == "text"
                  and isinstance(part.get("text"), str)):
                parts.append(part["text"])
        return "\n".join(parts)
    return ""


class ResearchTurnError(RuntimeError):
    """A failed technical turn with a diagnostic trace, not a tutor answer."""

    def __init__(self, trace):
        self.trace = trace
        super().__init__(trace["error"]["code"])


class ResearchTutorSession:
    """Independent session using the existing tutor model and subagent prompts."""

    def __init__(self, *, agent, scenario, condition, trace_factory=None,
                 memory_assessor=None, memory_assessor_factory=None):
        self.agent = agent
        self.trace_factory = trace_factory
        if memory_assessor is not None and memory_assessor_factory is not None:
            raise ValueError("Provide either an assessor or an assessor factory, not both")
        self.memory_assessor = memory_assessor
        self.memory_assessor_factory = memory_assessor_factory
        self.memory_updates_enabled = (memory_assessor is not None or
                                       memory_assessor_factory is not None)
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
    def from_model(cls, *, scenario, condition, model_name=None, progress=None,
                   max_tokens=1024, provider="openrouter", min_call_interval=0,
                   enable_memory_updates=False, diagnostic_mode=LEGACY_MODE, request_timeout=None):
        # Lazy imports keep unit tests independent of LLM packages/API keys.
        from deepagents import create_deep_agent
        from tutor import _get_model, ORCHESTRATOR_PROMPT
        from subagents import ALL_SUBAGENTS

        pacer = ModelCallPacer(min_call_interval)
        model = _get_model(model_name, max_tokens=max_tokens, provider=provider,
                           **({"request_timeout": request_timeout} if request_timeout is not None else {}))
        agent = create_deep_agent(
            model=model,
            system_prompt=ORCHESTRATOR_PROMPT + RESEARCH_PROMPT_SUFFIX,
            subagents=configure_subagents(ALL_SUBAGENTS, diagnostic_mode, provider),
            debug=False,
        )
        return cls(agent=agent, scenario=scenario, condition=condition,
                   trace_factory=lambda: create_model_trace(progress=progress, pacer=pacer),
                   memory_assessor_factory=(lambda recorder: ModelMemoryAssessor(
                       model, recorder, json_mode=provider == "groq"))
                   if enable_memory_updates else None)

    def _assess_memory(self, before, user_input, recorder=None):
        """Apply an optional assessor only after a successful tutor result.

        The assessor receives current learner text, active hypothesis records
        with IDs, and prior student-visible dialogue. It does not receive
        the experimental condition, reference answers, or current tutor reply.
        """
        active = [r for r in before if r["active"]]
        update = {"status": "disabled", "assessment_input": None,
                  "events": [], "error": None}
        if not self.memory_updates_enabled:
            return deepcopy(before), update
        if not active:
            update["status"] = "no_active_hypotheses"
            return deepcopy(before), update

        update["assessment_input"] = {
            "learner_input": user_input,
            "learner_memory": deepcopy(active),
            "dialogue": deepcopy(self.messages),
        }
        try:
            assessor = (self.memory_assessor_factory(recorder)
                        if self.memory_assessor_factory is not None else self.memory_assessor)
            assessments = assessor(deepcopy(update["assessment_input"]))
        except MemoryAssessmentError as exc:
            update["status"] = "invalid_assessment"
            update["error"] = {"code": str(exc)}
            return deepcopy(before), update
        except Exception as exc:
            update["status"] = "assessment_failed"
            update["error"] = {"type": type(exc).__name__}
            return deepcopy(before), update

        try:
            revised, events = revise_diagnostic_memory(
                before, user_input, assessments, turn=self.turn_count + 1)
        except MemoryAssessmentError as exc:
            update["status"] = "invalid_assessment"
            update["error"] = {"code": str(exc)}
            return deepcopy(before), update
        update["events"] = events
        update["status"] = "applied" if revised != before else "no_change"
        return revised, update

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
        messages = []
        reply = None
        error = None
        try:
            if recorder is None:
                result = self.agent.invoke({"messages": request})
            else:
                result = self.agent.invoke({"messages": request},
                                           config={"callbacks": [recorder]})
        except KeyboardInterrupt:
            error = {"code": "interrupted", "type": "KeyboardInterrupt"}
        except Exception as exc:
            # Do not log raw exceptions: provider messages may contain secrets.
            error = {"code": "agent_invoke_failed",
                     "type": type(exc).__name__}
        else:
            messages = result.get("messages") or []
            if not messages or _kind(messages[-1]) not in {"ai", "assistant"}:
                error = {"code": "no_final_assistant_message"}
            elif _field(messages[-1], "tool_calls"):
                error = {"code": "unresolved_tool_calls"}
            else:
                reply = _reply_text(_field(messages[-1], "content"))
                if not reply.strip():
                    reply = None
                    error = {"code": "no_textual_tutor_response"}

        after = deepcopy(before)
        update = {"status": "skipped_tutor_failed", "assessment_input": None,
                  "events": [], "error": None}
        if not self.memory_updates_enabled:
            update["status"] = "disabled"
        elif not error:
            try:
                after, update = self._assess_memory(before, user_input, recorder)
            except KeyboardInterrupt:
                error = {"code": "interrupted", "type": "KeyboardInterrupt"}
                update["status"] = "interrupted"
                reply = None

        final_content = _field(messages[-1], "content") if messages else None
        # The attempted turn number is retained in failed traces, but session
        # state advances only after a real student-visible response.
        trace = {
            "run_id": self.run_id,
            "scenario_id": self.scenario_id,
            "condition": self.condition,
            "turn": self.turn_count + 1,
            "learner_input": user_input,
            "orchestrator_input": request,
            "reply": reply,
            "turn_status": "failed" if error else "completed",
            "error": error,
            "final_message_kind": _kind(messages[-1]) if messages else None,
            "final_content_state": content_state(final_content),
            "final_content_type": type(final_content).__name__,
            "memory_before": before,
            "memory_after": after,
            "tool_events": collect_tool_events(messages),
            "task_events": collect_task_events(messages),
            "model_trace": recorder.snapshot() if recorder is not None else None,
            "memory_updates_enabled": self.memory_updates_enabled,
            "memory_update": update,
        }
        if error:
            raise ResearchTurnError(trace)

        if after != before:
            self.student_model.set_diagnostic_memory(after)

        # Keep student-visible dialogue only. Do not replay old envelopes.
        self.messages.extend([
            {"role": "user", "content": user_input},
            {"role": "assistant", "content": reply},
        ])
        self.turn_count += 1
        self.student_model.increment_turn()
        return trace
