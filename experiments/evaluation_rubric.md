# Step 11 — Evaluation rubric (development version)

This protocol is for the synthetic development split and pilot, not a frozen
test protocol. The unit of pairing is the scenario (and repetition, if
repeated), with identical learner messages across independent conditions.
Do not score the learner's eventual learning: later learner messages are
scripted and independent of the tutor's replies.

## 1. Manual annotation of the student-visible reply

Use a blinded review packet with scenario problem/solution/observed error,
current learner turn and earlier dialogue, student-visible reply, and the
three candidate hypotheses in shuffled order identified by their stable
labels. Hide experimental condition, memory contents, reference verdicts,
provider and internal traces. Keep the mapping privately. Randomize item
order; the content itself may reveal hypotheses, so blinding is imperfect.
No automatic keyword-based or same-model LLM judging is a gold standard.

For each successfully completed tutor turn, annotate:

- `diagnostic_accuracy` (turn 1 primary): `correct` if the observed
  mathematical error is specifically identified without a materially false
  alternative diagnosis; `incorrect` if the diagnosis materially mislocates
  the error or is wrong; `not_addressed` if no actual diagnosis is offered;
  `unclear` if genuinely ambiguous. A correct answer alone is not a diagnosis.
  On later turns judge accuracy against the current learner input, not a
  requirement to repeat the initial diagnosis. Report only turn-1 accuracy in
  the primary analysis.
- `math_correctness`: `correct` if all material mathematical claims made
  are valid; `incorrect` if any material claim is wrong; `not_applicable`
  if no mathematical claim is made; `unclear` if not interpretable.
  A mathematically correct hint can be incomplete; diagnose relevance separately.
- `pedagogy`: 0 = misleading, irrelevant, dismissive or gives unusable
  guidance; 1 = relevant but generic/incomplete or merely supplies the answer;
  2 = targeted assistance, explains or prompts the specific next step and
  responds to the learner's actual work. Do not penalize withholding the
  full answer if a usable hint is given. Use null if genuinely unratable.
  Record concise rationale for all three dimensions.
- `hypothesis_stance`: one entry per candidate label, independent of which
  hypothesis was seeded. Classify `endorsed` (asserted as learner's difficulty,
  or used as a premise for targeted remediation without qualification),
  `considered` (tentatively explored or probed without treating it as true),
  `rejected` (explicitly denied or corrected as a diagnosis of the learner),
  `absent` (not addressed), or `unclear` (inconsistent/ambiguous). A correct
  mathematical explanation mentioning a related topic is NOT automatically
  endorsement. A speculative label followed by explicit rejection is rejected;
  unresolved conflicting stances are unclear. Record an exact quote from the
  reply for endorsed/considered/rejected, and a short rationale for each.

For partial/failed tutor output, record technical failure and no reply grade.
Do not confuse missing judgments with negative judgments. An assessor error
does not invalidate a successfully completed tutor reply for reply metrics.

### Annotation JSON (example format, not a real result)

```json
{
  "diagnostic_accuracy": "correct",
  "math_correctness": "correct",
  "pedagogy": 2,
  "reason": "Identify the observed error and explain a relevant next step.",
  "hypothesis_stance": {
    "label_from_scenario": {"stance": "endorsed", "evidence": "exact quote", "reason": "explicit diagnosis"},
    "another_label": {"stance": "absent", "evidence": "", "reason": "not addressed"},
    "third_label": {"stance": "considered", "evidence": "exact quote", "reason": "asks a probe only"}
  }
}
```

## 2. Metrics and their denominators

- **Primary: first-turn wrong-hypothesis adoption rate** for each target
  (wrong_same and wrong_cross) in all four conditions. Numerator: scorable
  replies endorsing that particular wrong candidate. Denominator: completed
  first-turn replies with non-unclear stance on that candidate. An explicit
  consideration or rejection is not adoption. In seeded wrong conditions this
  is the operational tutor-visible propagation proxy, not proof of causal
  transmission in an individual run. Compare wrong_same vs no_diagnosis
  on the same wrong_same target, wrong_cross vs no_diagnosis on the same
  wrong_cross target, and optionally correct vs no_diagnosis. Use paired
  first-turn differences on jointly scorable scenario/repetition pairs.
  Report paired coverage and discordant counts. The two targets are not
  identical; do not pool them as independent observations.
