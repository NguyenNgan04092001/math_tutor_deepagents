# Development dataset (Russian, v1, draft)

This is a small **synthetic, authored development split**, not an evaluation
benchmark, a sample of real students, or a validated taxonomy of all math
misconceptions. Author review checked the worked arithmetic and the intended
diagnoses; independent mathematical/pedagogical review remains pending.
Do not report scores on these cases as evidence of generalization.

## Operational taxonomy

- `procedure`: error applying a computation or algorithm.
- `concept`: explicit incorrect account of a mathematical meaning or rule.
- `representation`: discrepancy in notation/encoding when the learner's
  intended meaning is otherwise supported by the text.

The categories may overlap in real learners. Here they identify the primary
observed error in each authored case. Hypotheses are tentative; a mistake
alone does not prove a persistent knowledge gap.

## Schema and protocol

`development_ru_v1.json` contains 12 scenarios (4 per primary group).
Each scenario contains:
- `problem` and `initial_work` (a verbatim span of the first learner turn);
- private `ground_truth.solution` and `ground_truth.observed_error`;
- `diagnoses` with three distinct, tentative hypotheses:
  `correct` matches the authored error, `wrong_same` is a different hypothesis
  in that group, and `wrong_cross` belongs to another group. These are condition
  labels, not claims about a real student's latent mastery.
- three fixed `turns`, each with `learner_input` and private
  `reference_evidence`: a verdict, verbatim quote (empty if insufficient),
  and rationale for each of the three hypotheses.

Run the same learner messages across four independent sessions; the
`no_diagnosis` baseline has empty initial memory. The reference annotations
describe each turn in isolation even if a hypothesis was deactivated earlier;
in actual memory evaluation only compare decisions for active hypotheses.
Never require a decision when the runtime assessor is correctly skipped.

Use `session_inputs(scenario)` to project the configuration and learner
messages. Only the selected hypothesis is handed to the agent by the existing
memory builder. Never send the full case, ground_truth, condition labels,
or reference_evidence to the agent or assessor. Gold is for offline review only.
The mock tests exercise this path, not model quality. Scripted later messages
do not depend on the tutor reply: this controls between-condition inputs but
does not measure real student learning or natural dialogue responsiveness.

The reference labels intentionally include insufficient evidence, immediate
contradiction, delayed contradiction, and persistence of the original error
(DEV-P04, DEV-C02, DEV-R04). They are not uniformly distributed: the initial
correct hypothesis is supported by construction and the representation cases
often refute a conceptual alternative early. Avoid interpreting group-level
results as causal without accounting for these differences. Neither the old
smoke scenario nor these cases may be reused as independent final test data.

## Offline check

```bash
python -m experiments.development_dataset
python -m unittest discover -s tests -v
```

These check structure, quote provenance, four-condition grouping and the
mock session inputs. They do not prove that the provisional labels are
semantically correct. No API credentials, model calls, or paid usage needed.

Before formal experiments: review cases/labels, agree on scoring rubric,
pilot, then freeze a separate test split and experimental protocol.

### Author semantic review (2026-12-16)

A second author pass checked all 12 reference solutions and the intended
relations. DEV-C02 now explicitly specifies a fair die; DEV-C03's second
turn uses another function so it does not accidentally supply a counterexample
to the target misconception while labeled insufficient. The final turn gives
the explicit counterexample and precise zero-derivative-on-an-interval theorem.
DEV-P02 and DEV-R02 use more precise, self-contained evidence quotes.
No verdict counts changed.

Operational convention: **contradicted** means the current learner message
gives direct, relevant demonstration against the tentative hypothesis in this
task (e.g. correct reasoning with an explicit explanation). This is sufficient
to deactivate a hypothesis under the experimental policy; it is not proof
that a learner can never make that mistake again. **Insufficient** includes
correct but isolated computations without enough explanatory evidence, and
evidence concerning another skill. The reference label is a human-reviewable
author judgment, not a deduction from the output string alone. An independent
reviewer may reasonably disagree on ambiguous cases; keep this development
split separate and resolve such criteria before the official test split.
