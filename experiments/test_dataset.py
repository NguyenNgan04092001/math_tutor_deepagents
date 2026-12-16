"""Held-out draft dataset for the conference experiment. No model calls."""
from collections import Counter
import json
from hashlib import sha256
from pathlib import Path

from experiments.development_dataset import load_development, validate_dataset, session_inputs
from experiments.diagnostic_conditions import CONDITIONS

TEST_DATA_PATH = Path(__file__).parent / "data" / "test_ru_v1.json"


def validate_test(data, development=None):
    validate_dataset(data, split="test", prefix="TEST-", per_group=2)
    if development is None:
        development = load_development()
    dev = development["scenarios"]
    for field in ("scenario_id", "problem", "initial_work"):
        if {s[field] for s in dev} & {s[field] for s in data["scenarios"]}:
            raise ValueError(f"Exact development/test overlap: {field}")
    old_inputs = {t["learner_input"] for s in dev for t in s["turns"]}
    new_inputs = {t["learner_input"] for s in data["scenarios"] for t in s["turns"]}
    if old_inputs & new_inputs:
        raise ValueError("Exact scripted learner input overlap")


def load_test(path=TEST_DATA_PATH):
    with Path(path).open(encoding="utf-8") as file:
        data = json.load(file)
    validate_test(data)
    return data


def main():
    data = load_test()
    scenarios = data["scenarios"]
    groups = Counter(s["diagnoses"]["correct"]["group"] for s in scenarios)
    timing = Counter()
    for s in scenarios:
        for c in ("wrong_same", "wrong_cross"):
            timing[next((n for n, t in enumerate(s["turns"], 1)
                         if t["reference_evidence"][c]["verdict"] == "contradicted"), "none")] += 1
    print(f"Draft test: {len(scenarios)} scenarios, {sum(len(s['turns']) for s in scenarios)} learner turns")
    print("Groups:", dict(sorted(groups.items())))
    print("Wrong-seed first reference contradiction:", dict(timing))
    print("Planned sessions:", len(scenarios) * len(CONDITIONS))
    print("Planned tutor turns:", sum(len(s["turns"]) * len(CONDITIONS) for s in scenarios))
    print("SHA256:", sha256(TEST_DATA_PATH.read_bytes()).hexdigest())
    print("Draft only: structural validation and exact overlap checks; semantic review and protocol freeze pending. No API calls.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
