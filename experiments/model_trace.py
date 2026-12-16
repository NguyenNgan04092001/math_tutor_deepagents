"""Per-turn model trace recording and opt-in session call pacing."""

from copy import deepcopy
from math import isfinite
import re
from threading import Lock
from time import monotonic, sleep


def _id(value):
    return str(value) if value is not None else None


def _select(value, keys):
    return {key: deepcopy(value[key]) for key in keys if key in (value or {})}


def _message(message):
    # Keep public message content and tool calls, but not provider-internal
    # additional_kwargs, credentials, or the serialized model configuration.
    return {
        "type": getattr(message, "type", None),
        "content": deepcopy(getattr(message, "content", None)),
        "tool_calls": deepcopy(getattr(message, "tool_calls", []) or []),
        "tool_call_id": getattr(message, "tool_call_id", None),
    }


def content_state(content):
    """Distinguish missing and blank messages from observed content."""
    if content is None:
        return "missing"
    if isinstance(content, str):
        return "nonempty" if content.strip() else "empty"
    if isinstance(content, list):
        if not content:
            return "empty"
        # A text block with an empty string is also an empty response.
        if all(isinstance(part, dict) and part.get("type") == "text"
               and not str(part.get("text") or "").strip() for part in content):
            return "empty"
    return "nonempty"


class ModelCallPacer:
    """Space model call starts within one session; no retry or provider fallback."""

    def __init__(self, min_interval=0):
        if not isfinite(min_interval) or min_interval < 0:
            raise ValueError("min_interval must be finite and nonnegative")
        self.min_interval = min_interval
        self.last_started = None
        self.lock = Lock()

    def wait(self, emit, label):
        with self.lock:
            now = monotonic()
            delay = 0.0 if self.last_started is None else max(
                0.0, self.last_started + self.min_interval - now)
            if delay > 0:
                emit(f"PACE {label}: waiting {delay:.1f}s before next model call")
                sleep(delay)
                now = monotonic()
            self.last_started = now
            return delay


