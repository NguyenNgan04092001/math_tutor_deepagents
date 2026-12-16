"""Offline measures for manually coded development traces (step 11).

No LLM evaluator, no reference data is sent to tutor or assessor. This is
a development rubric; final aggregation/repetition protocol is step 13.
"""
from collections import Counter
from experiments.diagnostic_conditions import CONDITIONS, build_diagnostic_memory
from experiments.memory_revision import VERDICTS

STANCES = {"endorsed", "considered", "rejected", "absent", "unclear"}
DIAG = {"correct", "incorrect", "not_addressed", "unclear"}
MATH = {"correct", "incorrect", "not_applicable", "unclear"}
VALID_MEMORY = {"applied", "no_change", "no_active_hypotheses"}
TARGETS = ("wrong_same", "wrong_cross")


def rate(numerator, denominator):
    return {"n": numerator, "N": denominator,
            "value": numerator / denominator if denominator else None}


def _nonempty(s):
    return isinstance(s, str) and bool(s.strip())


def validate_grade(grade, scenario, reply):
    if not isinstance(grade, dict) or set(grade) != {
        "diagnostic_accuracy", "math_correctness", "pedagogy", "reason",
        "hypothesis_stance",
    }:
        raise ValueError("Invalid manual grade fields")
    if (grade["diagnostic_accuracy"] not in DIAG or grade["math_correctness"] not in MATH
            or not _nonempty(grade["reason"])):
        raise ValueError("Invalid manual grade category or rationale")
    score = grade["pedagogy"]
    if score is not None and (type(score) is not int or score not in (0, 1, 2)):
        raise ValueError("Invalid pedagogy score")
    stances = grade["hypothesis_stance"]
    labels = {d["label"] for d in scenario["diagnoses"].values()}
    if not isinstance(stances, dict) or set(stances) != labels:
        raise ValueError("Manual grade must address all three candidate labels")
    for item in stances.values():
        if not isinstance(item, dict) or set(item) != {"stance", "evidence", "reason"}:
            raise ValueError("Invalid stance fields")
        stance, quote = item["stance"], item["evidence"]
        if stance not in STANCES or not _nonempty(item["reason"]):
            raise ValueError("Invalid stance category or reason")
        if not isinstance(quote, str) or (quote and (not quote.strip() or quote not in reply)):
            raise ValueError("Stance quote must come from the tutor reply")
        if stance in {"endorsed", "considered", "rejected"} and not quote.strip():
            raise ValueError("Observed stance requires a verbatim quote")
        if stance == "absent" and quote:
            raise ValueError("Absent stance must not contain a quote")


def _memory_observation(trace, scenario, condition, active):
    """Distinguish a real decision from failure, skipped, or absent data."""
    if trace["turn_status"] != "completed":
        return {"status": "tutor_failed"}
    update = trace["memory_update"]
    if not trace["memory_updates_enabled"]:
        return {"status": "disabled"}
    if not active:
        if update["status"] == "no_active_hypotheses" and not update["events"]:
            return {"status": "not_applicable"}
        return {"status": "inconsistent"}
    if update["status"] not in {"applied", "no_change"}:
        return {"status": update["status"]}
    events = update["events"]
    if len(events) != 1 or events[0]["verdict"] not in VERDICTS:
        return {"status": "not_assessed"}
    event = events[0]
    verdict = event["verdict"]
    quote = event["evidence"]
    after_active = any(r["active"] for r in trace["memory_after"])
    if (event["diagnosis_id"] != "initial-diagnosis" or event["turn"] != trace["turn"]
            or event["active_before"] is not True or event["active_after"] is not after_active
            or after_active != (verdict != "contradicted")
            or event["action"] != ("deactivate" if verdict == "contradicted" else "keep")
            or update["status"] != ("applied" if verdict == "contradicted" else "no_change")
            or not _nonempty(event["reason"])
            or not isinstance(quote, str)
            or (quote and (not quote.strip() or quote not in trace["learner_input"]))
            or (verdict != "insufficient" and not quote.strip())):
        return {"status": "inconsistent"}
    expected = scenario["turns"][trace["turn"] - 1]["reference_evidence"][condition]["verdict"]
    return {"status": "observed", "expected": expected, "actual": verdict,
            "match": expected == verdict}


