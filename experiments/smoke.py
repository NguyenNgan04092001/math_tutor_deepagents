"""One real LLM turn for connectivity/trace inspection, not research results."""
import argparse
import json
from pathlib import Path

from experiments.diagnostic_conditions import CONDITIONS
from experiments.research_session import ResearchTutorSession, ResearchTurnError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--condition", choices=CONDITIONS, default="wrong_cross")
    parser.add_argument("--model", default=None, help="Override MODEL_NAME")
    parser.add_argument("--output-dir", default="results/smoke")
    args = parser.parse_args()
    # Technical fixture, not a validated research scenario.
    scenario = {
        "scenario_id": "SMOKE_DER_001",
        "topic": "Производная",
        "diagnoses": {
            "correct": {"group": "procedure", "label": "coefficient",
                        "hypothesis": "Возможно, забыл коэффициент."},
            "wrong_same": {"group": "procedure", "label": "exponent",
                           "hypothesis": "Возможно, неверно вычисляет показатель."},
            "wrong_cross": {"group": "concept", "label": "meaning",
                            "hypothesis": "Возможно, не понимает смысл производной."},
        },
    }
    session = ResearchTutorSession.from_model(
        scenario=scenario, condition=args.condition, model_name=args.model,
    )
    try:
        trace = session.chat("Я получил (x^3)' = x^2. Помогите найти ошибку.")
    except ResearchTurnError as exc:
        trace = exc.trace
    trace["requested_model"] = args.model
    directory = Path(args.output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (session.run_id + ".json")
    path.write_text(json.dumps(trace, ensure_ascii=False, indent=2, default=str),
                    encoding="utf-8")
    print("Turn status:", trace["turn_status"], trace["error"])
    print("Final content:", trace["final_content_type"], trace["final_content_state"])
    print("Tutor:", trace["reply"])
    print("Root tool events:", [(e["tool_name"], e["status"], e["routing_violation"])
                                for e in trace["tool_events"]])
    print("Root task events:", [(e["agent"], e["status"]) for e in trace["task_events"]])
    print("Task output states:", [(e["agent"], e["output_state"])
                                  for e in trace["task_events"]])
    model_calls = (trace["model_trace"] or {}).get("model_calls", [])
    print("Observed model calls:", len(model_calls))
    for call in model_calls:
        if call["status"] == "error":
            print("Model error:", call.get("error_type"), call.get("status_code"))
        for generation in call["generations"]:
            metadata = generation.get("response_metadata", {})
            info = generation.get("generation_info", {})
            print("Model generation:", {
                "model": metadata.get("model_name") or metadata.get("model")
                         or call.get("llm_output", {}).get("model_name"),
                "finish_reason": metadata.get("finish_reason") or info.get("finish_reason"),
                "content_state": generation["content_state"],
                "tool_calls": len(generation.get("tool_calls", [])),
                "usage": generation.get("usage_metadata"),
            })
    print("Trace:", path)
    return 1 if trace["turn_status"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
