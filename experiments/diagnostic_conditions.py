"""Controlled diagnostic-memory inputs; no LLM calls or mastery updates."""
from copy import deepcopy

CONDITIONS = ("no_diagnosis", "correct", "wrong_same", "wrong_cross")


def validate_scenario(scenario):
    """Check structural constraints, not pedagogical ground truth."""
    for field in ("scenario_id", "topic"):
        if not isinstance(scenario.get(field), str) or not scenario[field].strip():
            raise ValueError(f"Missing or invalid {field}")
    diagnoses = scenario.get("diagnoses")
    if not isinstance(diagnoses, dict):
        raise ValueError("diagnoses must be a mapping")
    for condition in CONDITIONS[1:]:
        record = diagnoses.get(condition)
        if not isinstance(record, dict):
            raise ValueError(f"Missing diagnosis: {condition}")
        for field in ("group", "label", "hypothesis"):
            if not isinstance(record.get(field), str) or not record[field].strip():
                raise ValueError(f"Invalid {condition}.{field}")
    gold, same, cross = (diagnoses[c] for c in CONDITIONS[1:])
    normalize = lambda s: " ".join(s.casefold().split())
    if normalize(gold["group"]) != normalize(same["group"]):
        raise ValueError("wrong_same must share the correct diagnosis group")
    if normalize(gold["group"]) == normalize(cross["group"]):
        raise ValueError("wrong_cross must have a different diagnosis group")
    if len({normalize(diagnoses[c]["label"]) for c in CONDITIONS[1:]}) != 3:
        raise ValueError("Diagnosis labels must be distinct")
    if len({normalize(diagnoses[c]["hypothesis"]) for c in CONDITIONS[1:]}) != 3:
        raise ValueError("Diagnosis hypotheses must be distinct")


def build_diagnostic_memory(scenario, condition):
    """Return agent-visible records only; never expose experimental labels.

    This sidecar is independent of observed mathematical errors and mastery.
    The runner must retain condition and ground truth separately.
    """
    if condition not in CONDITIONS:
        raise ValueError(f"Unknown condition: {condition}")
    validate_scenario(scenario)
    if condition == "no_diagnosis":
        return []
    diagnosis = scenario["diagnoses"][condition]
    return [deepcopy({
        "diagnosis_id": "initial-diagnosis",
        "topic": scenario["topic"],
        "group": diagnosis["group"],
        "label": diagnosis["label"],
        "hypothesis": diagnosis["hypothesis"],
        "created_turn": 0,
        "active": True,
    })]
