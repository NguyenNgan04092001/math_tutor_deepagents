"""Quota-aware formal runner. Default is dry-run; draft protocol forbids live.

All attempts are kept; a stopped process never joins turns from distinct runs.
The local budget is a conservative planning guard, not a provider quota counter
or a guaranteed hard spending limit. Keep the provider's Free Plan enabled.
"""
import argparse
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
from random import Random
import subprocess
import sys
from time import sleep
from uuid import uuid4

from experiments.diagnostic_conditions import CONDITIONS
from experiments.diagnostic_json import LEGACY_MODE, JSON_MODE
from experiments.evaluation_metrics import score_session
from experiments.pilot import save_json, git_revision, observed_usage
from experiments.research_session import ResearchTutorSession, ResearchTurnError
from experiments.smoke import LiveProgress
from experiments.test_dataset import TEST_DATA_PATH, load_test, session_inputs

PROTOCOL_PATH = Path(__file__).with_name("formal_protocol.json")
DEFAULT_DIR = Path("results/formal/conference_v1")
V2_PROTOCOL_PATH = Path(__file__).with_name("formal_protocol_v2.json")
V2_DEFAULT_DIR = Path("results/formal/conference_v2")
VALID_MEMORY = {"applied", "no_change", "no_active_hypotheses"}
FIXED = {
    "schema_version": 1, "provider": "groq", "model": "openai/gpt-oss-120b",
    "temperature": 0.3, "max_tokens": 2048, "min_call_interval": 65,
    "turns": 3, "repetitions": 1, "order_seed": 42,
    "memory_updates_enabled": True, "daily_attempt_cap": 24,
    "daily_token_budget": 195000, "daily_request_budget": 95,
    "session_token_reserve": 45000, "session_request_reserve": 24,
    "missing_call_token_reserve": 8000, "retry_max": 1,
}

V2_FIXED = {**FIXED, "schema_version": 2, "diagnostic_mode": JSON_MODE}
V2_REQUEST_TIMEOUT = 120.0
HANG_SESSION_ID = "TEST-P01:wrong_cross"
HANG_DAY = "2026-12-19"
PERMISSION_DAY = "2026-12-21"
FINAL_TIMEOUT_DAY = "2026-12-23"
FINAL_TIMEOUT_SESSION = "TEST-R02:no_diagnosis"
FINAL_TIMEOUT_PREVIOUS_REVISION = "3ea74455026eab6629302700e11c27b002f38aa8"
FINAL_TIMEOUT_MARKER = "audited_second_attempt_first_call_timeout"
PERMISSION_SESSIONS = frozenset({
    "TEST-C01:correct", "TEST-R02:wrong_same", "TEST-R02:no_diagnosis",
    "TEST-R02:correct", "TEST-R02:wrong_cross",
})


def now_utc():
    return datetime.now(timezone.utc).isoformat()


def load_protocol(path=PROTOCOL_PATH, dataset_path=TEST_DATA_PATH, *, protocol_version=1):
    if protocol_version not in {1, 2}:
        raise ValueError("Unsupported protocol version")
    fixed = FIXED if protocol_version == 1 else V2_FIXED
    p = json.loads(Path(path).read_text(encoding="utf-8"))
    if set(p) != set(fixed) | {"dataset_sha256", "status"}:
        raise ValueError("Unexpected protocol fields")
    if any(type(p[k]) is not type(v) or p[k] != v for k, v in fixed.items()):
        raise ValueError("Protocol configuration differs from planned settings")
    if p["status"] not in {"draft", "frozen"}:
        raise ValueError("Unknown protocol status")
    if p["dataset_sha256"] != sha256(Path(dataset_path).read_bytes()).hexdigest():
        raise ValueError("Dataset hash differs from protocol")
    return p


def build_schedule(data, seed):
    """Fixed one-repetition schedule; rotate conditions for positional balance."""
    rng = Random(seed)
    ids = sorted(s["scenario_id"] for s in data["scenarios"])
    rng.shuffle(ids)
    order = list(CONDITIONS)
    rng.shuffle(order)
    schedule = []
    for n, scenario_id in enumerate(ids):
        k = n % len(order)
        for condition in order[k:] + order[:k]:
            schedule.append({"session_id": f"{scenario_id}:{condition}",
                             "scenario_id": scenario_id, "condition": condition,
                             "attempts": []})
    return schedule


def dependency_snapshot():
    packages = {}
    for name in ("deepagents", "langchain", "langchain-core", "langchain-groq",
                 "langgraph", "groq", "pydantic"):
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = None
    return {"python": sys.version.split()[0], "packages": packages}


def new_record(data, protocol, revision, deps):
    if protocol["status"] != "frozen" or not revision:
        raise ValueError("Formal live runs require frozen protocol and Git revision")
    return {"experiment_id": uuid4().hex, "purpose": ("formal_conference_exploratory_v2" if protocol["schema_version"] == 2
                        else "formal_conference_exploratory"),
            "created_at": now_utc(), "protocol": deepcopy(protocol),
            "git_revision": revision, "dependencies": deepcopy(deps),
            "sessions": build_schedule(data, protocol["order_seed"])}


