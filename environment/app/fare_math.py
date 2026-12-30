"""Fare quote arithmetic in integer cents.

Quotes are estimates for riders. Settled amounts belong to the fare
reconciler journal. Keeping quote math separate keeps both sides
auditable and keeps money in integers end to end.
"""

BASE_FARE_CENTS = 600
PER_KM_CENTS = 185
PER_MINUTE_CENTS = 42
MINIMUM_FARE_CENTS = 800
BOOKING_FEE_CENTS = 90


def quote_cents(distance_km, duration_minutes, surge=1.0):
    """Itemized quote for a trip estimate."""
    distance_part = int(round(max(0.0, distance_km) * PER_KM_CENTS))
    time_part = int(round(max(0.0, duration_minutes) * PER_MINUTE_CENTS))
    subtotal = BASE_FARE_CENTS + distance_part + time_part
    surged = int(round(subtotal * surge))
    total = max(MINIMUM_FARE_CENTS, surged) + BOOKING_FEE_CENTS
    return {
        "base_cents": BASE_FARE_CENTS,
        "distance_cents": distance_part,
        "time_cents": time_part,
        "subtotal_cents": subtotal,
        "surge_multiplier": surge,
        "booking_fee_cents": BOOKING_FEE_CENTS,
        "total_cents": total,
    }


def split_cents(total_cents, shares):
    """Split an amount across shares with the remainder up front."""
    if shares <= 0:
        raise ValueError("shares must be positive")
    base = total_cents // shares
    remainder = total_cents - base * shares
    parts = [base + 1 if index < remainder else base
             for index in range(shares)]
    return parts


def format_cents(cents):
    sign = "-" if cents < 0 else ""
    absolute = abs(int(cents))
    return f"{sign}{absolute // 100}.{absolute % 100:02d}"


def parse_cents(text):
    """Parse a decimal amount string into integer cents."""
    cleaned = str(text).strip()
    negative = cleaned.startswith("-")
    cleaned = cleaned.lstrip("-+")
    whole, dot, fraction = cleaned.partition(".")
    fraction = (fraction + "00")[:2] if dot else "00"
    value = int(whole or "0") * 100 + int(fraction or "0")
    return -value if negative else value


def platform_fee_cents(total_cents, rate_bps=1800):
    """Platform share of a settled fare, in basis points."""
    return int(round(total_cents * rate_bps / 10000.0))


def driver_payout_cents(total_cents, rate_bps=1800):
    return total_cents - platform_fee_cents(total_cents, rate_bps)


def average_fare_cents(amounts):
    if not amounts:
        return 0
    return int(round(sum(amounts) / len(amounts)))
