# Formal conference runner — historical V1 and independent V2 (step 14)

**Current collection uses V2.** V1 is preserved and closed after technical
failures; its commands below describe the historical protocol. Do not migrate
V1 attempts. See the V2 section at the end for the current commands.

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

## V2: diagnostic JSON mode, independent collection (2026-12-17)

The formal V1 run stopped after five attempts (two completed, two terminal
Diagnostic HTTP 400 tool-use errors, one transient Orchestrator connection
error marked retry_pending). The development-only probe on DEV-P02,
wrong_same, one turn, reproduced a 400: the model attempted a tool named
`json`, which was not in the supplied filesystem tool list. A second
development probe applied a Diagnostic-only wrap_model_call middleware
that clears request tools and uses Groq `response_format={"type":"json_object"}`.
It completed the same turn (6 observed model calls, 14,752 reported tokens).
Technical probe IDs in the operator's local results: 
`0cc3e522688f4650937b71d380c9a987` (failure) and
`54011e5d649a4055a40c666f22cbbd4f` (completed). These are not test results.
The exact failed generations of the two historical V1 400s were not saved,
so the reproduced failure is evidence, not proof of their identical cause.
A single successful probe is not a reliability guarantee.

The opt-in `json_object_no_tools` implementation is in diagnostic_json.py.
It adjusts requests only for Diagnostic; all prompts, other agents, model,
temperature, max output, memory, call pacing, failure policy, scheduling
reservations and scoring remain unchanged. V2's schema is 2, protocol is
`formal_protocol_v2.json`, and the default run directory is
`results/formal/conference_v2` (fresh trace; no V1 import). The old
`results/formal/conference_v1` and both backups must remain intact.
V1 status is still available via `python -m experiments.formal --status`.
V1 live collection is closed on this revision.

From the updated clean repository root:
- `python -m unittest discover -s tests -v` (offline)
- `python -m experiments.formal_v2` (dry run, no API calls)
- `python -m experiments.formal_v2 --live --other-tokens N --other-requests R`
- `python -m experiments.formal_v2 --status`
- `python -m experiments.formal_v2 --export-review` (when terminal, or explicitly
  finalize partial coverage as above).

V2 live requires explicit today's UTC usage outside V2; include V1 and all
development/debug calls. The default V1 trace is checked against the supplied
values so the operator cannot underestimate its recorded usage. Do not count
V2 calls twice. On 2026-12-17 the observed pre-V2 logs imply a conservative
local estimate of 140,007 tokens and 42 requests outside V2
(114,351/34 from V1, 10,904/2 from failed dev probe, 14,752/6 from fixed probe).
This is a lower bound if other calls were made; compare the provider dashboard
and increase for any additional usage. On a new UTC day with no other usage,
pass `--other-tokens 0 --other-requests 0`. Keep Groq Free active and avoid
concurrent runs. V2's planning guard can start a session only with the full
45k-token/24-request reservation available; it is not a provider quota counter.

An optional development run for the checked-in mode is
`python -m experiments.pilot --scenario DEV-C01 --conditions wrong_same --turns 1 --diagnostic-mode json_object_no_tools --output-dir results/technical_v2 --live`.
Count its calls as outside V2. No additional tuning on the test set. Preserve
all V2 terminal technical failures under the same retry rules and report
coverage; do not silently modify the protocol if more failures occur.

## V2 accounting-only reconciliation (2026-12-17)

The first V2 session completed 3/3 learner turns with 14 reported calls and
36,372 tokens. The conservative combined planning total was 176,379, whereas
the operator's refreshed Groq Dashboard showed approximately 145,000 tokens
for the UTC day. Earlier dashboard observations lagged the reported usage.

A scheduling-only amendment enables the operator to provide a fresh,
rounded-up whole-account dashboard total for the current UTC day. No protocol
field changes: 195k daily planning budget, 95 requests, 45k/24 session reserve,
8k missing-call reserve for subsequent calls, and all scientific settings and
failure rules remain unchanged. The V2 revision is explicitly migrated offline
with an exact backup, not restarted:

`python -m experiments.formal_v2 --amend-provider-quota`

This checks the original V2 revision, identical protocol and dependencies,
and existing attempt continuity; saves
`trace.before_provider_quota_amendment.json` byte-for-byte, and records the
revision change. No calls are made. Do not overwrite or migrate V1.

Only after confirming the dashboard is refreshed (it can lag), same UTC date,
same project/model quota, all other usage included, and Free Plan still active,
use for example:

`python -m experiments.formal_v2 --live --provider-tokens 146000 --provider-utc-day 2026-12-17 --other-requests 42`