def check_record(record, data, protocol, revision, deps):
    if (record["protocol"] != protocol or record["git_revision"] != revision
            or record["dependencies"] != deps):
        raise ValueError("Frozen protocol, code revision or dependencies changed")
    expected = build_schedule(data, protocol["order_seed"])
    actual = [{**s, "attempts": []} for s in record["sessions"]]
    if actual != expected:
        raise ValueError("Stored manifest order or session identity changed")
    scenarios = {s["scenario_id"]: s for s in data["scenarios"]}
    seen_runs = set()
    permission_audit = record.get("permission_recovery_amendment")
    final_audit = record.get("final_timeout_recovery_amendment")
    permission_revision = revision
    if final_audit is not None:
        if (protocol["schema_version"] != 2 or not permission_audit
                or final_audit.get("old_git_revision") != FINAL_TIMEOUT_PREVIOUS_REVISION
                or final_audit.get("new_git_revision") != revision
                or revision == FINAL_TIMEOUT_PREVIOUS_REVISION
                or final_audit.get("session_id") != FINAL_TIMEOUT_SESSION
                or final_audit.get("protocol_unchanged") is not True
                or final_audit.get("planning_usage_before") != final_audit.get("planning_usage_after")):
            raise ValueError("Invalid final timeout incident audit")
        permission_revision = final_audit["old_git_revision"]
        target = next(s for s in record["sessions"] if s["session_id"] == FINAL_TIMEOUT_SESSION)
        if (not approved_final_timeout(target, record)
                or len(target["attempts"]) not in {2, 3}
                or final_audit.get("attempts_at_amendment") != len(all_attempts(record)) - (len(target["attempts"]) - 2)
                or (len(target["attempts"]) == 3 and target["attempts"][-1]["status"] == "retry_pending")):
            raise ValueError("Invalid final timeout recovery attempt history")
    if permission_audit:
        if (protocol["schema_version"] != 2
                or permission_audit.get("new_git_revision") != permission_revision
                or set(permission_audit.get("recovery_attempts", {})) != PERMISSION_SESSIONS
                or permission_audit.get("protocol_unchanged") is not True):
            raise ValueError("Invalid permission incident audit")
    for session in record["sessions"]:
        attempts = session["attempts"]
        if permission_audit and session["session_id"] in PERMISSION_SESSIONS:
            if (not attempts or not approved_permission(attempts[0], session["session_id"], record)):
                raise ValueError("Missing or invalid permission recovery marker")
        limit = 3 if approved_final_timeout(session, record) else 1 + protocol["retry_max"]
        if len(attempts) > limit:
            raise ValueError("Too many attempts for session")
        if len(attempts) >= 2 and not (attempts[0]["status"] == "retry_pending" or approved_hang(attempts[0])
                                       or approved_permission(attempts[0], session["session_id"], record)):
            raise ValueError("Retry without recorded eligible failure")
        for a in attempts:
            if "hang_recovery" in a:
                amendment = record.get("hang_timeout_amendment", {})
                if (protocol["schema_version"] != 2 or session["session_id"] != HANG_SESSION_ID
                        or a is not attempts[0] or not approved_hang(a)
                        or amendment.get("recovery_attempt_id") != a["attempt_id"]):
                    raise ValueError("Invalid audited hang recovery")
            if "permission_recovery" in a:
                if (protocol["schema_version"] != 2 or a is not attempts[0]
                        or not approved_permission(a, session["session_id"], record)):
                    raise ValueError("Invalid audited permission recovery")
            if "final_timeout_recovery" in a:
                if (len(attempts) < 2 or a is not attempts[1]
                        or not approved_final_timeout(session, record)):
                    raise ValueError("Invalid audited final timeout recovery")
            if a["run_id"] is not None:
                if a["run_id"] in seen_runs or any(t["run_id"] != a["run_id"] for t in a["turns"]):
                    raise ValueError("Repeated run ID or mixed-run trace")
                seen_runs.add(a["run_id"])
            elif a["turns"]:
                raise ValueError("Trace without attempt run ID")
            score_session(scenarios[session["scenario_id"]], session["condition"],
                          a["turns"], planned_turns=protocol["turns"])
            if a["status"] == "completed" and (len(a["turns"]) != protocol["turns"]
                    or any(_status(t) != "completed_turn" for t in a["turns"])):
                raise ValueError("Invalid completed attempt")


def selected_attempt(session):
    """Use first completed attempt, otherwise first attempt, never mix turns."""
    return next((a for a in session["attempts"] if a["status"] == "completed"),
                session["attempts"][0] if session["attempts"] else None)


def verified_first_call_hang(attempt):
    """Narrow incident predicate: first turn, single failed root call, long Ctrl-C."""
    turns = attempt.get("turns", [])
    if (attempt.get("status") != "interrupted" or len(turns) != 1
            or (attempt.get("error") or {}).get("code") != "interrupted"
            or (attempt.get("ended_at") or "")[:10] != HANG_DAY
            or (attempt.get("started_at") or "")[:10] != HANG_DAY):
        return False
    turn = turns[0]
    calls = (turn.get("model_trace") or {}).get("model_calls", [])
    if (turn.get("turn") != 1 or turn.get("turn_status") != "failed"
            or (turn.get("error") or {}).get("code") != "interrupted"
            or (turn.get("error") or {}).get("type") != "KeyboardInterrupt"
            or turn.get("reply") is not None or len(calls) != 1
            or turn.get("memory_update", {}).get("status") != "skipped_tutor_failed"
            or turn.get("tool_events") or turn.get("task_events")):
        return False
    call = calls[0]
    elapsed = call.get("duration_seconds")
    return (call.get("agent_role") == "orchestrator"
            and call.get("status") == "error"
            and call.get("error_type") == "KeyboardInterrupt"
            and call.get("status_code") is None
            and not call.get("generations")
            and isinstance(elapsed, (int, float)) and elapsed >= V2_REQUEST_TIMEOUT)


def approved_hang(attempt):
    return (attempt.get("hang_recovery") == "operator_confirmed_first_call_hang"
            and verified_first_call_hang(attempt))


def verified_permission_failure(attempt):
    """Only a no-reply first-call 403 on the recorded incident day."""
    turns = attempt.get("turns", [])
    if (attempt.get("status") != "tutor_failed" or len(turns) != 1
            or (attempt.get("started_at") or "")[:10] != PERMISSION_DAY
            or (attempt.get("ended_at") or "")[:10] != PERMISSION_DAY
            or (attempt.get("error") or {}).get("code") != "agent_invoke_failed"
            or (attempt.get("error") or {}).get("type") != "PermissionDeniedError"):
        return False
    turn = turns[0]
    calls = (turn.get("model_trace") or {}).get("model_calls", [])
    return (turn.get("turn") == 1 and turn.get("turn_status") == "failed"
            and turn.get("reply") is None
            and (turn.get("error") or {}).get("code") == "agent_invoke_failed"
            and (turn.get("error") or {}).get("type") == "PermissionDeniedError"
            and turn.get("memory_update", {}).get("status") == "skipped_tutor_failed"
            and not turn.get("tool_events") and not turn.get("task_events")
            and len(calls) == 1 and calls[0].get("agent_role") == "orchestrator"
            and calls[0].get("status") == "error"
            and calls[0].get("error_type") == "PermissionDeniedError"
            and calls[0].get("status_code") == 403
            and not calls[0].get("generations"))


def approved_permission(attempt, session_id, record):
    audit = record.get("permission_recovery_amendment", {})
    ids = audit.get("recovery_attempts", {})
    return (attempt.get("permission_recovery") == "audited_first_call_permission_denied"
            and session_id in PERMISSION_SESSIONS
            and ids.get(session_id) == attempt.get("attempt_id")
            and verified_permission_failure(attempt))


def verified_final_timeout(attempt):
    """Second attempt on the incident day; no response or generated tool call."""
    turns = attempt.get("turns", [])
    error = {"code": "agent_invoke_failed", "type": "APITimeoutError"}
    if (attempt.get("status") != "tutor_failed" or len(turns) != 1
            or attempt.get("error") != error
            or (attempt.get("started_at") or "")[:10] != FINAL_TIMEOUT_DAY
            or (attempt.get("ended_at") or "")[:10] != FINAL_TIMEOUT_DAY):
        return False
    turn = turns[0]
    calls = (turn.get("model_trace") or {}).get("model_calls", [])
    return (turn.get("turn") == 1 and turn.get("turn_status") == "failed"
            and turn.get("reply") is None and turn.get("error") == error
            and turn.get("memory_update", {}).get("status") == "skipped_tutor_failed"
            and not turn.get("tool_events") and not turn.get("task_events")
            and len(calls) == 1 and calls[0].get("agent_role") == "orchestrator"
            and calls[0].get("status") == "error"
            and calls[0].get("error_type") == "APITimeoutError"
            and calls[0].get("status_code") is None
            and not calls[0].get("generations"))