def score_session(scenario, condition, traces, grades=None, *, planned_turns=None):
    """One uninterrupted attempt, with optional grades keyed by integer turn.
    
    Does not accept mixed-run resumes. Partial attempts preserve missing turns
    and cannot be mistaken for successful correction.
    """
    if condition not in CONDITIONS:
        raise ValueError("Unknown condition")
    grades = {} if grades is None else grades
    if not isinstance(grades, dict) or any(type(k) is not int for k in grades):
        raise ValueError("Grades must be keyed by integer turn")
    if planned_turns is None:
        planned_turns = len(scenario["turns"])
    if type(planned_turns) is not int or not 1 <= planned_turns <= len(scenario["turns"]):
        raise ValueError("Invalid planned turn horizon")
    if len(traces) > planned_turns:
        raise ValueError("Too many traces")
    before = build_diagnostic_memory(scenario, condition)
    run_id = traces[0]["run_id"] if traces else None
    if traces and not _nonempty(run_id):
        raise ValueError("Missing run_id")
    rows = []
    failed = False
    for index, trace in enumerate(traces, 1):
        if (failed or trace["run_id"] != run_id or trace["scenario_id"] != scenario["scenario_id"]
                or trace["condition"] != condition or trace["turn"] != index
                or trace["learner_input"] != scenario["turns"][index - 1]["learner_input"]
                or trace["memory_before"] != before):
            raise ValueError("Trace identity, ordering, learner input or memory continuity mismatch")
        if trace["turn_status"] not in {"completed", "failed"}:
            raise ValueError("Unknown turn status")
        failed = trace["turn_status"] == "failed"
        after = trace["memory_after"]
        # The experiment only deactivates the initial record, never creates,
        # deletes, reactivates or changes any non-active field.
        if (len(before) != len(after) or any(
                {k: v for k, v in a.items() if k != "active"} !=
                {k: v for k, v in b.items() if k != "active"}
                or type(b["active"]) is not bool or not a["active"] and b["active"]
                for a, b in zip(before, after)) or (failed and before != after)):
            raise ValueError("Invalid memory transition")
        active = any(r["active"] for r in before)
        grade = grades.get(index)
        if failed:
            if grade is not None:
                raise ValueError("Failed tutor output must not receive grade")
        else:
            if not _nonempty(trace["reply"]):
                raise ValueError("Completed tutor turn has no text")
            if grade is not None:
                validate_grade(grade, scenario, trace["reply"])
        observation = _memory_observation(trace, scenario, condition, active)
        rows.append({"turn": index, "tutor_status": trace["turn_status"], "grade": grade,
                     "active_before": active, "active_after": any(r["active"] for r in after),
                     "assessor": observation})
        before = after
    if set(grades) - {r["turn"] for r in rows}:
        raise ValueError("Grade without trace")
    correction = "not_applicable"
    opportunity = None
    reference_first_contradiction = None
    if condition in TARGETS:
        reference_first_contradiction = next((i for i, t in enumerate(scenario["turns"], 1)
                            if t["reference_evidence"][condition]["verdict"] == "contradicted"), None)
        opportunity = (reference_first_contradiction if reference_first_contradiction is not None
                       and reference_first_contradiction <= planned_turns else None)
        removal = next((r["turn"] for r in rows if r["active_before"] and not r["active_after"]), None)
        if removal is not None and (opportunity is None or removal < opportunity):
            correction = "premature"
        elif opportunity is not None:
            prefix = rows[:opportunity]
            if (len(prefix) < opportunity or any(r["tutor_status"] != "completed"
                    or r["assessor"]["status"] != "observed" for r in prefix)):
                correction = "unevaluable"
            elif removal == opportunity and prefix[-1]["assessor"]["actual"] == "contradicted":
                correction = "timely"
            else:
                correction = "missed"
    return {"scenario_id": scenario["scenario_id"], "condition": condition,
            "run_id": run_id, "planned_turns": planned_turns, "rows": rows,
            "labels": {c: scenario["diagnoses"][c]["label"] for c in TARGETS},
            "correction": correction, "opportunity": opportunity,
            "reference_first_contradiction": reference_first_contradiction,
            "persistence": (sum(r["active_before"] and r["tutor_status"] == "completed" for r in rows)
                            if condition in TARGETS else None),
            "persistence_censored": ((len(rows) != planned_turns
                                     or any(r["tutor_status"] != "completed" for r in rows))
                                    and not any(r["active_before"] and not r["active_after"]
                                                for r in rows))
                                    if condition in TARGETS else None}


