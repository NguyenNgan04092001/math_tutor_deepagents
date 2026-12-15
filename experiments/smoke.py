"""One real LLM turn for connectivity/trace inspection, not research results."""
import argparse
import json
from pathlib import Path

from experiments.diagnostic_conditions import CONDITIONS
from experiments.research_session import ResearchTutorSession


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
    trace = session.chat("Я получил (x^3)' = x^2. Помогите найти ошибку.")
    directory = Path(args.output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (session.run_id + ".json")
    path.write_text(json.dumps(trace, ensure_ascii=False, indent=2, default=str),
                    encoding="utf-8")
    print("Tutor:", trace["reply"])
    print("Root task events:", [(e["agent"], e["status"]) for e in trace["task_events"]])
    print("Trace:", path)


if __name__ == "__main__":
    main()
