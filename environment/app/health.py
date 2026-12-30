"""Health aggregation for the api container and its probes.

A configured dependency that fails its probe makes the service
unhealthy. An unconfigured dependency is reported plainly and does
not block offline runs. Postgres is probed with SELECT 1 and Redis
with PING, through the store modules that own those connections.
"""

from retry_policy import DEFAULT_POLICY, classify_error, describe_policy


def probe_infra(settings, db_store, cache_store):
    """Probe both stores and fold the result into one verdict."""
    try:
        pg = db_store.probe()
    except Exception as exc:
        pg = {"configured": settings.pg_configured, "ok": False,
              "detail": f"{classify_error(exc)}: {exc}"}
    try:
        cache = cache_store.probe()
    except Exception as exc:
        cache = {"configured": settings.redis_configured, "ok": False,
                 "detail": f"{classify_error(exc)}: {exc}"}
    configured = [row for row in (pg, cache) if row["configured"]]
    ok = all(row["ok"] for row in configured)
    if settings.require_live_infra and len(configured) < 2:
        ok = False
    return {
        "ok": ok,
        "postgres": pg,
        "redis": cache,
        "retry_policy": describe_policy(DEFAULT_POLICY),
    }


def health_payload(app_state, infra):
    """Body for GET /health. Status mirrors the infra verdict."""
    return {
        "status": "ok" if infra["ok"] else "degraded",
        "lag": app_state["lag"],
        "dlq_count": app_state["dlq_count"],
        "ghost_count": app_state["ghost_count"],
        "drivers": app_state["drivers"],
        "journal_entries": app_state["journal_entries"],
        "postgres": infra["postgres"],
        "redis": infra["redis"],
    }


def health_status_code(infra):
    return 200 if infra["ok"] else 503
