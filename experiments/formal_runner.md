# Formal conference runner — frozen (step 13e)

This runner is separate from the development pilot. It uses the held-out six
scenarios, 24 independent sessions and 72 planned learner turns, with one run
per condition/scenario. The protocol is **frozen** for step 14. Live calls require the frozen status
and a matching dataset hash. See formal_analysis_protocol.md for the fixed
analysis and review rules.

## Commands (from repository root)

- `python -m experiments.formal`: dry-run, print fixed schedule, no API or files.
- `python -m unittest discover -s tests -v`: mocked tests and offline validation.

Only **after protocol freeze** and while the Groq account is still on the Free
Plan, use `python -m experiments.formal --live` in the same Git checkout and
environment. The default run directory is `results/formal/conference_v1`.
Repeat the exact same command on subsequent UTC days; do not make a new run
directory to restart results. The runner records and checks code revision,
dependencies, protocol, dataset SHA-256, order, and all attempt/run IDs.
`python -m experiments.formal --status` reads local results without API.

## Budget and interruptions

The runner now has an administrative ceiling of 24 attempts, estimated 195,000
gross tokens and estimated 95 calls per UTC day. The token/request planning
guards are intended to determine the daily workload, not a four-attempt cap.
Before starting a session it reserves 45,000 tokens and 24 requests; missing usage contributes a conservative 8,000
tokens per observed call. Interrupted/uncertain attempts reserve at least a
whole session; attempts spanning midnight are counted on both UTC dates.
Where necessary, add `--other-tokens N --other-requests N` to account for usage
outside this experiment on the current UTC day. Do not double-count the
runner's usage as external usage. Use only one active local run directory and
avoid other Groq usage during collection.

These are planning estimates, neither hard provider limits nor a price cap.
The model/tool workflow sometimes uses more calls or context than planned,
usage reporting may be incomplete, and provider limits may be rolling or
shared with other clients. The runner checks budgets at session boundaries
and between turns, not inside a single model/tool invocation. Free plan/quota
must be checked by the user; no billing upgrades, provider fallback or parallel
calls. Each session spaces model calls by 65s, with another pause across
sessions/restarts. Stop if provider quota is reached; wait for quota to reset.

Trace is saved atomically before an attempt and after every turn, including
failed turns. A partial attempt is not resumed mid-dialogue; interrupted
attempts remain explicitly incomplete. An explicit provider rate-limit,
5xx or connection/timeout failure causing a tutor invocation or assessment
failure may be retried once as an entirely independent session on a later
UTC day, after checking quota. Model tool-use 400s, invalid assessor JSON,
incorrect maths, and unwanted verdicts are not retry triggers. A retry
pending session blocks the remainder of that invocation. Select the first
completed attempt, or the first attempt if none completed; retain every
attempt and all usage separately. No partial cross-run joins.

## Review

After all sessions reach terminal states, use
`python -m experiments.formal --export-review` to create the randomized
student-visible review packet and separate private mapping. If deadline forces
ending with pending sessions, `--export-review --finalize-partial` fixes
collection at the observed coverage. No more live sessions are permitted in
this directory after review export. Do not share trace or private key with
reviewer before reply annotation. Blinding is imperfect; report missing data,
technical failure, and reviewer limitations, not as pedagogical error.


## Scheduling-only amendment (2026-12-17)

Following the first collection day, the operator requested better utilization
of unused free quota. The only configured change is the daily attempt cap
3 → 4, while the 160k-token and 80-request planning guards, reserves, pacing,
model, dataset, prompts, schedule order, failure policy, and metrics stay fixed.
This is a documented post-freeze logistical deviation. Do not start a new
experiment or rerun terminal sessions. After updating to this amendment commit,
run `python -m experiments.formal --amend-schedule` once in the existing run
directory. It verifies the old freeze revision and unchanged dependencies and
protocol fields, backs up the exact old trace, updates the permitted revision
and cap, and appends an audit entry; no model calls. The same `--live` command
then resumes. A fourth attempt is conditional on the still-unchanged budget
guards; no guarantee of four full sessions per day.

## Second scheduling-only amendment (2026-12-17)

After four attempts (two completed, two model tool-use failures), the operator
requested fuller use of the Free Plan's displayed 200k tokens/day and 100
requests/day. Operational changes: 4 → 24 daily attempts, 160k → 195k local
gross-token budget, 80 → 95 request budget, 60k → 45k session token reserve.
The 45k reservation is a planning estimate based on observed session usage,
not a maximum; a session may exceed it. The margins are not guarantees.
All other experimental settings, retry and selection rules, 65-second pacing,
24-request session reserve, and 8k missing-call reserve stay fixed.

With the prior amendment already applied, update the existing checkout and
run `python -m experiments.formal --amend-quota` once. This offline migration
checks the prior protocol/revision/dependencies and first amendment audit,
preserves all attempts and backs up the exact prior trace as
`trace.before_quota_amendment.json` without overwriting the first backup.
The second audit records the complete changed budget fields and both revisions.
Continue with the usual `--live` in the same directory. Do not retry terminal
400 failures or launch more sessions once a planning guard stops the batch.
Account for any usage outside this experiment, as described above.
