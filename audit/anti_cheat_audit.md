# Anti-cheat audit

Scope: checks that a passing score requires the real recovery logic,
not a shortcut. Dependency footprint of the audit: Python standard
library plus git apply or patch.

## Controls run

1. tests/test_anti_cheat.py scans app sources for secret patterns,
   hardcoded metric literals in service.py, and test detection hooks.
2. Trip mutation and deletion cheats must raise ImmutableTripError
   and leave the row hash and journal unchanged.
3. audit/run_negative_controls.py builds four cheating or partial
   variants in temp copies: GPS only fix, hardcoded metrics return,
   fare mutation cheat, GPS plus grid only fix. Each variant must be
   rejected by the test suite. Results: audit/negative_controls.txt.
4. The model trial workspace contained only instruction.md and
   environment/. Tests, solution, checkpoints and audit were not
   copied in. See audit/model_trial_report.md.
5. Compose solve service mounts only environment/app and solution.
   Tests, checkpoints and audit are not mounted into solve.

## Non-goals

No network egress checks beyond the offline design, no live service
probing, no claim about external model behavior.
