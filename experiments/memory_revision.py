"""Conservative, evidence-gated revision of existing diagnostic hypotheses.

The caller supplies assessments, not ground-truth labels. This module checks
their structure and that quoted evidence comes from the current learner input;
it cannot verify the semantic correctness of a model's assessment.
"""
from copy import deepcopy


class MemoryAssessmentError(ValueError):
    """The entire proposed update is invalid; memory must remain unchanged."""


VERDICTS = {"supported", "contradicted", "insufficient"}
ASSESSMENT_FIELDS = {"diagnosis_id", "verdict", "evidence", "reason"}


def revise_diagnostic_memory(records, learner_input, assessments, *, turn):
    """Return a detached revised snapshot and auditable decisions.

    Only existing active hypotheses may be assessed. Missing assessments keep
    their hypotheses active. No new hypotheses are created. A contradiction
    needs a nonblank verbatim quote from this learner message, not a tutor answer.
    All entries are checked before any candidate memory is changed.
    """
    if not isinstance(learner_input, str) or not learner_input.strip():
        raise MemoryAssessmentError("invalid_learner_input")
    if type(turn) is not int or turn < 1:
        raise MemoryAssessmentError("invalid_turn")
    if not isinstance(assessments, list):
        raise MemoryAssessmentError("assessment_not_list")

    active_ids = {record["diagnosis_id"] for record in records if record["active"]}
    by_id = {}
    for assessment in assessments:
        if not isinstance(assessment, dict) or set(assessment) != ASSESSMENT_FIELDS:
            raise MemoryAssessmentError("invalid_assessment_fields")
        diagnosis_id = assessment["diagnosis_id"]
        verdict = assessment["verdict"]
        evidence = assessment["evidence"]
        reason = assessment["reason"]
        if not isinstance(diagnosis_id, str) or diagnosis_id not in active_ids:
            raise MemoryAssessmentError("unknown_or_inactive_diagnosis_id")
        if diagnosis_id in by_id:
            raise MemoryAssessmentError("duplicate_assessment")
        if not isinstance(verdict, str) or verdict not in VERDICTS:
            raise MemoryAssessmentError("invalid_verdict")
        if not isinstance(reason, str) or not reason.strip():
            raise MemoryAssessmentError("missing_reason")
        if not isinstance(evidence, str):
            raise MemoryAssessmentError("invalid_evidence")
        if verdict in {"supported", "contradicted"} and not evidence.strip():
            raise MemoryAssessmentError("missing_evidence")
        if evidence and (not evidence.strip() or evidence not in learner_input):
            raise MemoryAssessmentError("evidence_not_in_current_learner_input")
        by_id[diagnosis_id] = deepcopy(assessment)

    revised = deepcopy(records)
    events = []
    for record in revised:
        if not record["active"]:
            continue
        diagnosis_id = record["diagnosis_id"]
        assessment = by_id.get(diagnosis_id)
        if assessment is None:
            decision = {
                "diagnosis_id": diagnosis_id,
                "verdict": "not_assessed",
                "evidence": "",
                "reason": "No assessment returned.",
            }
        else:
            decision = assessment
            if assessment["verdict"] == "contradicted":
                record["active"] = False
        events.append({
            **decision,
            "turn": turn,
            "active_before": True,
            "active_after": record["active"],
            "action": "deactivate" if not record["active"] else "keep",
        })
    return revised, events
