"""Runtime settings for the dispatch recovery service.

Settings come from environment variables so the same image runs in a
plain unit test process, in the api container, and in the verify
container. Database and cache endpoints stay unset for offline runs.
When PGHOST or REDIS_HOST is present the matching store talks to the
real server named by the environment.
"""

import json
import os
import pathlib
from dataclasses import dataclass, field

DEFAULT_SEED = 416983
DEFAULT_NOW = 1700000000
SCENARIO_DEFAULTS = {
    "seed": DEFAULT_SEED,
    "now": DEFAULT_NOW,
    "ping_count": 4000,
    "driver_count": 180,
    "ghost_count": 60,
    "trip_count": 600,
    "parallel_requests": 16,
    "demand_example": 40,
    "base_lat": 31.20,
    "base_lon": 121.45,
    "span_degrees": 0.10,
}


def _int_env(env, name, fallback):
    raw = env.get(name)
    if raw is None or str(raw).strip() == "":
        return fallback
    try:
        return int(str(raw).strip())
    except ValueError:
        return fallback


def _text_env(env, name, fallback=""):
    raw = env.get(name)
    if raw is None:
        return fallback
    return str(raw).strip()


@dataclass(frozen=True)
class Settings:
    """Connection and scenario settings resolved once at startup."""

    pg_host: str = ""
    pg_port: int = 5432
    pg_database: str = "dispatch"
    pg_user: str = "dispatch"
    pg_secret: str = field(default="", repr=False)
    redis_host: str = ""
    redis_port: int = 6379
    api_host: str = "0.0.0.0"
    api_port: int = 8080
    require_live_infra: bool = False
    scenario: dict = field(default_factory=lambda: dict(SCENARIO_DEFAULTS))

    @property
    def pg_configured(self):
        return bool(self.pg_host)

    @property
    def redis_configured(self):
        return bool(self.redis_host)

    @property
    def live_infra_expected(self):
        return self.require_live_infra or self.pg_configured

    def public_summary(self):
        """Settings view that is safe to log or return from /health."""
        return {
            "pg_configured": self.pg_configured,
            "pg_host": self.pg_host or None,
            "pg_port": self.pg_port,
            "pg_database": self.pg_database,
            "redis_configured": self.redis_configured,
            "redis_host": self.redis_host or None,
            "redis_port": self.redis_port,
            "api_port": self.api_port,
            "require_live_infra": self.require_live_infra,
        }


def scenario_path():
    """Locate fixtures/scenario.json relative to this source tree."""
    here = pathlib.Path(__file__).resolve()
    candidates = [
        here.parent.parent.parent / "fixtures" / "scenario.json",
        here.parent / "fixtures" / "scenario.json",
        pathlib.Path.cwd() / "fixtures" / "scenario.json",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def load_scenario(path=None):
    """Merge the fixture scenario over the built in defaults.

    A missing fixture is normal in scratch copies that carry only the
    application tree, so defaults apply without an error. Unknown keys
    in the fixture are kept out of the merged result.
    """
    merged = dict(SCENARIO_DEFAULTS)
    target = pathlib.Path(path) if path else scenario_path()
    if target is None or not target.is_file():
        return merged
    try:
        loaded = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return merged
    if isinstance(loaded, dict):
        for key in SCENARIO_DEFAULTS:
            if key in loaded:
                merged[key] = loaded[key]
    return merged


def settings_from_env(env=None, scenario=None):
    """Build Settings from a mapping, defaulting to os.environ."""
    source = os.environ if env is None else env
    return Settings(
        pg_host=_text_env(source, "PGHOST"),
        pg_port=_int_env(source, "PGPORT", 5432),
        pg_database=_text_env(source, "PGDATABASE", "dispatch") or "dispatch",
        pg_user=_text_env(source, "PGUSER", "dispatch") or "dispatch",
        pg_secret=_text_env(source, "PGPASSWORD"),
        redis_host=_text_env(source, "REDIS_HOST"),
        redis_port=_int_env(source, "REDIS_PORT", 6379),
        api_host=_text_env(source, "API_HOST", "0.0.0.0") or "0.0.0.0",
        api_port=_int_env(source, "API_PORT",
                          _int_env(source, "PORT", 8080)),
        require_live_infra=_text_env(source, "REQUIRE_LIVE_INFRA") == "1",
        scenario=dict(scenario) if scenario else load_scenario(),
    )


def describe_settings(settings):
    summary = settings.public_summary()
    summary["seed"] = settings.scenario.get("seed", DEFAULT_SEED)
    summary["scenario_keys"] = sorted(settings.scenario.keys())
    return summary
