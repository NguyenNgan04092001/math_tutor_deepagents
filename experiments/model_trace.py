"""Passive per-turn observation of model calls and their callback ancestry."""

from copy import deepcopy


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


class ModelTraceRecorder:
    """Collect observations without mutating messages or retrying model calls."""

    def __init__(self):
        self.contexts = {}
        self.model_calls = {}

    @staticmethod
    def _context(kind, serialized, run_id, parent_run_id, kwargs):
        return {
            "kind": kind,
            "run_id": _id(run_id),
            "parent_run_id": _id(parent_run_id),
            "name": kwargs.get("name") or (serialized or {}).get("name"),
            "metadata": _select(kwargs.get("metadata"), (
                "langgraph_node", "langgraph_checkpoint_ns", "ls_model_name",
                "ls_provider",
            )),
        }

    def on_chain_start(self, serialized, inputs, *, run_id, parent_run_id=None,
                       **kwargs):
        self.contexts[_id(run_id)] = self._context(
            "chain", serialized, run_id, parent_run_id, kwargs)

    def on_tool_start(self, serialized, input_str, *, run_id, parent_run_id=None,
                      **kwargs):
        self.contexts[_id(run_id)] = self._context(
            "tool", serialized, run_id, parent_run_id, kwargs)

    def on_chat_model_start(self, serialized, messages, *, run_id,
                            parent_run_id=None, **kwargs):
        event = self._context("model", serialized, run_id, parent_run_id, kwargs)
        event.update({
            "input_messages": [[_message(m) for m in batch] for batch in messages],
            "status": "started",
            "generations": [],
        })
        self.model_calls[_id(run_id)] = event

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

    def on_llm_error(self, error, *, run_id, parent_run_id=None, **kwargs):
        event = self._event(run_id, parent_run_id)
        event["status"] = "error"
        event["error_type"] = type(error).__name__
        event["status_code"] = getattr(error, "status_code", None)

    def snapshot(self):
        return deepcopy({
            "contexts": list(self.contexts.values()),
            "model_calls": list(self.model_calls.values()),
        })


def create_model_trace():
    # Lazy import so offline unit tests do not require LangChain.
    from langchain_core.callbacks import BaseCallbackHandler

    class CallbackRecorder(ModelTraceRecorder, BaseCallbackHandler):
        run_inline = True

    return CallbackRecorder()