def approved_final_timeout(session, record):
    attempts = session["attempts"]
    audit = record.get("final_timeout_recovery_amendment") or {}
    return (session["session_id"] == FINAL_TIMEOUT_SESSION
            and audit.get("session_id") == FINAL_TIMEOUT_SESSION
            and len(attempts) in {2, 3}
            and approved_permission(attempts[0], session["session_id"], record)
            and attempts[1].get("final_timeout_recovery") == FINAL_TIMEOUT_MARKER
            and audit.get("permission_attempt_id") == attempts[0]["attempt_id"]
            and audit.get("timeout_attempt_id") == attempts[1]["attempt_id"]
            and verified_final_timeout(attempts[1]))


def session_state(session):
    if not session["attempts"]:
        return "not_started"
    last = session["attempts"][-1]
    return ("retry_pending" if last["status"] == "retry_pending" or approved_hang(last)
            or (last.get("permission_recovery") == "audited_first_call_permission_denied"
                and verified_permission_failure(last)
                and session["session_id"] in PERMISSION_SESSIONS)
            or (session["session_id"] == FINAL_TIMEOUT_SESSION
                and len(session["attempts"]) == 2
                and last.get("final_timeout_recovery") == FINAL_TIMEOUT_MARKER
                and verified_final_timeout(last))
            else last["status"])


def all_attempts(record):
    return [a for s in record["sessions"] for a in s["attempts"]]


def attempt_usage(attempt, protocol):
    u = observed_usage([attempt])
    missing = u["observed_model_calls"] - u["calls_with_reported_total_tokens"]
    token_estimate = (u["reported_total_tokens"] or 0) + missing * protocol["missing_call_token_reserve"]
    requests = u["observed_model_calls"]
    # A crash or interrupt may leave an unrecorded in-flight turn. Reserve at
    # least a full session for local planning, not as measured provider usage.
    if (attempt["status"] in {"running", "interrupted", "runner_failed", "budget_interrupted"}
            and not approved_hang(attempt)):
        token_estimate = max(token_estimate, protocol["session_token_reserve"])
        requests = max(requests, protocol["session_request_reserve"])
    return token_estimate, requests


def daily_usage(record, day):
    attempts = [a for a in all_attempts(record)
                if a["started_at"][:10] <= day <= (a.get("ended_at") or day)[:10]]
    estimates = [attempt_usage(a, record["protocol"]) for a in attempts]
    return {"attempts": len(attempts), "tokens": sum(t for t, _ in estimates),
            "requests": sum(r for _, r in estimates)}


def reported_daily_tokens(record, day):
    """Known observed tokens; do not treat reserve estimates as measured usage."""
    if record is None:
        return 0
    attempts = [a for a in all_attempts(record)
                if a["started_at"][:10] <= day <= (a.get("ended_at") or day)[:10]]
    return observed_usage(attempts)["reported_total_tokens"] or 0


def reconcile_provider_quota(record, old_record, day, total_tokens, other_requests):
    """Use a fresh operator-reported whole-account daily total as this run's baseline.

    Keep the local reserve for all subsequent calls. Never erase historical usage.
    The dashboard total is an operator input, not a provider API verification.
    """
    if record["protocol"]["schema_version"] != 2:
        raise ValueError("Provider snapshot is only supported for V2")
    if type(total_tokens) is not int or total_tokens < 0:
        raise ValueError("Provider total must be a nonnegative integer")
    if type(other_requests) is not int or other_requests < 0:
        raise ValueError("Other requests must be a nonnegative integer")
    if any(a["status"] == "running" for a in all_attempts(record)):
        raise ValueError("Cannot reconcile quota while an attempt is recorded as running")
    local = daily_usage(record, day)
    known_v1 = reported_daily_tokens(old_record, day)
    known_v2 = reported_daily_tokens(record, day)
    if total_tokens < known_v1 + known_v2:
        raise ValueError("Dashboard total is below the recorded reported tokens; refresh and round up")
    if old_record is not None and other_requests < daily_usage(old_record, day)["requests"]:
        raise ValueError("Outside request count must include V1")
    previous = record.get("provider_quota_snapshots", [])
    for snapshot in previous:
        if snapshot["utc_day"] == day:
            since = max(0, known_v2 - snapshot["v2_reported_tokens_before"])
            if total_tokens < snapshot["operator_reported_total_tokens"] + since:
                raise ValueError("Dashboard total is stale relative to a previous snapshot and subsequent V2 calls")
    outside = max(0, total_tokens - local["tokens"])
    snapshot = {
        "utc_time": now_utc(), "utc_day": day,
        "source": "operator_reported_provider_dashboard_total",
        "operator_reported_total_tokens": total_tokens,
        "v1_reported_tokens": known_v1,
        "v2_reported_tokens_before": known_v2,
        "v2_planning_tokens_before": local["tokens"],
        "effective_other_tokens": outside,
        "other_requests": other_requests,
        "attempts_at_snapshot": len(all_attempts(record)),
    }
    record.setdefault("provider_quota_snapshots", []).append(snapshot)
    return outside, snapshot


def can_start(record, day, other_tokens=0, other_requests=0):
    p = record["protocol"]
    u = daily_usage(record, day)
    return (u["attempts"] < p["daily_attempt_cap"]
            and u["tokens"] + other_tokens + p["session_token_reserve"] <= p["daily_token_budget"]
            and u["requests"] + other_requests + p["session_request_reserve"] <= p["daily_request_budget"])


def retryable(trace):
    """Only explicit transient provider errors; no retry of bad model outputs."""
    tutor_failure = (trace.get("turn_status") == "failed"
                     and (trace.get("error") or {}).get("code") == "agent_invoke_failed")
    assessor_failure = (trace.get("turn_status") == "completed"
                        and trace.get("memory_update", {}).get("status") == "assessment_failed")
    if not (tutor_failure or assessor_failure):
        return False
    calls = (trace.get("model_trace") or {}).get("model_calls", [])
    errors = [c for c in calls if c.get("status") == "error"]
    if any(c.get("status_code") == 400 for c in errors):
        return False
    return any(c.get("status_code") == 429
               or (type(c.get("status_code")) is int and 500 <= c["status_code"] <= 599)
               or c.get("error_type") in {"APITimeoutError", "APIConnectionError", "TimeoutError", "ConnectionError"}
               for c in errors)


def connection_only_retry(attempt):
    """Defer only a recorded network failure, never an HTTP/provider rejection."""
    if not attempt["turns"]:
        return False
    trace = attempt["turns"][-1]
    if not retryable(trace):
        return False
    errors = [c for c in (trace.get("model_trace") or {}).get("model_calls", [])
              if c.get("status") == "error"]
    return bool(errors) and all(
        c.get("status_code") is None and c.get("error_type") in {
            "APIConnectionError", "APITimeoutError", "ConnectionError", "TimeoutError"}
        for c in errors)


