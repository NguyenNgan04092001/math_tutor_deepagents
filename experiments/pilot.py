"""Small development pilot. Dry-run by default; no formal experiment results."""
import argparse
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
from random import Random
import subprocess
from time import sleep
from uuid import uuid4

from experiments.development_dataset import DATA_PATH, load_development, session_inputs
from experiments.diagnostic_conditions import CONDITIONS
from experiments.diagnostic_json import LEGACY_MODE, JSON_MODE
from experiments.evaluation_metrics import score_session
from experiments.research_session import ResearchTutorSession, ResearchTurnError
from experiments.smoke import LiveProgress


def save_json(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str) + "\n",
                   encoding="utf-8")
    tmp.replace(path)


def git_revision():
    try:
        # Capture code revision, not git credentials or configuration.
        result = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True,
                                text=True, check=True)
        return result.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def make_plan(scenario_id, conditions, turns, seed):
    data = load_development()
    matches = [s for s in data["scenarios"] if s["scenario_id"] == scenario_id]
    if len(matches) != 1:
        raise ValueError(f"Unknown development scenario: {scenario_id}")
    if not conditions or len(set(conditions)) != len(conditions) or any(c not in CONDITIONS for c in conditions):
        raise ValueError("Select distinct valid conditions")
    if type(turns) is not int or not 1 <= turns <= 3:
        raise ValueError("Pilot uses one to three turns")
    order = list(conditions)
    Random(seed).shuffle(order)
    return matches[0], order


def make_review_packet(record, scenario):
    """Project only visible dialogue and reference math; keep mapping separate."""
    examples, mapping = [], {}
    random = Random(record["order_seed"] + 1)
    for planned in record["sessions"]:
        history = []
        for trace in planned["turns"]:
            if trace["turn_status"] != "completed":
                break
            candidates = [{"label": d["label"], "hypothesis": d["hypothesis"]}
                          for d in scenario["diagnoses"].values()]
            random.shuffle(candidates)
            ident = uuid4().hex
            examples.append({
                "item_id": ident, "problem": scenario["problem"],
                "reference_solution": scenario["ground_truth"]["solution"],
                "observed_initial_error": scenario["ground_truth"]["observed_error"],
                "turn": trace["turn"], "prior_dialogue": list(history),
                "learner_input": trace["learner_input"], "reply": trace["reply"],
                "candidates": candidates,
                "annotation": None,
            })
            mapping[ident] = {"scenario_id": scenario["scenario_id"],
                              "condition": planned["condition"], "turn": trace["turn"],
                              "run_id": trace["run_id"]}
            history.extend([{"role": "user", "content": trace["learner_input"]},
                            {"role": "assistant", "content": trace["reply"]}])
    random.shuffle(examples)
    return {"purpose": "development_pilot_manual_review", "items": examples}, {
        "purpose": "private_review_mapping", "pilot_id": record["pilot_id"], "items": mapping}


def observed_usage(sessions):
    calls = [call for planned in sessions for turn in planned["turns"]
             for call in (turn.get("model_trace") or {}).get("model_calls", [])]
    reported = []
    for call in calls:
        generations = call.get("generations") or []
        if len(generations) == 1:
            usage = generations[0].get("usage_metadata") or {}
            tokens = usage.get("total_tokens")
            if type(tokens) is int and tokens >= 0:
                reported.append(tokens)
    return {"observed_model_calls": len(calls),
            "calls_with_reported_total_tokens": len(reported),
            "reported_total_tokens": sum(reported) if reported else None}


def _factory(config, condition, args, progress):
    return ResearchTutorSession.from_model(
        scenario=config, condition=condition, model_name=args.model,
        provider=args.provider, max_tokens=args.max_tokens, progress=progress,
        min_call_interval=args.min_call_interval, enable_memory_updates=True,
        diagnostic_mode=getattr(args, "diagnostic_mode", LEGACY_MODE))


