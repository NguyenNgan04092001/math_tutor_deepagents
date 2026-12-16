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