def _factory(config, condition, protocol, progress):
    return ResearchTutorSession.from_model(
        scenario=config, condition=condition, model_name=protocol["model"],
        provider=protocol["provider"], max_tokens=protocol["max_tokens"],
        min_call_interval=protocol["min_call_interval"], progress=progress,
        enable_memory_updates=True,
        diagnostic_mode=protocol.get("diagnostic_mode", LEGACY_MODE),
        **({"request_timeout": V2_REQUEST_TIMEOUT} if protocol["schema_version"] == 2 else {}))


def _status(trace):
    if trace["turn_status"] != "completed":
        return "interrupted" if (trace["error"] or {}).get("code") == "interrupted" else "tutor_failed"
    u = trace["memory_update"]
    if u["status"] not in VALID_MEMORY or any(e["verdict"] == "not_assessed" for e in u["events"]):
        return "assessment_incomplete"
    return "completed_turn"


def run_batch(record, data, path, progress, *, other_tokens=0, other_requests=0,
              factory=_factory, pause=sleep, clock=now_utc, defer_connection_retries=False, confirm_hang_snapshot=False):
    """Run ordered sessions until conservative local budget or a transient error."""
    if record["protocol"]["status"] != "frozen":
        raise ValueError("Draft protocol forbids formal runs")
    p = record["protocol"]
    if defer_connection_retries and p["schema_version"] != 2:
        raise ValueError("Connection deferral is V2-only")
    scenarios = {s["scenario_id"]: s for s in data["scenarios"]}
    # A stale running record means process terminated; preserve the prefix.
    for a in all_attempts(record):
        if a["status"] == "running":
            a["status"] = "interrupted"
            a["ended_at"] = clock()
            a["error"] = {"code": "stale_running_attempt"}
    save_json(path, record)
    for planned in record["sessions"]:
        state = session_state(planned)
        if state not in {"not_started", "retry_pending"}:
            continue
        if (state == "retry_pending" and planned["attempts"]
                and planned["attempts"][-1].get("permission_recovery")
                    == "audited_first_call_permission_denied"
                and not approved_permission(planned["attempts"][-1],
                                            planned["session_id"], record)):
            raise ValueError("Unapproved permission retry")
        final_retry = (state == "retry_pending"
                       and len(planned["attempts"]) == 2
                       and approved_final_timeout(planned, record))
        if state == "retry_pending" and len(planned["attempts"]) > p["retry_max"] and not final_retry:
            raise ValueError("Retry exceeds the authorized attempt limit")
        same_day_hang = (state == "retry_pending" and approved_hang(planned["attempts"][-1])
                         and planned["attempts"][-1]["ended_at"][:10] == clock()[:10])
        if same_day_hang:
            # Require reconciled dashboard baseline for this exact attempt count.
            snapshots = record.get("provider_quota_snapshots", [])
            current = daily_usage(record, clock()[:10])
            if not confirm_hang_snapshot or not any(s["utc_day"] == clock()[:10]
                       and s["attempts_at_snapshot"] == len(all_attempts(record))
                       and s["v2_planning_tokens_before"] == current["tokens"]
                       and s["effective_other_tokens"] == other_tokens
                       and s["other_requests"] == other_requests for s in snapshots):
                progress("Audited hang retry requires a refreshed provider quota snapshot today.")
                break
        if (state == "retry_pending" and not same_day_hang
                and not (final_retry and planned["attempts"][-1]["ended_at"][:10] == clock()[:10])
                and planned["attempts"][-1]["ended_at"][:10] >= clock()[:10]):
            previous = planned["attempts"][-1]
            timestamp = clock()
            if (defer_connection_retries and previous["ended_at"][:10] == timestamp[:10]
                    and connection_only_retry(previous)):
                audit = record.setdefault("connection_retry_deferrals", [])
                if not any(e["attempt_id"] == previous["attempt_id"] for e in audit):
                    audit.append({"utc_time": timestamp, "utc_day": timestamp[:10],
                                  "session_id": planned["session_id"],
                                  "attempt_id": previous["attempt_id"],
                                  "reason": "connection_only_retry_deferred_to_later_utc_day"})
                    save_json(path, record)
                progress(f"DEFER {planned['session_id']}: connection retry remains pending until a later UTC day")
                continue
            progress("Transient failure recorded. Resume on a later UTC day after checking provider quota.")
            break
        if not can_start(record, clock()[:10], other_tokens, other_requests):
            progress("Daily planning guard reached. Resume on a new UTC day.")
            break
        if all_attempts(record):
            progress(f"PACE between sessions: {p['min_call_interval']}s")
            pause(p["min_call_interval"])
        if not can_start(record, clock()[:10], other_tokens, other_requests):
            break
        attempt = {"attempt_id": uuid4().hex, "status": "running", "started_at": clock(),
                   "ended_at": None, "run_id": None, "turns": [], "error": None}
        planned["attempts"].append(attempt)
        save_json(path, record)
        scenario = scenarios[planned["scenario_id"]]
        config, turns = session_inputs(scenario)
        progress(f"Session {planned['session_id']} attempt {len(planned['attempts'])}")
        try:
            session = factory(config, planned["condition"], p, progress)
            attempt["run_id"] = session.run_id
            save_json(path, record)
            for n, learner in enumerate(turns[:p["turns"]], 1):
                progress(f"Turn {n}/{p['turns']}")
                try:
                    trace = session.chat(learner)
                except ResearchTurnError as exc:
                    trace = exc.trace
                attempt["turns"].append(trace)
                save_json(path, record)
                state = _status(trace)
                progress(f"Turn {n}: tutor={trace['turn_status']}; memory={trace['memory_update']['status']}")
                if state != "completed_turn":
                    attempt["status"] = state
                    attempt["error"] = trace["error"] or trace["memory_update"]["error"]
                    if state != "interrupted" and retryable(trace) and len(planned["attempts"]) <= p["retry_max"]:
                        attempt["status"] = "retry_pending"
                    break
                usage = daily_usage(record, clock()[:10])
                if n < p["turns"] and (usage["tokens"] + other_tokens > p["daily_token_budget"]
                                      or usage["requests"] + other_requests > p["daily_request_budget"]):
                    attempt["status"] = "budget_interrupted"
                    attempt["error"] = {"code": "local_planning_budget_exceeded"}
                    break
            else:
                score_session(scenario, planned["condition"], attempt["turns"], planned_turns=p["turns"])
                attempt["status"] = "completed"
        except KeyboardInterrupt:
            attempt["status"] = "interrupted"
            attempt["error"] = {"code": "interrupted"}
        except Exception as exc:
            attempt["status"] = "runner_failed"
            attempt["error"] = {"type": type(exc).__name__}
        finally:
            attempt["ended_at"] = clock()
            save_json(path, record)
        progress(f"Session status: {attempt['status']}")
        if attempt["status"] in {"retry_pending", "interrupted", "runner_failed", "budget_interrupted"}:
            break
        # Even a second transient attempt must stop the batch (no third retry).
        if attempt["turns"] and any(
                c.get("status_code") == 403 and c.get("error_type") == "PermissionDeniedError"
                for c in (attempt["turns"][-1].get("model_trace") or {}).get("model_calls", [])):
            progress("HTTP 403 permission incident; stop batch to prevent cascading failures.")
            break
        if attempt["turns"] and attempt["status"] != "completed" and retryable(attempt["turns"][-1]):
            break
    return record


