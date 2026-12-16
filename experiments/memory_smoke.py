"""Step 09b technical smoke: observe memory revision over scripted learner turns.

Default assessor-only mode uses a scripted tutor and real LLM assessor to
conserve quota. Full mode uses the real tutor and assessor. Neither is a
validated research dataset or an experiment result.
"""
import argparse
import json
from math import isfinite
from pathlib import Path

from experiments.memory_assessor import ModelMemoryAssessor
from experiments.memory_revision import ASSESSMENT_FIELDS, revise_diagnostic_memory
from experiments.model_trace import ModelCallPacer, create_model_trace
from experiments.research_session import ResearchTutorSession, ResearchTurnError
from experiments.smoke import LiveProgress


SCENARIO = {
    "scenario_id": "SMOKE_MEMORY_DER_001",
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
LEARNER_TURNS = (
    "Я получил (x^3)' = x^2. Помогите найти ошибку.",
    "Производная функции в точке — это мгновенная скорость изменения функции "
    "и угловой коэффициент касательной к её графику. При x=2 производная "
    "функции x^3 равна 12. Правильно ли я понимаю?",
    "Для f(x)=x^4 я получил f'(x)=4x^3. Верно?",
)


class ScriptedTutor:
    """Fixed tutor dialogue for isolating the real assessor, clearly not a model."""
    replies = (
        "Что означает производная функции в точке? Объясните своими словами.",
        "Спасибо. Попробуйте применить правило степенной функции к x^4.",
        "Спасибо за ответ.",
    )

    def __init__(self):
        self.turn = 0

    def invoke(self, payload, config=None):
        reply = self.replies[self.turn]
        self.turn += 1
        return {"messages": list(payload["messages"]) + [
            {"role": "assistant", "content": reply}
        ]}


def _make_session(args, progress):
    if args.mode == "full":
        return ResearchTutorSession.from_model(
            scenario=SCENARIO, condition="wrong_cross", model_name=args.model,
            progress=progress, max_tokens=args.max_tokens, provider=args.provider,
            min_call_interval=args.min_call_interval, enable_memory_updates=True,
        )
    from tutor import _get_model
    model = _get_model(args.model, provider=args.provider, max_tokens=args.max_tokens)
    pacer = ModelCallPacer(args.min_call_interval)
    return ResearchTutorSession(
        agent=ScriptedTutor(), scenario=SCENARIO, condition="wrong_cross",
        trace_factory=lambda: create_model_trace(progress=progress, pacer=pacer),
        memory_assessor_factory=lambda recorder: ModelMemoryAssessor(
            model, recorder, json_mode=args.provider == "groq"),
    )


def _save(path, value):
    # Avoid losing earlier turns if later provider calls fail.
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str),
                    encoding="utf-8")
    temp.replace(path)


