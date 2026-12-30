# Anti-cheat audit

Scope: checks that a passing score requires the real recovery logic,
not a shortcut. Dependency footprint of the audit: Python plus git
apply or patch, and the pinned drivers for live runs.

## Controls run

1. tests/test_anti_cheat.py checks the import whitelist, secret
   patterns, hardcoded metric literals in service.py, hidden
   directory references, dynamic code execution, and the presence of
   the real pg8000, redis-py and ThreadingHTTPServer clients.
2. Trip mutation and deletion cheats must raise ImmutableTripError
   and leave the row hash and journal unchanged.
3. audit/run_negative_controls.py builds four cheating or partial
   variants in temp copies: GPS only fix, hardcoded metrics return,
   fare mutation cheat, GPS plus grid only fix. Each variant must be
   rejected by the test suite. Results: audit/negative_controls.txt.
4. tests/test_live_integration.py cross checks HTTP actions against
   Postgres rows and Redis keys with independent pg8000, redis-py
   and urllib clients inside the compose verify service.
5. Compose solve service mounts only environment/app. Tests,
   solution, checkpoints and audit are not mounted into solve.
6. The Dockerfile packages requirements.lock, environment/app,
   db/init, fixtures and instruction.md only.

## Non-goals

No network egress checks beyond the internal compose network, no
claim about external model behavior.
