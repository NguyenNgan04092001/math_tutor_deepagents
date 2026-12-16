"""One real LLM turn for connectivity/trace inspection, not research results."""
import argparse
import json
from math import isfinite
from pathlib import Path
from threading import Event, Lock, Thread
from time import monotonic

from experiments.diagnostic_conditions import CONDITIONS
from experiments.research_session import ResearchTutorSession, ResearchTurnError


class LiveProgress:
    """Console-only progress and heartbeat while a synchronous call waits."""

    def __init__(self, interval=15):
        self.interval = interval
        self.start = monotonic()
        self.last = "initializing"
        self.last_at = self.start
        self.stop_event = Event()
        self.lock = Lock()
        self.thread = None

    def _print(self, message):
        print(f"[+{monotonic() - self.start:.1f}s] {message}", flush=True)

    def __call__(self, message):
        with self.lock:
            self.last = message
            self.last_at = monotonic()
            self._print(message)

    def _heartbeat(self):
        while not self.stop_event.wait(self.interval):
            with self.lock:
                wait = monotonic() - self.last_at
                self._print(f"WAIT {wait:.1f}s since last event: {self.last}")

    def __enter__(self):
        self.thread = Thread(target=self._heartbeat, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.stop_event.set()
        self.thread.join()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--condition", choices=CONDITIONS, default="wrong_cross")
    parser.add_argument("--provider", choices=("openrouter", "groq"), default="openrouter")
    parser.add_argument("--model", default=None, help="Override the selected provider model")
    parser.add_argument("--min-call-interval", type=float, default=0,
                        help="Minimum seconds between model call starts within the session")
    parser.add_argument("--max-tokens", type=int, default=1024,
                        help="Maximum output tokens per model call (including reasoning)")
    parser.add_argument("--output-dir", default="results/smoke")
    args = parser.parse_args()
    if not isfinite(args.min_call_interval) or args.min_call_interval < 0:
        parser.error("--min-call-interval must be finite and nonnegative")
    if args.max_tokens <= 0:
        parser.error("--max-tokens must be positive")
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
    with LiveProgress() as progress:
        progress(f"Smoke start: condition={args.condition}, provider={args.provider}, "
                 f"model={args.model or 'default'}, "
                 f"max_tokens={args.max_tokens}, min_call_interval={args.min_call_interval}s")
        session = ResearchTutorSession.from_model(
            scenario=scenario, condition=args.condition, model_name=args.model,
            progress=progress, max_tokens=args.max_tokens, provider=args.provider,
            min_call_interval=args.min_call_interval,
        )
        progress("Agent initialized; invoking tutor")
        try:
            trace = session.chat("Я получил (x^3)' = x^2. Помогите найти ошибку.")
        except ResearchTurnError as exc:
            trace = exc.trace
        progress(f"Turn {trace['turn_status']}; saving trace")
    trace["requested_provider"] = args.provider
    trace["requested_model"] = args.model
    trace["requested_max_tokens"] = args.max_tokens
    trace["requested_min_call_interval"] = args.min_call_interval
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
    if (trace["error"] or {}).get("code") == "interrupted":
        return 130
    return 1 if trace["turn_status"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