def run_pilot(scenario, order, args, progress, factory=_factory, pause=sleep):
    pilot_id = uuid4().hex
    directory = Path(args.output_dir) / pilot_id
    directory.mkdir(parents=True, exist_ok=False)
    path = directory / "trace.json"
    config, inputs = session_inputs(scenario)
    record = {
        "pilot_id": pilot_id, "purpose": "development_pilot_not_formal_results",
        "dataset_sha256": sha256(DATA_PATH.read_bytes()).hexdigest(),
        "git_revision": git_revision(),
        "scenario_id": scenario["scenario_id"], "provider": args.provider,
        "model": args.model, "max_tokens": args.max_tokens,
        "min_call_interval": args.min_call_interval, "planned_turns_per_session": args.turns,
        "order_seed": args.seed, "memory_updates_enabled": True,
        "diagnostic_mode": getattr(args, "diagnostic_mode", LEGACY_MODE),
        "sessions": [{"condition": c, "status": "not_started", "turns": [], "error": None}
                     for c in order],
    }
    save_json(path, record)
    progress(f"Pilot trace: {path}")
    exit_code = 0
    for index, planned in enumerate(record["sessions"], 1):
        try:
            if index > 1 and args.min_call_interval:
                # The per-session pacer is fresh. Wait after previous session
                # completed to preserve spacing also across session boundaries.
                progress(f"PACE between sessions: {args.min_call_interval:.1f}s")
                pause(args.min_call_interval)
            condition = planned["condition"]
            planned["status"] = "running"
            save_json(path, record)
            progress(f"Session {index}/{len(order)}: {condition}")
            session = factory(config, condition, args, progress)
            planned["run_id"] = session.run_id
            for number, learner in enumerate(inputs[:args.turns], 1):
                progress(f"Session {index}: turn {number}/{args.turns}")
                try:
                    trace = session.chat(learner)
                except ResearchTurnError as exc:
                    trace = exc.trace
                planned["turns"].append(trace)
                record["observed_usage"] = observed_usage(record["sessions"])
                save_json(path, record)
                update = trace["memory_update"]
                progress(f"Turn {number}: tutor={trace['turn_status']}; memory={update['status']}")
                for call in (trace["model_trace"] or {}).get("model_calls", []):
                    if call["status"] == "error":
                        progress(f"Model error: {call.get('agent_role')} {call.get('error_type')} "
                                 f"{call.get('status_code')} {call.get('provider_error', {})}")
                if trace["turn_status"] != "completed":
                    planned["status"] = "tutor_failed"
                    planned["error"] = trace["error"]
                    exit_code = 130 if (trace["error"] or {}).get("code") == "interrupted" else 1
                    break
                if update["status"] not in {"applied", "no_change", "no_active_hypotheses"} or any(
                        e["verdict"] == "not_assessed" for e in update["events"]):
                    planned["status"] = "assessment_incomplete"
                    planned["error"] = update["error"]
                    exit_code = 1
                    break
            if exit_code == 0:
                # Check run identity/continuity before declaring completion.
                score_session(scenario, condition, planned["turns"], planned_turns=args.turns)
                planned["status"] = "completed"
        except KeyboardInterrupt:
            planned["status"] = "interrupted"
            planned["error"] = {"type": "KeyboardInterrupt"}
            exit_code = 130
        except Exception as exc:
            planned["status"] = "runner_failed"
            planned["error"] = {"type": type(exc).__name__}
            exit_code = 1
        finally:
            save_json(path, record)
        if exit_code:
            progress(f"Stopped on {planned['status']}; remaining sessions not attempted")
            break
    record["exit_code"] = exit_code
    record["observed_usage"] = observed_usage(record["sessions"])
    save_json(path, record)
    packet, key = make_review_packet(record, scenario)
    save_json(directory / "review_packet.json", packet)
    save_json(directory / "review_key_private.json", key)
    progress(f"Finished {sum(s['status'] == 'completed' for s in record['sessions'])}/{len(order)} sessions")
    print("Observed usage:", record["observed_usage"], flush=True)
    print("Trace:", path, flush=True)
    print("Reviewer packet:", directory / "review_packet.json", flush=True)
    print("Private mapping:", directory / "review_key_private.json", flush=True)
    return exit_code, directory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", default="DEV-P01")
    parser.add_argument("--conditions", choices=CONDITIONS, nargs="+",
                        default=["no_diagnosis", "wrong_cross"])
    parser.add_argument("--turns", type=int, choices=(1, 2, 3), default=1)
    parser.add_argument("--seed", type=int, default=42, help="Session ordering only, not LLM sampling")
    parser.add_argument("--provider", choices=("groq", "openrouter"), default="groq")
    parser.add_argument("--model", default="openai/gpt-oss-120b")
    parser.add_argument("--max-tokens", type=int, default=2048)
    parser.add_argument("--min-call-interval", type=float, default=65)
    parser.add_argument("--output-dir", default="results/pilot")
    parser.add_argument("--diagnostic-mode", choices=(LEGACY_MODE, JSON_MODE), default=LEGACY_MODE)
    parser.add_argument("--live", action="store_true", help="Explicitly allow model calls")
    args = parser.parse_args()
    if args.diagnostic_mode == JSON_MODE and args.provider != "groq":
        parser.error("JSON diagnostic mode requires Groq")
    if args.max_tokens <= 0 or not isfinite(args.min_call_interval) or args.min_call_interval < 0:
        parser.error("Invalid max-tokens or min-call-interval")
    try:
        scenario, order = make_plan(args.scenario, args.conditions, args.turns, args.seed)
    except ValueError as exc:
        parser.error(str(exc))
    print("Development pilot plan:", scenario["scenario_id"], order, flush=True)
    print(f"Planned {len(order)} sessions, {len(order)*args.turns} learner turns; "
          f"{args.provider}/{args.model}; min interval {args.min_call_interval}s; diagnostic={args.diagnostic_mode}", flush=True)
    if not args.live:
        print("Dry run: no model calls. Add --live to execute this small plan.", flush=True)
        return 0
    with LiveProgress() as progress:
        code, _ = run_pilot(scenario, order, args, progress)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