class ModelTraceRecorder:
    """Collect observations without mutating messages or retrying model calls."""

    def __init__(self, progress=None, pacer=None):
        self.contexts = {}
        self.model_calls = {}
        self.progress = progress
        self.pacer = pacer
        self._started = {}

    def _emit(self, message):
        if self.progress is not None:
            self.progress(message)

    def _start(self, event, label):
        self._started[event["run_id"]] = monotonic()
        event["progress_label"] = label
        self._emit(f"START {label} [{event['run_id'][:8]}]")

    def _finish(self, event, outcome, detail=""):
        started = self._started.pop(event["run_id"], None)
        seconds = round(monotonic() - started, 2) if started is not None else None
        event["duration_seconds"] = seconds
        duration = f" ({seconds:.2f}s)" if seconds is not None else ""
        label = event.get("progress_label", event.get("kind", "model"))
        self._emit(f"{outcome} {label} [{event['run_id'][:8]}]{duration}{detail}")

    def _model_role(self, parent_run_id):
        # Resolve the closest named child graph from observed callback ancestry.
        visited = set()
        current = _id(parent_run_id)
        while current and current not in visited:
            visited.add(current)
            context = self.contexts.get(current)
            if context is None:
                return "unknown"
            if context["name"] in {"diagnostic", "solver", "generator", "evaluator"}:
                return context["name"]
            if context["name"] == "LangGraph" and context["parent_run_id"] is None:
                return "orchestrator"
            current = context["parent_run_id"]
        return "unknown"

    @staticmethod
    def _context(kind, serialized, run_id, parent_run_id, kwargs):
        return {
            "kind": kind,
            "run_id": _id(run_id),
            "parent_run_id": _id(parent_run_id),
            "name": kwargs.get("name") or (serialized or {}).get("name"),
            "metadata": _select(kwargs.get("metadata"), (
                "langgraph_node", "langgraph_checkpoint_ns", "ls_model_name",
                "ls_provider", "research_role", "assessment_response_format",
            )),
        }

    def on_chain_start(self, serialized, inputs, *, run_id, parent_run_id=None,
                       **kwargs):
        self.contexts[_id(run_id)] = self._context(
            "chain", serialized, run_id, parent_run_id, kwargs)

    def on_tool_start(self, serialized, input_str, *, run_id, parent_run_id=None,
                      **kwargs):
        event = self._context("tool", serialized, run_id, parent_run_id, kwargs)
        self.contexts[_id(run_id)] = event
        event["status"] = "started"
        # Log only the registered name/agent label, not task descriptions.
        label = f"tool:{event['name']}"
        inputs = kwargs.get("inputs")
        if isinstance(inputs, dict) and event["name"] == "task":
            agent = inputs.get("subagent_type")
            if isinstance(agent, str) and agent in {"diagnostic", "solver", "generator", "evaluator"}:
                label += f"/{agent}"
        self._start(event, label)

    def on_tool_end(self, output, *, run_id, parent_run_id=None, **kwargs):
        event = self.contexts.get(_id(run_id))
        if event is not None:
            # Callback completion is not proof of a valid agent report.
            status = getattr(output, "status", None)
            event["status"] = status if status in {"success", "error"} else "completed"
            self._finish(event, "ERROR" if status == "error" else "END")

    def on_tool_error(self, error, *, run_id, parent_run_id=None, **kwargs):
        event = self.contexts.get(_id(run_id))
        if event is not None:
            event["status"] = "error"
            event["error_type"] = type(error).__name__
            # Keep structured error identifiers, never the provider message,
        # request headers or raw failed generation (which can contain secrets).
        body = getattr(error, "body", None)
        body = body.get("error", body) if isinstance(body, dict) else {}
        body = body if isinstance(body, dict) else {}
        details = {}
        for key in ("code", "type", "param"):
            value = body.get(key) or getattr(error, key, None)
            if (isinstance(value, str) and
                    re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_.-]{0,63}", value) and
                    not value.lower().startswith(("gsk_", "sk-", "bearer"))):
                details[key] = value
        if "failed_generation" in body:
            details["has_failed_generation"] = True
        event["provider_error"] = details
        code = details.get("code")
        suffix = f" code={code}" if code else ""
        self._finish(event, "ERROR", f" {event['error_type']}{suffix}")

    def on_chat_model_start(self, serialized, messages, *, run_id,
                            parent_run_id=None, **kwargs):
        event = self._context("model", serialized, run_id, parent_run_id, kwargs)
        event.update({
            "input_messages": [[_message(m) for m in batch] for batch in messages],
            "status": "started",
            "generations": [],
        })
        self.model_calls[_id(run_id)] = event
        role = ("memory_assessor" if event["metadata"].get("research_role") == "memory_assessor"
                else self._model_role(parent_run_id))
        event["agent_role"] = role
        label = f"model:{role}"
        if self.pacer is not None:
            event["status"] = "waiting"
            event["pacing_wait_seconds"] = round(self.pacer.wait(self._emit, label), 2)
            event["status"] = "started"
        self._start(event, label)

    def _event(self, run_id, parent_run_id):
        return self.model_calls.setdefault(_id(run_id), {
            "kind": "model", "run_id": _id(run_id),
            "parent_run_id": _id(parent_run_id), "input_messages": None,
            "generations": [],
        })

    def on_llm_end(self, response, *, run_id, parent_run_id=None, **kwargs):
        event = self._event(run_id, parent_run_id)
        generations = []
        for batch in response.generations:
            for generation in batch:
                message = getattr(generation, "message", None)
                item = _message(message) if message is not None else {
                    "content": getattr(generation, "text", None)}
                item["content_state"] = content_state(item["content"])
                item["generation_info"] = _select(
                    getattr(generation, "generation_info", None),
                    ("finish_reason", "stop_reason", "model_name"))
                item["response_metadata"] = _select(
                    getattr(message, "response_metadata", None),
                    ("finish_reason", "stop_reason", "model_name", "model",
                     "token_usage", "model_provider"))
                item["usage_metadata"] = deepcopy(
                    getattr(message, "usage_metadata", None))
                generations.append(item)
        event["generations"] = generations
        event["llm_output"] = _select(getattr(response, "llm_output", None),
                                      ("model_name", "model", "token_usage"))
        event["status"] = "completed"
        model = event["llm_output"].get("model_name")
        if not model and generations:
            model = generations[0]["response_metadata"].get("model_name")
        self._finish(event, "END", f" model={model}" if model else "")

    def on_llm_error(self, error, *, run_id, parent_run_id=None, **kwargs):
        event = self._event(run_id, parent_run_id)
        event["status"] = "error"
        event["error_type"] = type(error).__name__
        event["status_code"] = getattr(error, "status_code", None)
        # Keep structured error identifiers, never the provider message,
        # request headers or raw failed generation (which can contain secrets).
        body = getattr(error, "body", None)
        body = body.get("error", body) if isinstance(body, dict) else {}
        body = body if isinstance(body, dict) else {}
        details = {}
        for key in ("code", "type", "param"):
            value = body.get(key) or getattr(error, key, None)
            if (isinstance(value, str) and
                    re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_.-]{0,63}", value) and
                    not value.lower().startswith(("gsk_", "sk-", "bearer"))):
                details[key] = value
        if "failed_generation" in body:
            details["has_failed_generation"] = True
        event["provider_error"] = details
        code = details.get("code")
        suffix = f" code={code}" if code else ""
        self._finish(event, "ERROR", f" {event['error_type']}{suffix}")

    def snapshot(self):
        return deepcopy({
            "contexts": list(self.contexts.values()),
            "model_calls": list(self.model_calls.values()),
        })


def create_model_trace(progress=None, pacer=None):
    # Lazy import so offline unit tests do not require LangChain.
    from langchain_core.callbacks import BaseCallbackHandler

    class CallbackRecorder(ModelTraceRecorder, BaseCallbackHandler):
        run_inline = True

    return CallbackRecorder(progress=progress, pacer=pacer)
