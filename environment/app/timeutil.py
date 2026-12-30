"""Small time helpers shared by intake, grid, and reporting code.

All timestamps in this service are epoch seconds. Helpers here only
measure ages and bucket timestamps. Policy thresholds live with the
module that owns the policy.
"""

from datetime import datetime, timezone

SECONDS_PER_MINUTE = 60
SECONDS_PER_HOUR = 3600
SECONDS_PER_DAY = 86400


def age_seconds(now, then):
    """Signed age of a timestamp. Future stamps give a negative age."""
    return now - then


def is_older_than(now, then, threshold_s):
    return age_seconds(now, then) > threshold_s


def is_newer_than(now, then, skew_s):
    return age_seconds(then, now) > skew_s


def bucket_start(ts, bucket_s):
    """Start of the fixed size bucket that contains ts."""
    if bucket_s <= 0:
        raise ValueError("bucket_s must be positive")
    return int(ts // bucket_s) * bucket_s


def bucket_counts(timestamps, bucket_s):
    """Count timestamps per bucket, keyed by bucket start."""
    counts = {}
    for ts in timestamps:
        key = bucket_start(ts, bucket_s)
        counts[key] = counts.get(key, 0) + 1
    return dict(sorted(counts.items()))


def window_slice(timestamps, start, end):
    """Timestamps inside the half open window [start, end)."""
    return [ts for ts in timestamps if start <= ts < end]


def format_ts(ts):
    """Render epoch seconds as an ISO 8601 UTC string."""
    moment = datetime.fromtimestamp(ts, tz=timezone.utc)
    return moment.replace(microsecond=0).isoformat()


def parse_ts(text):
    """Parse an ISO 8601 string or a plain epoch number to epoch seconds."""
    if isinstance(text, (int, float)):
        return int(text)
    cleaned = str(text).strip()
    try:
        return int(float(cleaned))
    except ValueError:
        pass
    moment = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return int(moment.timestamp())


def freshness_report(now, timestamps, threshold_s):
    """Summarize how many stamps fall inside a freshness threshold."""
    ages = [age_seconds(now, ts) for ts in timestamps]
    fresh = sum(1 for age in ages if age <= threshold_s)
    return {
        "total": len(ages),
        "fresh": fresh,
        "stale": len(ages) - fresh,
        "oldest_age_s": max(ages) if ages else None,
        "newest_age_s": min(ages) if ages else None,
    }


def clamp_timestamp(ts, floor, ceiling):
    if ts < floor:
        return floor
    if ts > ceiling:
        return ceiling
    return ts