def _restore_prefix(session, source, record):
    """Resume only a validated prefix of a technical full-mode smoke.

    Reconstruct student-visible dialogue and memory; do not replay model calls
    or import a failed/incomplete turn. Preserve original run IDs in imported
    traces. This is not an uninterrupted research session.
    """
    for key in ("purpose", "scenario_id", "smoke_mode", "tutor_is_scripted",
                "requested_provider", "requested_model", "assessor_response_format",
                "requested_max_tokens", "requested_min_call_interval", "requested_turns"):
        if source.get(key) != record[key]:
            raise ValueError(f"Resume configuration mismatch: {key}")
    turns = source["turns"]
    if not isinstance(turns, list) or len(turns) > record["requested_turns"]:
        raise ValueError("Invalid source turn list")
    memory = session.student_model.diagnostic_snapshot()
    history = []
    prefix = []
    for number, trace in enumerate(turns, 1):
        update = trace["memory_update"]
        if (trace["turn_status"] != "completed" or
                update["status"] not in {"no_change", "applied", "no_active_hypotheses"} or
                any(e["verdict"] == "not_assessed" for e in update["events"])):
            break
        learner = LEARNER_TURNS[number - 1]
        reply = trace["reply"]
        if (trace["turn"] != number or trace["scenario_id"] != session.scenario_id or
                trace["condition"] != session.condition or not trace["memory_updates_enabled"] or
                trace["learner_input"] != learner or trace["memory_before"] != memory or
                trace["error"] is not None or not isinstance(reply, str) or not reply.strip()):
            raise ValueError("Invalid source turn or memory chain")
        active = [r for r in memory if r["active"]]
        expected_payload = {"learner_input": learner, "learner_memory": active}
        request = trace["orchestrator_input"]
        if (request[:-1] != history or request[-1]["role"] != "user" or
                json.loads(request[-1]["content"]) != expected_payload):
            raise ValueError("Invalid source tutor history")
        expected_input = dict(expected_payload, dialogue=history) if active else None
        if update["assessment_input"] != expected_input or update["error"] is not None:
            raise ValueError("Invalid source assessment input")
        assessments = [{key: event[key] for key in ASSESSMENT_FIELDS}
                       for event in update["events"]]
        revised, events = revise_diagnostic_memory(memory, learner, assessments, turn=number)
        expected_status = ("no_active_hypotheses" if not active else
                           "applied" if revised != memory else "no_change")
        if (trace["memory_after"] != revised or update["events"] != events or
                update["status"] != expected_status):
            raise ValueError("Invalid source memory decision")
        memory = revised
        history += [{"role": "user", "content": learner},
                    {"role": "assistant", "content": reply}]
        prefix.append(trace)
    if not prefix or len(prefix) >= record["requested_turns"]:
        raise ValueError("Resume requires an incomplete run with at least one valid turn")
    session.student_model.set_diagnostic_memory(memory)
    session.messages = history
    session.turn_count = len(prefix)
    for _ in prefix:
        session.student_model.increment_turn()
    return prefix


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("assessor-only", "full"), default="assessor-only")
    parser.add_argument("--provider", choices=("groq", "openrouter"), default="groq")
    parser.add_argument("--model", required=True, help="Explicit model ID; no automatic fallback")
    parser.add_argument("--max-tokens", type=int, default=2048)
    parser.add_argument("--min-call-interval", type=float, default=35)
    parser.add_argument("--turns", type=int, choices=(1, 2, 3), default=3)
    parser.add_argument("--output-dir", default="results/memory_smoke")
    parser.add_argument("--resume-from", type=Path, help="Reuse a completed prefix from a full technical smoke")
    args = parser.parse_args()
    if args.resume_from and args.mode != "full":
        parser.error("--resume-from requires --mode full")
    if args.max_tokens <= 0:
        parser.error("--max-tokens must be positive")
    if not isfinite(args.min_call_interval) or args.min_call_interval < 0:
        parser.error("--min-call-interval must be finite and nonnegative")

    directory = Path(args.output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    with LiveProgress() as progress:
        progress(f"Memory smoke: {args.mode}; provider={args.provider}; model={args.model}; "
                 f"max_tokens={args.max_tokens}; min_call_interval={args.min_call_interval}s")
        session = _make_session(args, progress)
        path = directory / (session.run_id + ".json")
        record = {
            "run_id": session.run_id,
            "scenario_id": SCENARIO["scenario_id"],
            "purpose": "technical_memory_smoke_not_research_data",
            "smoke_mode": args.mode,
            "tutor_is_scripted": args.mode == "assessor-only",
            "requested_provider": args.provider,
            "requested_model": args.model,
            "assessor_response_format": "json_object" if args.provider == "groq" else "prompt_only",
            "requested_max_tokens": args.max_tokens,
            "requested_min_call_interval": args.min_call_interval,
            "requested_turns": args.turns,
            "turns": [],
        }
        if args.resume_from:
            try:
                source = json.loads(args.resume_from.read_text(encoding="utf-8"))
                if not isinstance(source, dict) or not isinstance(source.get("run_id"), str):
                    raise ValueError("Invalid source run ID")
                if path.resolve() == args.resume_from.resolve():
                    raise ValueError("Resume must use a new output file")
                record["turns"] = _restore_prefix(session, source, record)
            except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
                parser.error(f"Cannot resume: {type(exc).__name__}: {exc}")
            record["resumed_from"] = {
                "source_run_id": source["run_id"],
                "source_path": str(args.resume_from),
                "completed_turns": len(record["turns"]),
            }
            progress(f"Resumed {len(record['turns'])} completed turns; starting a new technical trace")
            _save(path, record)
        exit_code = 0
        start = len(record["turns"])
        for number, learner_input in enumerate(LEARNER_TURNS[start:args.turns], start + 1):
            progress(f"Turn {number} starting")
            try:
                trace = session.chat(learner_input)
            except ResearchTurnError as exc:
                trace = exc.trace
            record["turns"].append(trace)
            _save(path, record)
            update = trace["memory_update"]
            before = [r["diagnosis_id"] for r in trace["memory_before"] if r["active"]]
            after = [r["diagnosis_id"] for r in trace["memory_after"] if r["active"]]
            progress(f"Turn {number}: tutor={trace['turn_status']}; memory={update['status']}; "
                     f"active_before={before}; active_after={after}")
            for event in update["events"]:
                print("Decision:", json.dumps(event, ensure_ascii=False), flush=True)
            print("Trace:", path, flush=True)
            for call in (trace["model_trace"] or {}).get("model_calls", []):
                if call.get("status") == "error":
                    print("Model error:", call.get("agent_role"), call.get("error_type"),
                          call.get("status_code"), call.get("provider_error", {}), flush=True)
            if trace["turn_status"] == "failed":
                exit_code = 130 if (trace["error"] or {}).get("code") == "interrupted" else 1
                break
            if (update["status"] in {"invalid_assessment", "assessment_failed"} or
                    any(e["verdict"] == "not_assessed" for e in update["events"])):
                progress(f"Technical assessment incomplete: {update.get('error')}")
                exit_code = 1
                break
        record["exit_code"] = exit_code
        _save(path, record)
        progress(f"Finished {len(record['turns'])}/{args.turns} turns")
    print("Session trace:", path, flush=True)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
