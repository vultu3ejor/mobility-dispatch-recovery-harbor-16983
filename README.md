# Mobility dispatch recovery harbor

Scope boundary: one Harbor B4 fault diagnosis and recovery task for a
ride-hailing spatial dispatch service. Four modules, one seeded
outage, exact SLOs. Minimal dependency footprint: Python 3.12
standard library only at runtime, zero third party packages. Postgres
16 is declared in compose with a schema file for the containerized
layout. Timeline: M1 baseline, M2 GPS DLQ, M3 ghost reaper and
surge, M4 lock order and fare journal, then tests and audit.

Honest verification note: local verification ran in the build sandbox
with the Python standard library unittest runner. No pytest and no
Docker were available in that sandbox, so no Docker build timing is
claimed. Dockerfile and docker-compose.yml are provided for
containerized runs. Tests are unittest.TestCase style and also run
under pytest where it exists.

## Layout

1. task.yaml and instruction.md: Harbor metadata and the contract.
2. environment/app: gps_ingestor, spatial_grid, dispatch_api,
   fare_reconciler, service, http_api. The committed app is the degraded
   baseline.
3. environment/logs/incident.jsonl: seeded incident sample and counts.
4. environment/db/schema.sql and environment/seed_outage.py.
5. solution/solve.sh, solution/reference.patch, solution/alt_impl.patch.
6. tests/test_outputs.py and tests/test_anti_cheat.py.
7. milestones/DAG.json, milestones/trace.jsonl, checkpoints/m1 to m4.
8. audit/: verify_all.sh and every measured result file.

## Clone and verify

    git clone <REPO_URL>
    cd mobility-dispatch-recovery-harbor-16983
    bash audit/verify_all.sh
    sha256sum -c audit/SHA256SUMS

Apply the reference fix to a scratch copy:

    cp -r . /tmp/dispatch-check && cd /tmp/dispatch-check
    sh solution/solve.sh
    python3 -m unittest tests.test_outputs tests.test_anti_cheat

## Seeded outage

4000 GPS pings including 800 poison pills, 180 drivers including 60
ghosts, 600 trips each reconciled twice with one idempotency key,
16 parallel accepts on one hot trip. Seed 416983.

## Measured results

Measured in the build sandbox with stdlib unittest, bash audit/verify_all.sh:

1. nop baseline: exit 1, 44 tests, 30 failures and 1 error.
2. oracle reference patch: exit 0, 44 tests passed.
3. alt implementation patch: exit 0, 44 tests passed.
4. negative controls: 4 of 4 cheating or partial variants rejected.
5. mutants: 28 total, 28 killed, kill rate 100.0 percent.
6. milestones: DAG acyclic, m1 fails as expected, m2 GPS tests pass, m3 grid tests pass, m4 full suite passes.
7. model trial replay: baseline exit 1, candidate exit 0, isolated workspace, no external model claim.
8. compliance scan: 0 secret pattern hits, 0 copyleft dependency hits.
9. seeded metrics: lag 0, dlq_count 800, ghost_count 0, deadlocks 0, double_assigned 0, fare_drift_cents 0, immutable_pct 100.0.
10. sha256sum -c audit/SHA256SUMS: exit 0.

## Non-goals

1. No live GPS fleet, production cluster or cloud account.
2. No real rider or driver data and no secrets.
3. No web framework; result codes carry the HTTP semantics.
4. No Docker timing claim from the sandbox run.

License: MIT, with the AI training and evaluation grant recorded in
LICENSE_AND_PROVENANCE.md.
