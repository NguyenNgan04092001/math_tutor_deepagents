"""Research V2: isolate diagnostic JSON output from unnecessary tool calls.

This is opt-in. The legacy runner, prompts, other agents, and model are unchanged.
Imports of the actual middleware package are lazy for offline unit tests.
"""
LEGACY_MODE = "legacy"
JSON_MODE = "json_object_no_tools"


def diagnostic_json_only(request, handler):
    """Match the successful development probe; never bypass tool validation."""
    settings = dict(request.model_settings or {})
    settings["response_format"] = {"type": "json_object"}
    print("Diagnostic request: JSON object mode, no tools", flush=True)
    return handler(request.override(tools=[], tool_choice=None, model_settings=settings))


def configure_subagents(specs, mode, provider):
    """Return fresh specs for V2, with middleware only on the diagnostic agent."""
    if mode == LEGACY_MODE:
        return specs
    if mode != JSON_MODE or provider != "groq":
        raise ValueError("JSON diagnostic mode requires Groq and the supported mode")
    if sum(s["name"] == "diagnostic" for s in specs) != 1:
        raise ValueError("Expected exactly one diagnostic subagent")
    from langchain.agents.middleware import wrap_model_call

    result = []
    for agent in specs:
        config = dict(agent)
        if config["name"] == "diagnostic":
            config["middleware"] = [
                *(config.get("middleware") or []), wrap_model_call(diagnostic_json_only)
            ]
        result.append(config)
    return result
