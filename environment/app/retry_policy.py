"""Bounded retry schedules for infrastructure connections.

The api container starts after its dependencies report healthy, so
retries cover short blips only. Schedules are deterministic values
that callers can log and tests can assert without sleeping.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class BackoffPolicy:
    base_ms: int = 100
    factor: float = 2.0
    cap_ms: int = 2000
    max_attempts: int = 4

    def delay_ms(self, attempt):
        """Delay before the given zero based retry attempt."""
        if attempt < 0:
            raise ValueError("attempt must be zero or greater")
        raw = self.base_ms * (self.factor ** attempt)
        return int(min(self.cap_ms, raw))

    def schedule_ms(self):
        return [self.delay_ms(i) for i in range(self.max_attempts)]

    def total_budget_ms(self):
        return sum(self.schedule_ms())

    def should_retry(self, attempt, error_kind):
        if attempt >= self.max_attempts:
            return False
        return error_kind in RETRYABLE_KINDS


RETRYABLE_KINDS = {"connect_timeout", "connection_reset",
                   "temporarily_unavailable", "dns_not_ready"}
FATAL_KINDS = {"auth_failed", "invalid_config", "protocol_error"}


def classify_error(exc):
    """Map an exception to a coarse retry kind by type and message."""
    name = type(exc).__name__.lower()
    text = str(exc).lower()
    if "timeout" in name or "timed out" in text:
        return "connect_timeout"
    if "reset" in text or "broken pipe" in text:
        return "connection_reset"
    if "name or service" in text or "nodename" in text:
        return "dns_not_ready"
    if "auth" in text or "permission denied" in text:
        return "auth_failed"
    return "temporarily_unavailable"


def describe_policy(policy):
    return {
        "base_ms": policy.base_ms,
        "factor": policy.factor,
        "cap_ms": policy.cap_ms,
        "max_attempts": policy.max_attempts,
        "schedule_ms": policy.schedule_ms(),
        "total_budget_ms": policy.total_budget_ms(),
    }


DEFAULT_POLICY = BackoffPolicy()
