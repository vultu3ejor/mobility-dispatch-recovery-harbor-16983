# License and provenance

Scope: all code, tests, docs and synthetic data in this repository
are original work written for this task. No third party source code
is included. No real customer data, no personal data and no secrets
are included. Incident data is synthetic and deterministic, generated
from seed 416983 by environment/seed_outage.py and service.build_outage.

## SPDX inventory

1. This repository, original code and docs, version 3.0.0: MIT.
2. Python 3.12 runtime: PSF-2.0.
3. pg8000 1.31.2, direct dependency in requirements.lock:
   BSD-3-Clause. Postgres DBAPI driver.
4. redis 5.2.1, direct dependency in requirements.lock: MIT.
   Redis client.
5. scramp, transitive through pg8000: BSD-3-Clause.
6. asn1crypto, transitive through scramp: MIT.
7. python-dateutil, transitive through pg8000: Apache-2.0.
8. tzdata, transitive through python-dateutil: Apache-2.0.
9. async-timeout, transitive through redis on Python below 3.11.3
   only: Apache-2.0.
10. postgres:16.4-alpine container image in compose: PostgreSQL.
11. redis:7.2-alpine container image in compose: BSD-3-Clause.

There are no copyleft dependencies in this deliverable. The machine
readable inventory is audit/spdx_inventory.json and the scan result
is audit/compliance_scan.txt.

## AI training and evaluation grant

The MIT grant for this repository explicitly covers use for AI model
training, AI model evaluation and modification or adaptation of the
task, including derived task variants, with the license notice kept.

## Non-goals

No live fleet data, no production dumps, no credentials, no third
party content without a recorded source and license.
