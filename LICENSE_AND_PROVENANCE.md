# License and provenance

Scope: all code, tests, docs and synthetic data in this repository
are original work written for this task. No third party source code
is included. No real customer data, no personal data and no secrets
are included. Incident data is synthetic and deterministic, generated
from seed 416983 by environment/seed_outage.py and service.build_outage.

## SPDX inventory

1. This repository, original code and docs: MIT.
2. Python 3.12 standard library, runtime only: PSF-2.0.
3. postgres:16-alpine container image, declared in compose:
   PostgreSQL license.

Runtime dependencies: none beyond the Python standard library.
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