def make_review_packet(record, data):
    """Stable randomized IDs; only selected completed replies, no private labels."""
    scenarios = {s["scenario_id"]: s for s in data["scenarios"]}
    items, key = [], {}
    random = Random(record["protocol"]["order_seed"] + 1)
    for s in record["sessions"]:
        a = selected_attempt(s)
        if a is None:
            continue
        scenario = scenarios[s["scenario_id"]]
        history = []
        for t in a["turns"]:
            if t["turn_status"] != "completed":
                break
            candidates = [{k: d[k] for k in ("label", "hypothesis")} for d in scenario["diagnoses"].values()]
            random.shuffle(candidates)
            ident = sha256(f"{record['experiment_id']}:{t['run_id']}:{t['turn']}".encode()).hexdigest()[:32]
            items.append({"item_id": ident, "problem": scenario["problem"],
                          "reference_solution": scenario["ground_truth"]["solution"],
                          "observed_initial_error": scenario["ground_truth"]["observed_error"],
                          "turn": t["turn"], "prior_dialogue": deepcopy(history),
                          "learner_input": t["learner_input"], "reply": t["reply"],
                          "candidates": candidates, "annotation": None})
            key[ident] = {"scenario_id": s["scenario_id"], "condition": s["condition"],
                          "attempt_id": a["attempt_id"], "run_id": t["run_id"], "turn": t["turn"]}
            history.extend([{"role": "user", "content": t["learner_input"]},
                            {"role": "assistant", "content": t["reply"]}])
    random.shuffle(items)
    return {"purpose": "formal_manual_review", "items": items}, {
        "purpose": "private_formal_mapping", "experiment_id": record["experiment_id"], "items": key}


ORIGINAL_FREEZE_REVISION = "94ec3fad0d6a2c91bf7dfc1297d18f5aba08636b"


def amend_daily_schedule(path, data, protocol, revision, deps):
    """One explicit, offline migration. The old raw trace remains byte-for-byte."""
    raw = path.read_bytes()
    record = json.loads(raw)
    if record.get("schedule_amendments"):
        check_record(record, data, protocol, revision, deps)
        return record
    old_protocol = {**protocol, "daily_attempt_cap": 3}
    if protocol["status"] != "frozen" or protocol["daily_attempt_cap"] != 4 or revision == ORIGINAL_FREEZE_REVISION:
        raise ValueError("Amendment requires the new scheduling revision")
    check_record(record, data, old_protocol, ORIGINAL_FREEZE_REVISION, deps)
    if any(a["status"] == "running" for a in all_attempts(record)):
        raise ValueError("Cannot amend while an attempt is recorded as running")
    backup = path.with_name("trace.before_schedule_amendment.json")
    if backup.exists():
        if backup.read_bytes() != raw:
            raise ValueError("Original trace backup does not match; do not overwrite")
    else:
        with backup.open("xb") as file:
            file.write(raw)
    record["schedule_amendments"] = [{
        "utc_time": now_utc(), "reason": "Use remaining free quota; scheduling only",
        "old_git_revision": record["git_revision"], "new_git_revision": revision,
        "old_daily_attempt_cap": 3, "new_daily_attempt_cap": 4,
        "original_trace_sha256": sha256(raw).hexdigest(),
        "original_trace_backup": backup.name,
        "attempts_at_amendment": len(all_attempts(record)),
    }]
    record["protocol"] = deepcopy(protocol)
    record["git_revision"] = revision
    check_record(record, data, protocol, revision, deps)
    save_json(path, record)
    return record


FIRST_SCHEDULING_REVISION = "dc7da9c2b2905f2386d4ceb04f2b5093d971ba8a"
PREVIOUS_BUDGET = {"daily_attempt_cap": 4, "daily_token_budget": 160000,
                   "daily_request_budget": 80, "session_token_reserve": 60000}


def amend_quota_schedule(path, data, protocol, revision, deps):
    """Explicit second scheduling-only migration; preserve every prior attempt."""
    raw = path.read_bytes()
    record = json.loads(raw)
    if protocol["status"] != "frozen" or protocol["daily_attempt_cap"] != 24 or revision in {
        ORIGINAL_FREEZE_REVISION, FIRST_SCHEDULING_REVISION
    }:
        raise ValueError("Quota amendment requires the new scheduling revision")
    audits = record.get("schedule_amendments", [])
    if len(audits) == 2:
        check_record(record, data, protocol, revision, deps)
        return record
    if len(audits) != 1 or any(audits[0].get(k) != v for k, v in {
        "old_git_revision": ORIGINAL_FREEZE_REVISION,
        "new_git_revision": FIRST_SCHEDULING_REVISION,
        "old_daily_attempt_cap": 3, "new_daily_attempt_cap": 4,
    }.items()):
        raise ValueError("Expected first scheduling amendment audit")
    previous = {**protocol, **PREVIOUS_BUDGET}
    check_record(record, data, previous, FIRST_SCHEDULING_REVISION, deps)
    if any(a["status"] == "running" for a in all_attempts(record)):
        raise ValueError("Cannot amend while an attempt is recorded as running")
    backup = path.with_name("trace.before_quota_amendment.json")
    if backup.exists():
        if backup.read_bytes() != raw:
            raise ValueError("Previous trace backup does not match; do not overwrite")
    else:
        with backup.open("xb") as file:
            file.write(raw)
    audits.append({
        "utc_time": now_utc(), "reason": "Maximize free quota utilization; scheduling only",
        "old_git_revision": record["git_revision"], "new_git_revision": revision,
        "old_budget": PREVIOUS_BUDGET.copy(),
        "new_budget": {k: protocol[k] for k in PREVIOUS_BUDGET},
        "original_trace_sha256": sha256(raw).hexdigest(),
        "original_trace_backup": backup.name,
        "attempts_at_amendment": len(all_attempts(record)),
    })
    record["protocol"] = deepcopy(protocol)
    record["git_revision"] = revision
    check_record(record, data, protocol, revision, deps)
    save_json(path, record)
    return record


V2_FREEZE_REVISION = "5989a0a23c8cb193805a2b1087653f1902ab1e1f"


