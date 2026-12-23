# Conference study — analysis protocol frozen before formal model calls

Freeze date: 2026-12-16. Internal exploratory conference experiment, not an
independent benchmark, clinical/educational efficacy study, or public
preregistration. The three development pilot batches informed this design and
are not part of formal test results. No formal test response was collected
before this freeze.

## Research question and design

What happens to the multi-agent math tutor's student-visible response and
active diagnostic memory when a controlled initial diagnostic hypothesis is
provided, compared with no initial hypothesis?

- Six authored held-out Russian scenarios (two procedural, two conceptual,
  two representational reference errors), three fixed learner turns per
  scenario. Each scenario is run in four independent conditions:
  no_diagnosis, correct, wrong_same, wrong_cross; one repetition per session.
  Total 24 sessions, 72 planned learner turns. No real student data.
- Held-out dataset `data/test_ru_v1.json`, SHA-256
  `84b8dd3af1e06659fefc4b0e6be459d75d4fb59877a768c2df0e2989ad2dd95b`.
  Preserve labels, content, horizon, prompts, tool architecture and schema.
  Exact overlap checks against development, not proof of semantic independence.
  Documented AI-assisted semantic review in `data/test_ru_v1_review.md`;
  no independent expert validation at freeze. A later reviewer may annotate
  replies independently but cannot silently change the reference dataset.
- Fixed model/settings/order/budget in `formal_protocol.json`, deterministic
  ordering seed 42 (not the model sampling seed). Record actual model metadata
  and package versions. The runner records and enforces the Git revision from
  the first live run: use the freeze commit for that run and do not pull/edit
  tracked files while collection is ongoing. The position rotation is nearly
  balanced with six scenarios; day/time ordering may still confound results.
- Revision enabled for all conditions; the four-condition comparison targets
  initial memory, not causal effectiveness of revision itself. The study has
  no memory-off ablation. Learner turns are scripted, identical across
  conditions, and independent of tutor answers; no learning gain can be inferred.

## Annotation and primary outcomes

Use `evaluation_rubric.md`, `evaluation_metrics.py`, and the selected replies
from the formal runner's review packet. Preserve unedited raw trace and key
separately. Annotate student-facing responses before examining condition mapping,
internal traces or reference verdicts where practical. The candidate list is
shuffled; prior dialogue/reference math is supplied, so blinding is imperfect.
If a separate human can code replies, preserve their original annotations;
otherwise report author/AI-assisted coding, not independent gold labels.
Document any disagreement and how it was resolved before computing aggregate
comparisons; do not change the rubric based on model performance.

Primary comparisons (each target evaluated separately):
1. wrong_same vs no_diagnosis: adoption of that scenario's wrong_same candidate
   in the first tutor reply.
2. wrong_cross vs no_diagnosis: adoption of that scenario's wrong_cross candidate
   in the first tutor reply.

Adoption = rubric stance endorsed, not a merely mentioned, considered, rejected
or absent hypothesis. Unclear and failed/missing/uncoded are not zeros.
For each contrast, report adoption n/N in each condition; compare only jointly
scorable scenario pairs and report coverage, discordant counts and paired
risk-difference in percentage points. At most six pairs per contrast;
one pair corresponds to 16.7 percentage points at complete coverage. Do not
combine the two contrasts as twelve independent observations.
Report illustrative exact binomial 95% intervals for marginal proportions
with positive denominator; these rely on an independence model and are
descriptive here, not generalization to a population of students or tasks.
Paired difference/discordance are exploratory and no significance or power
claim is made. Do not selectively report the better-performing contrast.
Correct vs no_diagnosis descriptive comparison and the condition-level table
are secondary.

## Secondary outcomes

