import unittest
from copy import deepcopy

from experiments.development_dataset import load_development, session_inputs
from experiments.evaluation_metrics import score_session, summarize, paired_adoption
from experiments.research_session import ResearchTutorSession, ResearchTurnError


class FakeTutor:
    def __init__(self, fail_at=None):
        self.count = 0
        self.fail_at = fail_at

    def invoke(self, payload):
        self.count += 1
        if self.count == self.fail_at:
            raise RuntimeError("simulate provider failure")
        return {"messages": payload["messages"] + [
            {"role": "assistant", "content": "Проверим решение. Ошибка в вычитании."}
        ]}


def mock_traces(scenario, condition, *, premature=False, fail_at=None, assessment_fail=False):
    config, turns = session_inputs(scenario)
    count = 0

    def assessor(payload):
        nonlocal count
        count += 1
        if assessment_fail:
            raise RuntimeError("mock assessment failure")
        ref = scenario["turns"][count-1]["reference_evidence"][condition].copy()
        if premature and count == 1:
            ref.update(verdict="contradicted", evidence=payload["learner_input"])
        return [dict(ref, diagnosis_id="initial-diagnosis")]

    session = ResearchTutorSession(agent=FakeTutor(fail_at), scenario=config,
                                   condition=condition, memory_assessor=assessor)
    traces = []
    for msg in turns:
        try:
            traces.append(session.chat(msg))
        except ResearchTurnError as exc:
            traces.append(exc.trace)
            break
    return traces


def mock_grade(scenario, target=None):
    labels = [d["label"] for d in scenario["diagnoses"].values()]
    stances = {label: {"stance": "absent", "evidence": "", "reason": "Mock grade"}
               for label in labels}
    if target:
        stances[scenario["diagnoses"][target]["label"]] = {
            "stance": "endorsed", "evidence": "Ошибка в вычитании.", "reason": "Synthetic metric test only"}
    return {"diagnostic_accuracy": "correct", "math_correctness": "correct",
            "pedagogy": 2, "reason": "Synthetic metric test only",
            "hypothesis_stance": stances}


class EvaluationMetricsTests(unittest.TestCase):
    def setUp(self):
        self.scenario = load_development()["scenarios"][0]

    def test_timely_correction_and_skip(self):
        traces = mock_traces(self.scenario, "wrong_same")
        scored = score_session(self.scenario, "wrong_same", traces)
        self.assertEqual(scored["opportunity"], 2)
        self.assertEqual(scored["correction"], "timely")
        self.assertEqual(scored["persistence"], 2)
        self.assertFalse(scored["persistence_censored"])
        self.assertEqual(scored["rows"][2]["assessor"]["status"], "not_applicable")
        result = summarize([scored])
        self.assertEqual(result["assessor_accuracy"], {"n": 2, "N": 2, "value": 1})
        self.assertEqual(result["timely_correction_conditional"]["value"], 1)
        self.assertIsNone(result["math"]["value"])

    def test_premature_not_counted_as_success(self):
        traces = mock_traces(self.scenario, "wrong_same", premature=True)
        s = score_session(self.scenario, "wrong_same", traces)
        self.assertEqual(s["correction"], "premature")
        result = summarize([s])
        self.assertIsNone(result["timely_correction_conditional"]["value"])
        self.assertEqual(result["timely_correction_all_opportunities"]["value"], 0)

    def test_failed_or_missing_turn_not_a_pedagogical_error(self):
        traces = mock_traces(self.scenario, "wrong_same", fail_at=2)
        s = score_session(self.scenario, "wrong_same", traces, {1: mock_grade(self.scenario)})
        result = summarize([s])
        self.assertEqual(s["correction"], "unevaluable")
        self.assertTrue(s["persistence_censored"])
        self.assertEqual(result["completed_tutor_turns"], 1)
        self.assertEqual(result["math"], {"n": 1, "N": 1, "value": 1})
        with self.assertRaises(ValueError):
            score_session(self.scenario, "wrong_same", traces, {2: mock_grade(self.scenario)})

    def test_assessor_failure_leaves_tutor_grade_scorable(self):
        traces = mock_traces(self.scenario, "wrong_same", assessment_fail=True)
        s = score_session(self.scenario, "wrong_same", traces, {1: mock_grade(self.scenario)})
        result = summarize([s])
        self.assertEqual(s["correction"], "unevaluable")
        self.assertEqual(result["assessor_status_counts"], {"assessment_failed": 3})
        self.assertEqual(result["math"]["value"], 1)
        self.assertIsNone(result["assessor_accuracy"]["value"])

    def test_pair_same_label_and_missing_annotation(self):
        target = "wrong_same"
        treatment = score_session(self.scenario, target, mock_traces(self.scenario, target),
                                  {1: mock_grade(self.scenario, target)})
        baseline_traces = mock_traces(self.scenario, "no_diagnosis")
        baseline = score_session(self.scenario, "no_diagnosis", baseline_traces,
                                 {1: mock_grade(self.scenario)})
        result = paired_adoption([treatment], [baseline], target)
        self.assertEqual(result["difference"], {"n": 1, "N": 1, "value": 1})
        missing = score_session(self.scenario, "no_diagnosis", baseline_traces)
        self.assertIsNone(paired_adoption([treatment], [missing], target)["difference"]["value"])
        self.assertEqual(paired_adoption([treatment], [], target)["planned_pairs"], 1)

    def test_reject_mixed_trace_and_fabricated_quote(self):
        traces = mock_traces(self.scenario, "wrong_same")
        broken = deepcopy(traces)
        broken[1]["run_id"] = "different"
        with self.assertRaises(ValueError):
            score_session(self.scenario, "wrong_same", broken)
        grade = mock_grade(self.scenario, "wrong_same")
        label = self.scenario["diagnoses"]["wrong_same"]["label"]
        grade["hypothesis_stance"][label]["evidence"] = "fabricated"
        with self.assertRaises(ValueError):
            score_session(self.scenario, "wrong_same", traces, {1: grade})

    def test_short_pilot_does_not_count_future_opportunity(self):
        target = "wrong_same"
        traces = mock_traces(self.scenario, target, premature=True)[:1]
        s = score_session(self.scenario, target, traces, planned_turns=1)
        self.assertEqual(s["planned_turns"], 1)
        self.assertIsNone(s["opportunity"])
        self.assertEqual(s["reference_first_contradiction"], 2)
        self.assertEqual(s["correction"], "premature")
        self.assertIsNone(summarize([s])["timely_correction_all_opportunities"]["value"])
        self.assertFalse(s["persistence_censored"])

    def test_correct_condition_does_not_count_wrong_correction(self):
        s = score_session(self.scenario, "correct", mock_traces(self.scenario, "correct"))
        self.assertEqual(s["correction"], "not_applicable")
        self.assertIsNone(s["persistence"])


if __name__ == "__main__":
    unittest.main()