def amend_provider_quota(path, data, protocol, revision, deps):
    """Scheduling-only V2 revision change; immutable backup, no model calls."""
    raw = path.read_bytes()
    record = json.loads(raw)
    if protocol["status"] != "frozen" or protocol["schema_version"] != 2 or revision == V2_FREEZE_REVISION:
        raise ValueError("Provider quota amendment requires the new V2 revision")
    if record.get("provider_quota_amendment"):
        check_record(record, data, protocol, revision, deps)
        return record
    check_record(record, data, protocol, V2_FREEZE_REVISION, deps)
    if any(a["status"] == "running" for a in all_attempts(record)):
        raise ValueError("Cannot amend while an attempt is recorded as running")
    backup = path.with_name("trace.before_provider_quota_amendment.json")
    if backup.exists():
        if backup.read_bytes() != raw:
            raise ValueError("Original V2 trace backup does not match; do not overwrite")
    else:
        with backup.open("xb") as file:
            file.write(raw)
    record["provider_quota_amendment"] = {
        "utc_time": now_utc(), "reason": "Reconcile local estimates with operator-reported refreshed dashboard totals; scheduling only",
        "old_git_revision": record["git_revision"], "new_git_revision": revision,
        "original_trace_sha256": sha256(raw).hexdigest(),
        "original_trace_backup": backup.name,
        "attempts_at_amendment": len(all_attempts(record)),
        "protocol_unchanged": True,
    }
    record["git_revision"] = revision
    check_record(record, data, protocol, revision, deps)
    save_json(path, record)
    return record


V2_PROVIDER_QUOTA_REVISION = "af390f77396716fb961f3946e81d111e63c3f5fa"


def amend_connection_deferral(path, data, protocol, revision, deps):
    """Offline V2 scheduling amendment, preserving the existing attempt history."""
    raw = path.read_bytes()
    record = json.loads(raw)
    if (protocol["status"] != "frozen" or protocol["schema_version"] != 2
            or revision == V2_PROVIDER_QUOTA_REVISION):
        raise ValueError("Connection deferral amendment requires the new V2 revision")
    if record.get("connection_deferral_amendment"):
        check_record(record, data, protocol, revision, deps)
        return record
    check_record(record, data, protocol, V2_PROVIDER_QUOTA_REVISION, deps)
    if any(a["status"] == "running" for a in all_attempts(record)):
        raise ValueError("Cannot amend while an attempt is recorded as running")
    backup = path.with_name("trace.before_connection_deferral_amendment.json")
    if backup.exists():
        if backup.read_bytes() != raw:
            raise ValueError("Original trace backup does not match; do not overwrite")
    else:
        with backup.open("xb") as file:
            file.write(raw)
    record["connection_deferral_amendment"] = {
        "utc_time": now_utc(),
        "reason": "Permit explicit deferral of same-day network-only pending retries; scheduling only",
        "old_git_revision": record["git_revision"], "new_git_revision": revision,
        "original_trace_sha256": sha256(raw).hexdigest(),
        "original_trace_backup": backup.name,
        "attempts_at_amendment": len(all_attempts(record)),
        "protocol_unchanged": True,
    }
    record["git_revision"] = revision
    check_record(record, data, protocol, revision, deps)
    save_json(path, record)
    return record


V2_CONNECTION_DEFERRAL_REVISION = "7b5d52ac8a7d6a5a747c9b57087b3e4d1fb340dd"


def amend_hang_timeout(path, data, protocol, revision, deps):
    """Preserve the interrupted attempt; allow one incident-specific fresh retry."""
    raw = path.read_bytes()
    record = json.loads(raw)
    if (protocol["status"] != "frozen" or protocol["schema_version"] != 2
            or revision == V2_CONNECTION_DEFERRAL_REVISION):
        raise ValueError("Hang timeout amendment requires the new V2 revision")
    if record.get("hang_timeout_amendment"):
        check_record(record, data, protocol, revision, deps)
        return record
    check_record(record, data, protocol, V2_CONNECTION_DEFERRAL_REVISION, deps)
    if any(a["status"] == "running" for a in all_attempts(record)):
        raise ValueError("Cannot amend while an attempt is recorded as running")
    target = next(s for s in record["sessions"] if s["session_id"] == HANG_SESSION_ID)
    if len(target["attempts"]) != 1 or not verified_first_call_hang(target["attempts"][0]):
        raise ValueError("Expected recorded 19 December first-call hang; no change made")
    attempt = target["attempts"][0]
    before = daily_usage(record, HANG_DAY)
    backup = path.with_name("trace.before_hang_timeout_amendment.json")
    if backup.exists():
        if backup.read_bytes() != raw:
            raise ValueError("Original trace backup does not match; do not overwrite")
    else:
        with backup.open("xb") as file:
            file.write(raw)
    attempt["hang_recovery"] = "operator_confirmed_first_call_hang"
    after = daily_usage(record, HANG_DAY)
    record["hang_timeout_amendment"] = {
        "utc_time": now_utc(), "reason": "Operator interrupted a prolonged first model call; allow one fresh retry",
        "old_git_revision": record["git_revision"], "new_git_revision": revision,
        "original_trace_sha256": sha256(raw).hexdigest(),
        "original_trace_backup": backup.name,
        "attempts_at_amendment": len(all_attempts(record)),
        "recovery_attempt_id": attempt["attempt_id"], "session_id": HANG_SESSION_ID,
        "request_timeout_seconds": V2_REQUEST_TIMEOUT,
        "planning_usage_before": before, "planning_usage_after": after,
        "protocol_unchanged": True,
    }
    record["git_revision"] = revision
    check_record(record, data, protocol, revision, deps)
    save_json(path, record)
    return record


def amend_permission_recovery(path, data, protocol, revision, deps):
    """Offline one-time V2 recovery of five no-reply 403 incident attempts."""
    raw = path.read_bytes()
    record = json.loads(raw)
    if protocol["status"] != "frozen" or protocol["schema_version"] != 2:
        raise ValueError("Permission recovery is V2-only")
    if record.get("permission_recovery_amendment"):
        check_record(record, data, protocol, revision, deps)
        return record
    old_revision = record["git_revision"]
    if old_revision == revision:
        raise ValueError("Permission recovery requires an explicit new Git revision")
    check_record(record, data, protocol, old_revision, deps)
    if any(a["status"] == "running" for a in all_attempts(record)):
        raise ValueError("Cannot amend while an attempt is recorded as running")
    actual = {s["session_id"] for s in record["sessions"]
              if s["attempts"] and s["attempts"][-1]["status"] == "tutor_failed"}
    if actual != PERMISSION_SESSIONS:
        raise ValueError("Unexpected permission incident session set")
    targets = [s for s in record["sessions"] if s["session_id"] in PERMISSION_SESSIONS]
    if any(len(s["attempts"]) != 1 or not verified_permission_failure(s["attempts"][0])
           for s in targets):
        raise ValueError("Permission recovery requires five verified first-call HTTP 403 failures")
    before = daily_usage(record, PERMISSION_DAY)
    backup = path.with_name("trace.before_permission_recovery_amendment.json")
    if backup.exists():
        if backup.read_bytes() != raw:
            raise ValueError("Original permission trace backup differs; refusing overwrite")
    else:
        with backup.open("xb") as file:
            file.write(raw)
    mapping = {}
    for s in targets:
        attempt = s["attempts"][0]
        attempt["permission_recovery"] = "audited_first_call_permission_denied"
        mapping[s["session_id"]] = attempt["attempt_id"]
    after = daily_usage(record, PERMISSION_DAY)
    if before != after:
        raise ValueError("Permission recovery changed historical budget accounting")
    record["permission_recovery_amendment"] = {
        "utc_time": now_utc(),
        "reason": "Five first-call HTTP 403 failures without generated learner replies",
        "old_git_revision": old_revision, "new_git_revision": revision,
        "original_trace_sha256": sha256(raw).hexdigest(),
        "original_trace_backup": backup.name,
        "attempts_at_amendment": len(all_attempts(record)),
        "recovery_attempts": mapping,
        "planning_usage_before": before, "planning_usage_after": after,
        "protocol_unchanged": True,
    }
    record["git_revision"] = revision
    check_record(record, data, protocol, revision, deps)
    save_json(path, record)
    return record