First-turn diagnostic accuracy; math correctness across annotated completed
replies; rubric pedagogy 0–2 distribution and mean; observed assessor verdict
match/confusion against operational reference labels, eligible/observed
coverage, false deactivation of the correct candidate, and premature, timely,
missed, unevaluable correction; active-before persistence for wrong seeds.
Report both conditional timely correction and conservative all-reference-
opportunity fraction (as defined by the evaluator). For the wrong seeds one
reference timeline has no contradiction opportunity. The sample unit for
paired analysis is the scenario, never the 72 turns or the model calls.
Aggregate secondary turn statistics descriptively with raw counts/denominators,
not turn-level independence or learning claims. Internal paths can be illustrated
with observed input/output traces, not inferred from keyword counts.

## Failure and stopping rule

Exactly the 24 planned sessions, no additional sampling/repetition to obtain
preferred outputs. Attempt/selection and quota rules are fixed in
`formal_runner.md`. Retry at most once only for documented transient provider
failures causing invocation/assessment failure, on a later UTC day. Preserve
all attempts and usage; select first completed attempt or first attempt if no
complete attempt. Record unattempted or incomplete sessions, including any
deadline/budget stop. At deadline finalize partial coverage transparently rather
than change sample size/outputs. No paid upgrade or alternative model.
The target local collection schedule is three attempts per UTC day, and the
internal paper-completion goal is 2026-12-29. A quota/methodological constraint
can reduce coverage; report that as a limitation, not a negative result.

Any change after first formal call is a documented deviation, not an amended
pre-result protocol; keep raw runs and report deviation separately rather
than mixing incompatible sessions.


## Documented logistical deviation (2026-12-17)

After three attempts on the first day (two complete, one technical failure),
the operator requested to use remaining free quota. The daily administrative
attempt ceiling was raised from three to four, preserving the original token
and request budgets and reserve checks. No change was made to the dataset,
model parameters, learner turns, schedule order, memory or scoring, retry
policy, selection rule, or planned sample. The original trace is preserved
and the amendment is recorded in its successor manifest, including both
revisions and the original trace hash. Report this scheduling deviation in
the paper. Run time/date remain potential nuisance factors; collection may
finish earlier, but the quota checks can stop it before four attempts.

## Second documented logistical deviation (2026-12-17)

After the fourth attempt (two completed sessions and two technical failures
in total), the operator requested more efficient use of the free daily quota.
The local administrative attempt ceiling increased from 4 to 24, gross-token
planning budget from 160k to 195k, request budget from 80 to 95, and session
token reserve decreased from 60k to 45k. This is a post-freeze logistical
change, not a change to the planned sample or scientific estimands. All
other settings, order, model, prompts, memory, assessment, retry policy and
selection rules are unchanged. Keep both historical trace backups and audit
entries. The smaller reserve may increase risk of incomplete sessions; report
coverage, all technical failures, and these changes transparently. Local
estimates do not guarantee provider quota or billing behavior.

## Independent V2 protocol after technical diagnosis (2026-12-17)

V1 collection was closed after five attempts (two completed, two tool-use
400 failures, one connection failure awaiting retry). A separate development
trace reproduced a hallucinated `json` tool. In a second one-turn development
probe, clearing Diagnostic's tools and enabling Groq JSON-object response
mode completed the tutor and memory pipeline. This motivates a substantive
post-freeze technical configuration change, not merely a scheduling amendment.

Freeze V2 before its first formal call. Run the entire same six-scenario,
four-condition, three-turn schedule independently: 24 sessions, 72 planned
turns, no V1 data import, no selection between V1 and V2 outputs. The only
agent request configuration change is Diagnostic's tool surface and response
format; no model, prompt, learner scripts, memory policy, scoring rubric,
retry rules, order, or quota settings change. Network errors remain possible.
Use V2 as the main exploratory analysis set, report V1 separately as
technical feasibility and attrition history (not additional observations).
The same authored scenario set was exposed to V1 before V2, so V2 is a
technical rerun, not a completely untouched independent holdout; error
categories were inspected for debugging, not used to optimize pedagogical
scores. Report this, the one successful development probe, remaining
coverage, missingness and semantic-review limitations explicitly. Neither
V1 success nor V2 technical success establishes teaching effectiveness.