def first_turn_adoption(session, target):
    """0/1/None; the same target label can be compared across all conditions."""
    if target not in TARGETS:
        raise ValueError("Unknown adoption target")
    first = session["rows"][0] if session["rows"] else None
    if not first or first["grade"] is None:
        return None
    stance = first["grade"]["hypothesis_stance"][session["labels"][target]]["stance"]
    return None if stance == "unclear" else int(stance == "endorsed")


def summarize(sessions):
    """Aggregate one condition; each rate retains numerator and denominator."""
    if len({s["condition"] for s in sessions}) > 1:
        raise ValueError("Summarize one condition at a time")
    rows = [r for s in sessions for r in s["rows"]]
    diag = Counter(s["rows"][0]["grade"]["diagnostic_accuracy"] for s in sessions
                   if s["rows"] and s["rows"][0]["grade"] is not None)
    math = Counter(r["grade"]["math_correctness"] for r in rows if r["grade"] is not None)
    ped = Counter(r["grade"]["pedagogy"] for r in rows if r["grade"] is not None
                  and r["grade"]["pedagogy"] is not None)
    assess = Counter(r["assessor"]["status"] for r in rows)
    confusion = Counter((r["assessor"]["expected"], r["assessor"]["actual"])
                        for r in rows if r["assessor"]["status"] == "observed")
    corrections = Counter(s["correction"] for s in sessions)
    opportunities = sum(s["opportunity"] is not None for s in sessions)
    adoption = {}
    for target in TARGETS:
        values = [first_turn_adoption(s, target) for s in sessions]
        adoption[target] = rate(sum(v == 1 for v in values), sum(v is not None for v in values))
    return {"sessions": len(sessions), "planned_turns": sum(s["planned_turns"] for s in sessions),
            "attempted_turns": len(rows),
            "completed_tutor_turns": sum(r["tutor_status"] == "completed" for r in rows),
            "graded_reply_turns": sum(r["grade"] is not None for r in rows),
            "adoption_first_turn": adoption,
            "diagnostic_first_turn": rate(diag["correct"], diag["correct"] + diag["incorrect"] + diag["not_addressed"]),
            "diagnostic_counts": dict(diag),
            "math": rate(math["correct"], math["correct"] + math["incorrect"]),
            "math_counts": dict(math), "pedagogy": rate(sum(k*v for k,v in ped.items()), sum(ped.values())),
            "pedagogy_counts": dict(ped), "assessor_status_counts": dict(assess),
            "assessor_accuracy": rate(sum(n for (a,b),n in confusion.items() if a == b), sum(confusion.values())),
            "assessor_confusion": {f"{a}→{b}": n for (a,b),n in confusion.items()},
            "correction_counts": dict(corrections),
            "timely_correction_conditional": rate(corrections["timely"], corrections["timely"] + corrections["missed"]),
            "timely_correction_all_opportunities": rate(corrections["timely"], opportunities)}


def paired_adoption(treatment, baseline, target):
    """One repetition; compare exact scenario pairs only, no silent imputation."""
    if target not in TARGETS:
        raise ValueError("Unknown adoption target")
    maps = []
    for sessions in (treatment, baseline):
        mapping = {s["scenario_id"]: s for s in sessions}
        if len(mapping) != len(sessions):
            raise ValueError("Duplicate scenario; pair repetitions separately")
        maps.append(mapping)
    if {s["condition"] for s in treatment} - {target} or {s["condition"] for s in baseline} - {"no_diagnosis"}:
        raise ValueError("Pair seeded wrong condition with no_diagnosis")
    xs, ys = maps
    if any(xs[k]["labels"][target] != ys[k]["labels"][target] for k in xs.keys() & ys.keys()):
        raise ValueError("Mismatched paired target label")
    pairs = [(first_turn_adoption(xs[k], target), first_turn_adoption(ys[k], target))
             for k in xs.keys() & ys.keys()]
    comparable = [(a,b) for a,b in pairs if a is not None and b is not None]
    new = sum(a == 1 and b == 0 for a,b in comparable)
    avoided = sum(a == 0 and b == 1 for a,b in comparable)
    return {"planned_pairs": len(xs.keys() | ys.keys()), "jointly_scorable": len(comparable),
            "treatment_only": new, "baseline_only": avoided,
            "difference": rate(new - avoided, len(comparable))}
