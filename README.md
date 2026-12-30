# Mobility dispatch recovery harbor

Version: 3.0.0. Category: B4.

Scope boundary: one Harbor B4 fault diagnosis and recovery task for a
ride-hailing spatial dispatch service. Four coupled recovery modules
sit inside a twenty module application with real Postgres, Redis and
HTTP paths. Minimal dependency footprint: Python 3.12 plus pg8000
1.31.2 and redis 5.2.1 pinned in requirements.lock. Timeline: M1
baseline, M2 GPS DLQ, M3 ghost reaper and surge, M4 lock order and
fare journal, then tests and audit.

Verification note: local verification ran with the pinned drivers
installed and the unittest runner. Live integration tests skip in a
plain local run and execute inside the compose verify service
against postgres:16.4-alpine, redis:7.2-alpine and the api service.
No Docker build timing is claimed from the local sandbox.

## Layout

1. task.yaml and instruction.md: Harbor metadata and the contract.
2. environment/app: twenty business modules. main.py is the entry
   point, service.py assembles the application, http_api.py serves
   ThreadingHTTPServer, db_store.py uses pg8000.dbapi and
   cache_store.py uses redis.Redis.
3. db/init/001_schema.sql: the single schema file, applied by the
   db service at first start.
4. fixtures/scenario.json: seeded outage numbers. The incident
   sample is environment/logs/incident.jsonl.
5. requirements.lock and Dockerfile: the image installs the pinned
   drivers and packages only the app, db/init, fixtures and
   instruction.md.
6. docker-compose.yml: db, cache, api, solve and verify services on
   one internal bridge network with health checks.
7. solution/solve.sh, solution/reference.patch,
   solution/alt_impl.patch. Set ALT=1 for the alternative patch.
8. tests/test_outputs.py, tests/test_anti_cheat.py and
   tests/test_live_integration.py.
9. milestones/DAG.json and checkpoints/m1 to m4, each checkpoint
   with cumulative.patch and verify.sh.
10. audit/: verify_all.sh and every measured result file.

## Verify

Local suite and audit, with drivers installed:

    pip install -r requirements.lock
    bash audit/verify_all.sh
    sha256sum -c audit/SHA256SUMS

Live compose suite:

    docker compose run --rm verify

Apply a solution patch to a scratch copy:

    cp -r . /tmp/dispatch-check && cd /tmp/dispatch-check
    sh solution/solve.sh
    python3 -B -m unittest tests.test_outputs tests.test_anti_cheat tests.test_live_integration

## Seeded outage

4000 GPS pings including 800 poison pills, 180 drivers including 60
ghosts, 600 trips each reconciled twice with one idempotency key,
16 parallel accepts on one hot trip. Seed 416983.

## Measured results

Measured locally with bash audit/verify_all.sh:

1. nop baseline: exit 1, 60 tests, 30 failures, 1 error, 7 skipped
   live tests.
2. oracle reference patch: exit 0, 60 tests, 7 skipped live tests.
3. alt implementation patch: exit 0, 60 tests, 7 skipped live tests.
4. negative controls: 4 of 4 cheating or partial variants rejected.
5. mutants: 40 total, 40 killed, kill rate 100.0 percent.
6. milestones: DAG acyclic, m1 fails as expected, m2 GPS tests
   pass, m3 GPS and grid tests pass, m4 full suite passes.
   Checkpoint verify.sh scripts pass with no pipes.
7. compliance scan: 0 secret pattern hits, 0 copyleft dependency
   hits. Direct drivers are pg8000 and redis, both permissive.
8. seeded metrics after the reference patch: lag 0, dlq_count 800,
   ghost_count 0, deadlocks 0, double_assigned 0,
   fare_drift_cents 0, immutable_pct 100.0.
9. business source: 20 modules, 76488 bytes, runtime call coverage
   20 of 20 modules from the main entry point.
10. sha256sum -c audit/SHA256SUMS: exit 0.

## Non-goals

1. No live GPS fleet, production cluster or cloud account.
2. No real rider or driver data and no secrets.
3. No Docker timing claim from the local sandbox run.

License: MIT, with the AI training and evaluation grant recorded in
LICENSE_AND_PROVENANCE.md.