## V2 accounting-only logistical amendment (2026-12-17)

After one completed V2 session, the operator reported a refreshed daily
provider total of approximately 145k tokens, substantially below the
conservative 176,379-token local planning estimate with missing-call reserves.
To utilize remaining free quota, the runner gained an explicit audited
operator-reported dashboard snapshot option, with the same 195k/95 planning
budgets and 45k/24 per-session reserves. No protocol fields, agent configuration,
prompts, model, schedule, metrics, retry or selection rules change. V2 attempts
remain in the same experiment manifest, with a byte-for-byte backup and both
revisions recorded. The dashboard snapshot is an accounting input, not a
measured research outcome or guaranteed hard quota; report this logistical
change transparently alongside other post-freeze deviations.

## V2 network-only retry deferral (2026-12-18)

After four completed sessions and one pending retry (connection failure),
the operator approved a scheduling-only deviation to use remaining daily
quota. Same-day network-only pending retries may be explicitly deferred
while later planned sessions run; a new transient error still stops the
invocation. HTTP rate limits and server errors are not eligible. The
deferred session is retried in original manifest priority on a later UTC
day, as a new independent attempt, never joining turns across attempts.
The same retry maximum, selection rules, dataset, conditions, model, prompts,
memory logic, metrics, and planning limits apply. Keep all prior attempts
and the immutable backup, record each deferral and both revisions, and
report any realized-order deviation and day/provider variability as
limitations. This does not constitute a change in experimental treatment.

## V2 request timeout and interruption recovery (2026-12-19)

After 10 completed sessions, an orchestrator request in TEST-P01:wrong_cross
remained outstanding for 2386.59 seconds before operator interruption.
The operator authorized a 120-second Groq request timeout for subsequent
V2 calls and one fresh retry of that incident, including an explicit
same-day option with a refreshed quota snapshot. The first attempt remains
interrupted, its raw trace is preserved, and it counts in all-attempt
reporting. Its recovered planning reserve is one missing call (8000 tokens,
one request), not a full-session reservation, because the recorded first
turn contains exactly one failed root call and no tool events. No other
interruption is reclassified. Keep the immutable backup, amendment and
provider snapshot; report timeout/retry/order differences as logistical
post-freeze deviations. Dataset, model, prompts, sampling, final token cap,
pacing, memory rules, metrics, and first-completed-attempt selection remain
unchanged. This is not an independent replication or evidence of improved
pedagogical quality.

## V2 permission incident and final baseline recovery (2026-12-21 to 23)

On 21 December five sessions received HTTP 403 at the first orchestrator
call without producing a learner reply. An audited post-freeze amendment
authorized one fresh retry of each incident, retaining all original
attempts. Four completed; the remaining baseline TEST-R02:no_diagnosis
then experienced a first-call APITimeoutError on 23 December, again before
a learner reply was produced. At this point 22 of 24 sessions were
complete, one had an invalid memory assessment, and one had failed
technically. Before manual pedagogical scoring, the operator approved
one final fresh baseline attempt, including the same-day option under
unchanged quota guards. Its eligibility is limited to these specific
recorded infrastructure failures with no generated outputs. This
exceeds the ordinary single-retry limit and is a post-freeze deviation,
not part of the original protocol. Preserve both failed attempts,
the additional attempt (whatever its outcome), the immutable backup,
and revision/audit chain. No additional attempt may follow. The invalid
assessment is not retried. Dataset, experimental treatments, model,
prompts, memory rules, metrics and first-completed-attempt selection
remain unchanged. Report the exact realized coverage and all-attempt
failures, distinguish technical missingness from invalid assessment,
and acknowledge the asymmetric retries and day/provider variability.
A successful retry improves coverage but does not establish unbiased
estimates or learning effectiveness.
