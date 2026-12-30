"""Process entry point for the dispatch recovery service.

Modes:
  python3 main.py            print the seeded recovery metrics
  python3 main.py --serve    serve HTTP on API_HOST and API_PORT
  python3 main.py --health   print one health payload and exit

The entry point imports every business module, assembles the
application through service.build_application, and injects that
application into the HTTP server. Serving therefore runs the same
code path as a recovery run.
"""

import argparse
import sys

import assignment_store
import cache_store
import config
import db_store
import dispatch_api
import event_log
import fare_math
import fare_reconciler
import geo_math
import gps_ingestor
import health
import http_api
import metrics
import retry_policy
import serialization
import service
import spatial_grid
import timeutil
import validation
from config import describe_settings, settings_from_env
from health import probe_infra
from http_api import serve
from serialization import canonical_json
from service import build_application, module_inventory, run_recovery

WIRED_MODULES = (
    assignment_store, cache_store, config, db_store, dispatch_api,
    event_log, fare_math, fare_reconciler, geo_math, gps_ingestor,
    health, http_api, metrics, retry_policy, serialization, service,
    spatial_grid, timeutil, validation,
)


def wired_module_names():
    return [module.__name__ for module in WIRED_MODULES]


def main(argv=None):
    parser = argparse.ArgumentParser(prog="main")
    parser.add_argument("--serve", action="store_true",
                        help="serve HTTP instead of printing metrics")
    parser.add_argument("--health", action="store_true",
                        help="print one health payload and exit")
    parser.add_argument("--seed", type=int, default=416983)
    args = parser.parse_args(argv)
    settings = settings_from_env()
    if args.health:
        app = build_application(settings=settings)
        infra = probe_infra(settings, app.db, app.cache)
        code, payload = app.handle("GET", "/health")
        payload["infra_ok"] = infra["ok"]
        payload["modules"] = wired_module_names()
        payload["inventory"] = module_inventory()
        payload["settings"] = describe_settings(settings)
        print(canonical_json(payload))
        return 0 if code == 200 else 1
    if args.serve:
        app = build_application(settings=settings)
        print(f"listening on {settings.api_host}:{settings.api_port}",
              flush=True)
        serve(port=settings.api_port, host=settings.api_host, app=app)
        return 0
    result = run_recovery(seed=args.seed)
    result["modules"] = wired_module_names()
    print(canonical_json(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