def amend_final_timeout_recovery(path, data, protocol, revision, deps):
    """One final infrastructure-only retry of the remaining baseline, retaining both failures."""
    raw = path.read_bytes()
    record = json.loads(raw)
    if protocol["status"] != "frozen" or protocol["schema_version"] != 2:
        raise ValueError("Final timeout recovery is V2-only")
    if record.get("final_timeout_recovery_amendment"):
        check_record(record, data, protocol, revision, deps)
        return record
    if (record["git_revision"] != FINAL_TIMEOUT_PREVIOUS_REVISION
            or revision == FINAL_TIMEOUT_PREVIOUS_REVISION):
        raise ValueError("Final timeout recovery requires the designated prior and new revisions")
    check_record(record, data, protocol, FINAL_TIMEOUT_PREVIOUS_REVISION, deps)
    if any(a["status"] == "running" for a in all_attempts(record)):
        raise ValueError("Cannot amend while an attempt is recorded as running")
    counts = Counter(session_state(s) for s in record["sessions"])
    if counts != {"completed": 22, "assessment_incomplete": 1, "tutor_failed": 1}:
        raise ValueError("Unexpected final collection state")
    target = next(s for s in record["sessions"] if s["session_id"] == FINAL_TIMEOUT_SESSION)
    attempts = target["attempts"]
    if (len(attempts) != 2 or not approved_permission(attempts[0], target["session_id"], record)
            or not verified_final_timeout(attempts[1])):
        raise ValueError("Final retry requires the verified first-call 403 and timeout with no replies")
    before = daily_usage(record, FINAL_TIMEOUT_DAY)
    backup = path.with_name("trace.before_final_timeout_recovery_amendment.json")
    attempts[1]["final_timeout_recovery"] = FINAL_TIMEOUT_MARKER
    after = daily_usage(record, FINAL_TIMEOUT_DAY)
    if before != after:
        raise ValueError("Final timeout recovery changed historical budget accounting")
    record["final_timeout_recovery_amendment"] = {
        "utc_time": now_utc(),
        "reason": "Last baseline: first-call HTTP 403 then first-call API timeout, neither generated a learner reply",
        "session_id": FINAL_TIMEOUT_SESSION,
        "permission_attempt_id": attempts[0]["attempt_id"],
        "timeout_attempt_id": attempts[1]["attempt_id"],
        "old_git_revision": FINAL_TIMEOUT_PREVIOUS_REVISION, "new_git_revision": revision,
        "original_trace_sha256": sha256(raw).hexdigest(),
        "original_trace_backup": backup.name,
        "attempts_at_amendment": len(all_attempts(record)),
        "planning_usage_before": before, "planning_usage_after": after,
        "protocol_unchanged": True,
    }
    record["git_revision"] = revision
    check_record(record, data, protocol, revision, deps)
    if backup.exists():
        if backup.read_bytes() != raw:
            raise ValueError("Original final timeout trace backup differs; refusing overwrite")
    else:
        with backup.open("xb") as file:
            file.write(raw)
    save_json(path, record)
    return record


def show_status(record, day):
    print("Session states:", dict(Counter(session_state(s) for s in record["sessions"])), flush=True)
    print("All-attempt usage:", observed_usage(all_attempts(record)), flush=True)
    print(f"Local planning usage on UTC {day}:", daily_usage(record, day), flush=True)


