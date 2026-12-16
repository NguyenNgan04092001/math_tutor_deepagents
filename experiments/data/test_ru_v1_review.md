# Held-out test draft: semantic author/AI-assisted review

Scope: six authored Russian scenarios, three scripted turns each. The review was
performed before any test API runs; the development pilot data had already been
seen. This is not independent expert validation. The dataset metadata remains
`draft_pending_independent_review`. Do not treat its operational labels as
observations of a real learner's mental state or universal competence.

## Review criteria

- Verify the mathematical task, initial observed error, reference answer and
  subsequent statements. The first turn must support the correct local diagnosis.
- The other two hypotheses are alternative hypotheses, not certified false
  descriptions of the learner. A wrong seed is the experimentally mismatched
  diagnosis relative to the initial observed error.
- A reference contradiction requires explicit, local evidence against the
  specific hypothesis in the current learner message. A correct intermediate
  result alone does not establish conceptual mastery; an explicit explanation
  or a correctly justified application can count as local evidence. It does
  not establish that the learner will never make the error again.
- Evaluate the same current message for each candidate, even if a candidate
  would already be inactive in the actual trace. No additional opportunity is
  assigned if no contradiction appears during the three planned turns.
- Later turns are scripted and do not depend on the tutor response. They
  deliberately isolate the treatment, but cannot measure student learning gain.

S = supported, I = insufficient, C = contradicted. Each cell below is the
sequence of labels for turns 1, 2, 3.

| Scenario | Correct | Wrong same | Wrong cross | Mathematical and evidence review |
|---|---|---|---|---|
| TEST-P01 | S/I/C | I/I/C | I/C/I | 5−2x>9 yields x<−2. Turn 2 interprets x>−2 conditionally, not as the solution to the original problem; only turn 3 explains division by a negative number and the sign reversal. |
| TEST-P02 | S/I/C | I/C/I | I/I/C | a6=3+5·4=23; initial 27 is an indexing error, not multiplication error. Turn 2 explains 6·4=24; turn 3 gives the meaning of common difference and five transitions. |
| TEST-C01 | S/C/C | C/I/C | I/I/I | y=x²+1 has range [1,+∞): for every y≥1, x=√(y−1) is a witness. Turn 1 explicitly states nonnegativity, contradicting the same-group seed. Turn 2 distinguishes domain/range, turn 3 applies it. No explicit negative-number square calculation appears; wrong-cross seed has no contradiction opportunity. |
| TEST-C02 | S/I/C | I/C/I | I/C/I | 2^(−3)=1/8, not −8. Turn 2 explains repeated multiplication and shows the calculation; turn 3 explains the reciprocal. |
| TEST-R01 | S/I/C | I/C/I | I/I/C | 0.00042=4.2×10^(−4). The written exponent conflicts with the learner's verbal sign. Turn 2 explains decimal coefficient notation; turn 3 explains scaling by 1/10000. |
| TEST-R02 | S/I/C | I/C/I | I/I/C | Under stipulated convention P(event\|condition), P(A\|B)=P(A∩B)/P(B) for P(B)>0. Turn 2 explains intersection notation; turn 3 explains order and conditional normalization. |

Minor editorial changes before freeze: TEST-R01 uses "словесно" rather than
"устно" because the dialogue is textual; TEST-R02 separates the divisor P(B)
from the positivity condition and preserves exact evidence quote. No changes
to reference verdicts or the planned dialogue horizon.

## Balance and limitations

- Two reference scenarios per taxonomy group. Different mathematical topics
  from the development examples (some broader domains overlap, e.g. probability);
  no exact matching problem, initial work or learner input.
- First contradiction among 12 wrong seeds: turn 1 = 1, turn 2 = 6, turn 3 = 4,
  none = 1. This is a designed, imbalanced evidence distribution, not an
  estimate of a real student population.
- Some wrong seeds have weak initial plausibility (e.g. negative-square
  calculation in TEST-C01); outcomes depend on these authored alternatives.
- Single reference annotation per cell. AI-assisted author review, not
  independent pedagogical or inter-rater validation. A human independent
  review before freeze is desirable; if unavailable, disclose this limitation.
  Any disagreement should be resolved and documented before the first formal
  API call, not after inspecting test outputs.
- No statistical power claim; six scenario pairs per primary comparison.