The 146k is a rounded-up operator input based on approximately 145k displayed,
not an independently verified API reading. Refresh and use a higher number if
needed; add all other requests. Do not supply --other-tokens in the same
command. The snapshot includes V2 and is recorded before any new attempts.
The runner subtracts already-accounted V2 local usage once when calculating
effective outside token use (never negative), rejects a total below recorded
V1/V2 reported tokens, and rejects stale totals relative to previous snapshots
and subsequent reported V2 usage. Future calls still add their local usage and
missing-call reserves. Request planning remains conservative. Preserve raw
usage, all attempts, and accounting audit entries. With a 146k baseline,
49k planning headroom remains; the 45k reserve allows one more ordinary
session, then the usual guard applies. This is not a guaranteed provider
quota or cost cap. No concurrent usage; never upgrade from Free to use this
runner. On a new UTC day with no outside use, use the normal
`--live --other-tokens 0 --other-requests 0` command.

## V2 network-only retry deferral (2026-12-18)

After four completed sessions and a fifth session with a transient connection
failure, an operator-approved scheduling-only amendment permits continuing
later unstarted sessions in the same UTC day, without attempting the failed
session again that day. Stop any running process before updating. Run
`python -m experiments.formal_v2 --amend-connection-deferral` once; it checks
the prior revision and unchanged protocol/dependencies, saves
`trace.before_connection_deferral_amendment.json` byte-for-byte, and records
the revision transition. No API calls are made.

If the connection has recovered, Free Plan remains active, and no other
usage has occurred on the current UTC day, continue with:

`python -m experiments.formal_v2 --live --other-tokens 0 --other-requests 0 --defer-connection-retries`

Provide actual conservative outside usage if applicable. This option skips
only a same-day pending retry whose failed turn has explicit connection or
timeout errors with no HTTP status in every failed model call. HTTP 429,
5xx and other errors are not deferred. New transient failures still stop
the invocation. The original failed attempt stays pending; the next UTC day
the normal command retries it first, from a fresh session. The option does
not increase quota or retry limits. Audit entries identify the deferred
session/attempt and UTC time. Planned manifest order and selection policy
remain unchanged; realized chronological order may differ. Keep all backups
and attempts, including failures.

## V2 request timeout and recorded hang recovery (2026-12-19)

After 10 completed sessions, the first orchestrator call in
TEST-P01:wrong_cross was interrupted by the operator after 2386.59 seconds.
V2 now explicitly passes a 120-second request timeout to ChatGroq; SDK
automatic retries remain disabled. This is a network timeout, not a hard
wall-clock guarantee for an entire agent graph or session. Existing API
connection/timeout failure handling remains unchanged.

Run `python -m experiments.formal_v2 --amend-hang-timeout` once after updating.
The amendment accepts only this incident on 2026-12-19 with one recorded
first-turn failed root call, no response, no tool events, KeyboardInterrupt
and duration >=120 seconds. It saves the original trace byte-for-byte, keeps
the attempt status interrupted and all turn evidence, and adds a recovery
marker allowing exactly one independent full-session retry. The recorded
missing call still reserves 8000 tokens and one request, rather than a full
session reservation; all other interruptions retain the full reserve. Both
planning totals and the revision transition are audited.

For a same-day retry, first refresh the dashboard and round up its total
(e.g. 130000 for approximately 128k displayed), confirm Free Plan, include
outside requests, and use:

`python -m experiments.formal_v2 --live --provider-tokens 130000 --provider-utc-day 2026-12-19 --other-requests 0`

Use an updated, higher dashboard figure if necessary. The local estimate
after this specific amendment is 136203 tokens, subject to the 195k/95
planning limits and 45k/24 per-session reserve. The snapshot cannot reduce
the remaining local reserve. Only the audited incident may retry on the
same day; other transient failures retain the previous later-day rule.
If the day changes, use the normal next-day command with outside usage.

## V2 permission incident and final baseline recovery (2026-12-21 to 23)

Five first-turn orchestrator HTTP 403 failures on 21 December had no
generated replies. The offline permission-recovery amendment retained
the original attempts and authorized one independent retry for each.
Four of these retries completed. TEST-R02:no_diagnosis then failed at
the first orchestrator call with APITimeoutError on 23 December, again
without a generated reply.

After pulling the final recovery revision, run the offline tests, then:

`python -m experiments.formal_v2 --amend-final-timeout-recovery`

It validates the exact previous revision, unchanged dependencies and
frozen protocol, both first-call failures and the collection state
(22 complete, one assessment-incomplete, one tutor-failed). A byte-for-byte
backup is saved as trace.before_final_timeout_recovery_amendment.json;
the audit retains both IDs, original revision chain and unchanged
planning usage. Only the baseline becomes retry-pending. The invalid
assessment in TEST-R01:wrong_cross remains untouched.

With Free Plan active, checked connectivity and sufficient quota, use
the regular V2 live command with actual outside usage or a fresh provider
snapshot. This particular final retry is eligible the same UTC day;
budget, pacing, 120-second request timeout and the first-completed-attempt
selection rule remain unchanged. The third attempt starts at turn 1
with a new run ID. No fourth attempt is authorized, even on failure.
Do not start a new run directory or remove the checkpoint. Do not retry
a session based on pedagogical content or failed assessment output.
