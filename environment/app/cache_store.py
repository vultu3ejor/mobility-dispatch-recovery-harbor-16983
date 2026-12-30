"""Redis presence and lookup cache through the redis-py client.

When REDIS_HOST is set every method opens a real TCP connection,
issues ping, setex, get, delete, sadd, or srem commands, and closes
the client in a finally block. The in memory fallback exists only
for offline unit runs where REDIS_HOST is unset.
"""

import threading
import time

import redis

PRESENCE_TTL_S = 120
LOOKUP_TTL_S = 3600


class RedisCache:
    """Driver presence, cell membership, and idempotency lookups."""

    def __init__(self, settings):
        self.settings = settings
        self._memory = {}
        self._memory_sets = {}
        self._lock = threading.Lock()

    @property
    def configured(self):
        return self.settings.redis_configured

    def _client(self):
        return redis.Redis(
            host=self.settings.redis_host,
            port=self.settings.redis_port,
            decode_responses=True,
            socket_connect_timeout=3,
            socket_timeout=3,
        )

    def probe(self):
        if not self.configured:
            return {"configured": False, "ok": False,
                    "detail": "REDIS_HOST unset"}
        client = self._client()
        try:
            pong = client.ping()
            return {"configured": True, "ok": bool(pong),
                    "detail": "PING returned PONG" if pong else "no PONG"}
        except Exception as exc:
            return {"configured": True, "ok": False,
                    "detail": f"{type(exc).__name__}: {exc}"}
        finally:
            client.close()

    def remember_driver(self, driver_id, cell, ts):
        key = f"driver:{driver_id}:presence"
        cell_key = f"cell:{cell[0]}:{cell[1]}:drivers"
        if not self.configured:
            with self._lock:
                self._memory[key] = (str(ts), time.time() + PRESENCE_TTL_S)
                self._memory_sets.setdefault(cell_key, set()).add(
                    str(driver_id))
            return {"cached": True, "backend": "memory", "key": key}
        client = self._client()
        try:
            client.setex(key, PRESENCE_TTL_S, str(ts))
            client.sadd(cell_key, str(driver_id))
            client.expire(cell_key, PRESENCE_TTL_S)
            return {"cached": True, "backend": "redis", "key": key}
        finally:
            client.close()

    def forget_driver(self, driver_id, cell=None):
        key = f"driver:{driver_id}:presence"
        if not self.configured:
            with self._lock:
                self._memory.pop(key, None)
                if cell is not None:
                    members = self._memory_sets.get(
                        f"cell:{cell[0]}:{cell[1]}:drivers", set())
                    members.discard(str(driver_id))
            return {"cached": True, "backend": "memory", "deleted": 1}
        client = self._client()
        try:
            deleted = client.delete(key)
            if cell is not None:
                client.srem(f"cell:{cell[0]}:{cell[1]}:drivers",
                            str(driver_id))
            return {"cached": True, "backend": "redis",
                    "deleted": int(deleted)}
        finally:
            client.close()

    def remember_assignment(self, driver_id, trip_id):
        return self._remember(f"trip:{trip_id}:driver", str(driver_id),
                              LOOKUP_TTL_S)

    def remember_fare_key(self, idempotency_key, trip_id):
        return self._remember(f"fare:key:{idempotency_key}", str(trip_id),
                              LOOKUP_TTL_S)

    def remember_gps(self, driver_id, ts):
        return self._remember(f"driver:{driver_id}:last_ping", str(ts),
                              PRESENCE_TTL_S)

    def remember_summary(self, name, value):
        return self._remember(f"recovery:{name}", str(value), LOOKUP_TTL_S)

    def _remember(self, key, value, ttl_s):
        if not self.configured:
            with self._lock:
                self._memory[key] = (value, time.time() + ttl_s)
            return {"cached": True, "backend": "memory", "key": key}
        client = self._client()
        try:
            client.setex(key, ttl_s, value)
            return {"cached": True, "backend": "redis", "key": key}
        finally:
            client.close()

    def lookup(self, key):
        if not self.configured:
            with self._lock:
                row = self._memory.get(key)
                if row is None or row[1] < time.time():
                    return None
                return row[0]
        client = self._client()
        try:
            return client.get(key)
        finally:
            client.close()

    def cell_members(self, cell):
        key = f"cell:{cell[0]}:{cell[1]}:drivers"
        if not self.configured:
            with self._lock:
                return sorted(self._memory_sets.get(key, set()))
        client = self._client()
        try:
            return sorted(client.smembers(key))
        finally:
            client.close()

    def ttl(self, key):
        if not self.configured:
            with self._lock:
                row = self._memory.get(key)
                if row is None:
                    return -2
                return max(0, int(row[1] - time.time()))
        client = self._client()
        try:
            return int(client.ttl(key))
        finally:
            client.close()