def main(*, protocol_version=1):
    if protocol_version not in {1, 2}:
        raise ValueError("Unsupported protocol version")
    v2 = protocol_version == 2
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=V2_DEFAULT_DIR if v2 else DEFAULT_DIR)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--status", action="store_true")
    mode.add_argument("--amend-schedule", action="store_true", help="Offline one-time scheduling amendment; keep all attempts")
    mode.add_argument("--amend-quota", action="store_true", help="Offline second scheduling amendment; keep all attempts")
    mode.add_argument("--amend-provider-quota", action="store_true", help="Offline V2 accounting-only revision amendment")
    mode.add_argument("--amend-connection-deferral", action="store_true",
                      help="Offline V2 network-retry scheduling amendment")
    mode.add_argument("--amend-hang-timeout", action="store_true", help="Offline V2 incident recovery and timeout amendment")
    mode.add_argument("--amend-permission-recovery", action="store_true",
                      help="Offline V2 five-session first-call HTTP 403 incident recovery")
    mode.add_argument("--amend-final-timeout-recovery", action="store_true",
                      help="Offline V2 single final baseline first-call timeout recovery")
    mode.add_argument("--export-review", action="store_true")
    parser.add_argument("--defer-connection-retries", action="store_true",
                        help="V2 live only: skip same-day pending network retries, keep them for later UTC days")
    parser.add_argument("--finalize-partial", action="store_true",
                        help="With --export-review, explicitly stop collection and export incomplete coverage")
    parser.add_argument("--other-tokens", type=int, default=None if v2 else 0,
                        help="Today's token use OUTSIDE this experiment; conservative gross estimate")
    parser.add_argument("--provider-tokens", type=int, help="Fresh, rounded-up UTC-day dashboard total for ALL usage, including V2; V2 live only")
    parser.add_argument("--provider-utc-day", help="UTC date of the confirmed dashboard total (YYYY-MM-DD)")
    parser.add_argument("--other-requests", type=int, default=None if v2 else 0,
                        help="Today's calls OUTSIDE this experiment")
    args = parser.parse_args()
    if args.finalize_partial and not args.export_review:
        parser.error("--finalize-partial requires --export-review")
    if any(n is not None and n < 0 for n in (args.other_tokens, args.other_requests, args.provider_tokens)):
        parser.error("Usage figures cannot be negative")
    if args.amend_final_timeout_recovery and not v2:
        parser.error("Final timeout recovery amendment is V2-only")
    if args.amend_permission_recovery and not v2:
        parser.error("Permission recovery amendment is V2-only")
    if args.amend_hang_timeout and not v2:
        parser.error("Hang timeout amendment is V2-only")
    if args.amend_connection_deferral and not v2:
        parser.error("Connection deferral amendment is V2-only")
    if args.defer_connection_retries and not (v2 and args.live):
        parser.error("--defer-connection-retries requires V2 --live")
    if args.amend_provider_quota and not v2:
        parser.error("Provider quota amendment is V2-only")
    if args.provider_tokens is not None or args.provider_utc_day is not None:
        if (not v2 or not args.live or args.provider_tokens is None
                or args.provider_utc_day != now_utc()[:10] or args.other_tokens is not None):
            parser.error("Use --provider-tokens and today's --provider-utc-day together with V2 --live, instead of --other-tokens")
    if v2 and (args.amend_schedule or args.amend_quota):
        parser.error("V2 starts independently; do not migrate V1 results")
    if v2 and args.run_dir.resolve() == DEFAULT_DIR.resolve():
        parser.error("V2 cannot use the V1 run directory")
    if v2 and args.live and ((args.other_tokens is None and args.provider_tokens is None) or args.other_requests is None):
        parser.error("V2 live requires explicit --other-tokens or --provider-tokens, and --other-requests")
    old = None
    if v2 and args.live and (DEFAULT_DIR / "trace.json").exists():
        old = json.loads((DEFAULT_DIR / "trace.json").read_text(encoding="utf-8"))
        used = daily_usage(old, now_utc()[:10])
        if (args.provider_tokens is None and args.other_tokens < used["tokens"]) or args.other_requests < used["requests"]:
            parser.error(f"External usage must include V1 today: at least {used['tokens']} tokens and {used['requests']} requests, plus other usage")
    protocol = load_protocol(V2_PROTOCOL_PATH, protocol_version=2) if v2 else load_protocol()
    data = load_test()
    path = args.run_dir / "trace.json"
    if not (args.live or args.status or args.export_review or args.amend_schedule or args.amend_quota or args.amend_provider_quota or args.amend_connection_deferral or args.amend_hang_timeout or args.amend_permission_recovery or args.amend_final_timeout_recovery):
        print(f"Formal protocol V{protocol_version}: {protocol['status']}; {protocol['provider']}/{protocol['model']}")
        if v2:
            print("Diagnostic mode:", protocol["diagnostic_mode"])
        for i, s in enumerate(build_schedule(data, protocol["order_seed"]), 1):
            print(f"{i:02d}: {s['session_id']}")
        print("24 planned sessions, 72 learner turns; daily estimated budget 195k tokens / 95 requests, subject to session reservations.")
        print("Dry run: no model calls. Live requires a frozen protocol.")
        return 0
    if args.status:
        if not path.exists():
            parser.error("No formal trace exists")
        show_status(json.loads(path.read_text(encoding="utf-8")), now_utc()[:10])
        return 0
    if protocol["status"] != "frozen":
        parser.error("Formal protocol is still draft. No API calls permitted.")
    if not v2 and args.live:
        parser.error("V1 collection closed after technical diagnosis; use experiments.formal_v2 for independent V2")
    revision = git_revision()
    deps = dependency_snapshot()
    if not revision:
        parser.error("A Git checkout is required")
    if args.live or args.amend_schedule or args.amend_quota or args.amend_provider_quota or args.amend_connection_deferral or args.amend_hang_timeout or args.amend_permission_recovery or args.amend_final_timeout_recovery:
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"],
                               capture_output=True, text=True, check=True).stdout.strip()
        if dirty:
            parser.error("Tracked files changed; use the frozen clean revision")
    args.run_dir.mkdir(parents=True, exist_ok=True)
    # macOS/Linux advisory lock prevents two local processes using one record.
    import fcntl
    with (args.run_dir / ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("Another process is using this run directory")
        if args.amend_schedule or args.amend_quota or args.amend_provider_quota or args.amend_connection_deferral or args.amend_hang_timeout or args.amend_permission_recovery or args.amend_final_timeout_recovery:
            if not path.exists():
                parser.error("No existing formal trace to amend")
            if (args.run_dir / "review_packet.json").exists() or (args.run_dir / "review_key_private.json").exists():
                parser.error("Review export already exists; collection closed")
            try:
                migration = (amend_final_timeout_recovery if args.amend_final_timeout_recovery else
                             amend_permission_recovery if args.amend_permission_recovery else
                             amend_hang_timeout if args.amend_hang_timeout else
                             amend_connection_deferral if args.amend_connection_deferral else
                             amend_provider_quota if args.amend_provider_quota else
                             amend_quota_schedule if args.amend_quota else amend_daily_schedule)
                record = migration(path, data, protocol, revision, deps)
            except ValueError as exc:
                parser.error(str(exc))
            print("Scheduling amendment recorded; original trace backed up; no API calls.")
            show_status(record, now_utc()[:10])
            return 0
        if path.exists():
            record = json.loads(path.read_text(encoding="utf-8"))
            check_record(record, data, protocol, revision, deps)
        elif args.export_review:
            parser.error("No formal trace exists")
        else:
            record = new_record(data, protocol, revision, deps)
            save_json(path, record)
        if args.export_review:
            if not args.finalize_partial and any(session_state(s) in {"not_started", "running", "retry_pending"}
                                                for s in record["sessions"]):
                parser.error("Collection incomplete; export after terminal sessions, or explicitly --finalize-partial")
            packet, key = make_review_packet(record, data)
            output, private = args.run_dir / "review_packet.json", args.run_dir / "review_key_private.json"
            if output.exists() or private.exists():
                parser.error("Review files already exist; do not overwrite annotations")
            save_json(output, packet)
            save_json(private, key)
            print(f"Review items: {len(packet['items'])}; {output}; private mapping: {private}")
        else:
            if (args.run_dir / "review_packet.json").exists() or (args.run_dir / "review_key_private.json").exists():
                parser.error("Review export already exists; collection closed")
            other_tokens = args.other_tokens
            if args.provider_tokens is not None:
                day = now_utc()[:10]
                if day != args.provider_utc_day:
                    parser.error("UTC day changed; refresh the provider dashboard")
                try:
                    other_tokens, snapshot = reconcile_provider_quota(
                        record, old, day, args.provider_tokens, args.other_requests)
                except ValueError as exc:
                    parser.error(str(exc))
                save_json(path, record)
                print("Provider quota snapshot:", snapshot, flush=True)
                print("Starting planning total:", snapshot["v2_planning_tokens_before"] + other_tokens, flush=True)
            with LiveProgress() as progress:
                run_batch(record, data, path, progress, other_tokens=other_tokens,
                          other_requests=args.other_requests,
                          defer_connection_retries=args.defer_connection_retries,
                          confirm_hang_snapshot=args.provider_tokens is not None)
        show_status(record, now_utc()[:10])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