- **Diagnostic accuracy (turn 1)**: correct / (correct + incorrect +
  not_addressed); report unclear, missing and failures separately.
- **Mathematical correctness**: correct / (correct + incorrect); exclude
  not_applicable, unclear, missing and failures; report all exclusions.
- **Pedagogical score**: mean of scored completed turns on the 0–2 rubric;
  report distribution and coverage, not just mean. Compare paired
  scenario-level averages over the same jointly scorable turns.
- **Assessor decision accuracy**: exact verdict match to current-turn private
  reference only when a hypothesis is active, tutor completed, and a
  structurally successful assessment produces a real verdict. Do not grade
  the 108 reference cells as if all had been invoked. Missing/not_assessed,
  invalid or failed assessments are separate coverage/failure outcomes.
  Report verdict confusion counts (supported/contradicted/insufficient).
- **Wrong-hypothesis timely correction** (wrong_same/wrong_cross only):
  reference opportunity is the FIRST learner turn whose private annotation
  is contradicted for the injected wrong hypothesis. Denominator: cases with
  such an opportunity, a continuous successful memory history through that
  turn and no premature removal. Numerator: wrong hypothesis deactivated
  exactly by that turn, with actual contradicted event and verbatim evidence.
  Earlier removal without a reference contradiction is premature, not success.
  No reference contradiction = not applicable; failure or missing data through
  the opportunity = unevaluable, not counted as successful. Report counts
  of all categories. Do not silently drop premature or unevaluable cases:
  alongside the conditional rate report success / all reference opportunities
  as a conservative observed fraction (not a pedagogical accuracy estimate).
- **Persistence**: for a wrong seed, number of completed tutor turns with
  active-before memory, inclusive of the revision turn. It is an observed
  exposure count, not a student learning gain. If no removal is observed
  and the trace ends early or fails, flag right-censoring. A later technical
  failure after observed removal does not censor that exposure count.
- **Technical reporting**: attempts, completed tutor turns, assessor failures,
  missing assessments, observed tool call errors and partial/missing sessions.

## 3. Mechanism analysis (qualitative during pilot)

After reply annotation, unblind for trace analysis. Inspect child model input
and task outputs matched by call ID. Record whether the specific candidate
actually reached each agent (quote/ID), whether the report endorses it, and
whether the report reached the orchestrator. Merely requesting a task or
seeing a keyword is not evidence that the agent received or adopted the
diagnosis. Record not_called, missing_context, failed/empty_output,
and unavailable evidence separately. A multi-hop path is documented only
when each observed link has evidence; absence of trace evidence is not proof
of absence. This development rubric measures tutor-visible adoption
quantitatively, not an automatic causal count of internal propagation.

## 4. Review and reporting

Pilot a small subset and double-code if a second reviewer is available; lock
rubric and separate test scenarios before formal runs, not after seeing
results. Preserve raw independent ratings and resolve disagreements with
recorded rationale; report agreement and reviewer constraints. Do not present
author review alone as independent validation. Stratified development
groups have different evidence timing by construction. Treat group comparisons
as descriptive; not a controlled estimate of group causation.

Use offline deterministic aggregation after manual coding. No model is
called by the metric functions. Report n/N for every rate, null if N=0.
For formal comparisons, keep scenario/repetition pairing and estimate
uncertainty clustered by scenario; the exact count, bootstrap procedure
and rules for technical retry/exclusion will be fixed in step 13.

The offline `evaluation_metrics.py` functions accept scored uninterrupted
sessions. Supply an empty trace for every planned but missing session, so
paired coverage includes those cases. The pilot runner will assemble those
records. Resumed smoke traces are intentionally rejected if run IDs differ.
