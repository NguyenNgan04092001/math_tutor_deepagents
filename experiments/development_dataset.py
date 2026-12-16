"""Offline loader for the authored Russian development split, not a benchmark."""
import json
from collections import Counter
from copy import deepcopy
from pathlib import Path

from experiments.diagnostic_conditions import CONDITIONS, validate_scenario
from experiments.memory_revision import VERDICTS

DATA_PATH = Path(__file__).parent / "data" / "development_ru_v1.json"
GROUPS = {"procedure", "concept", "representation"}
DIAG_CONDITIONS = set(CONDITIONS[1:])


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def validate_dataset(data, *, split, prefix, per_group):
    """Validate schema and quote provenance only, not mathematical correctness."""
    if not isinstance(data, dict) or set(data) != {
        "schema_version", "split", "language", "source", "review_status", "scenarios"
    }:
        raise ValueError("Invalid dataset envelope")
    if (type(data["schema_version"]) is not int or data["schema_version"] != 1
        or data["split"] != split or data["language"] != "ru"
        or data["source"] != "synthetic_authored"
        or data["review_status"] != "draft_pending_independent_review"):
        raise ValueError("Invalid dataset metadata")
    scenarios = data["scenarios"]
    if not isinstance(scenarios, list) or len(scenarios) != per_group * len(GROUPS):
        raise ValueError(f"Expected {per_group * len(GROUPS)} {split} scenarios")
    ids = set()
    groups = Counter()
    statements = set()
    for scenario in scenarios:
        if not isinstance(scenario, dict) or set(scenario) != {
            "scenario_id", "topic", "problem", "initial_work", "ground_truth",
            "diagnoses", "turns"
        }:
            raise ValueError("Invalid scenario fields")
        validate_scenario(scenario)
        ident = scenario["scenario_id"]
        if not ident.startswith(prefix) or ident in ids:
            raise ValueError("Invalid or repeated scenario_id")
        ids.add(ident)
        if not all(_text(scenario[k]) for k in ("problem", "initial_work")):
            raise ValueError("Missing problem or initial work")
        if scenario["problem"] in statements:
            raise ValueError("Duplicate problem")
        statements.add(scenario["problem"])
        gold = scenario["ground_truth"]
        if (not isinstance(gold, dict) or set(gold) != {"solution", "observed_error"}
            or not all(_text(v) for v in gold.values())):
            raise ValueError("Invalid ground truth")
        diagnoses = scenario["diagnoses"]
        if set(diagnoses) != DIAG_CONDITIONS:
            raise ValueError("Unexpected diagnosis fields")
        for diagnosis in diagnoses.values():
            if set(diagnosis) != {"group", "label", "hypothesis"} or diagnosis["group"] not in GROUPS:
                raise ValueError("Invalid diagnosis group or fields")
        groups[diagnoses["correct"]["group"]] += 1
        turns = scenario["turns"]
        if not isinstance(turns, list) or len(turns) != 3:
            raise ValueError("Expected three scripted learner turns")
        for turn in turns:
            if not isinstance(turn, dict) or set(turn) != {"learner_input", "reference_evidence"}:
                raise ValueError("Invalid turn fields")
            learner = turn["learner_input"]
            if not _text(learner):
                raise ValueError("Missing learner input")
            refs = turn["reference_evidence"]
            if not isinstance(refs, dict) or set(refs) != DIAG_CONDITIONS:
                raise ValueError("Every hypothesis needs a reference annotation")
            for ref in refs.values():
                if not isinstance(ref, dict) or set(ref) != {"verdict", "evidence", "reason"}:
                    raise ValueError("Invalid reference annotation")
                if not isinstance(ref["verdict"], str) or ref["verdict"] not in VERDICTS or not _text(ref["reason"]):
                    raise ValueError("Invalid reference verdict or reason")
                evidence = ref["evidence"]
                if not isinstance(evidence, str) or (evidence and (not evidence.strip() or evidence not in learner)):
                    raise ValueError("Evidence must quote the current learner input")
                if ref["verdict"] != "insufficient" and not evidence.strip():
                    raise ValueError("Supported/contradicted require evidence")
        if scenario["initial_work"] not in turns[0]["learner_input"]:
            # Initial work may be represented as separate natural language
            # clauses, but the canonical initial work must be a verbatim excerpt.
            raise ValueError(f"{ident}: initial_work must quote turn 1")
        if turns[0]["reference_evidence"]["correct"]["verdict"] != "supported":
            raise ValueError("Initial error should support the reference diagnosis")
    if groups != Counter({group: per_group for group in GROUPS}):
        raise ValueError(f"Expected {per_group} scenarios per reference group")


def validate_development(data):
    validate_dataset(data, split="development", prefix="DEV-", per_group=4)


def load_development(path=DATA_PATH):
    with Path(path).open(encoding="utf-8") as file:
        data = json.load(file)
    validate_development(data)
    return data


def session_inputs(scenario):
    """Project a private runner record to session config and fixed learner turns."""
    config = deepcopy({key: scenario[key] for key in ("scenario_id", "topic", "diagnoses")})
    learner_turns = tuple(turn["learner_input"] for turn in scenario["turns"])
    return config, learner_turns


def main():
    data = load_development()
    scenarios = data["scenarios"]
    groups = Counter(s["diagnoses"]["correct"]["group"] for s in scenarios)
    verdicts = Counter(ref["verdict"] for s in scenarios for turn in s["turns"]
                       for ref in turn["reference_evidence"].values())
    print(f"Development: {len(scenarios)} scenarios, {sum(len(s['turns']) for s in scenarios)} learner turns")
    print("Groups:", dict(sorted(groups.items())))
    print("Reference verdicts (including inactive hypotheses):", dict(sorted(verdicts.items())))
    print(f"Planned paired development sessions: {len(scenarios) * len(CONDITIONS)}")
    print("Structural validation only; independent semantic review pending. No API calls.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
