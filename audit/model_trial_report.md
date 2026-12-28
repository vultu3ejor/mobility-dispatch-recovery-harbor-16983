# Model trial report

Scope: one isolated local replay. No external model was run in
this sandbox. The candidate was the reference patch, applied
inside a fresh workspace that contained only instruction.md
and environment/. Tests and solution were not copied in and
the suite ran from outside the trial workspace. No network
was used. Token counts in the log are labeled estimates.

Steps and measured results are in audit/model_trial_log.jsonl.
Baseline exit code: 1 (expected non-zero).
Candidate exit code: 0 (expected zero).
Baseline wait_ms measured: 181.
Candidate wait_ms measured: 189.

Non-goals: no claim about any external model score, no extra
trial sweeps, no live fleet or cluster access.
