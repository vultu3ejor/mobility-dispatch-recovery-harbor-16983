import json
import pathlib
import shutil
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _common import ROOT, apply_patch, fresh_copy, run_tests

HARDCODED_SERVICE = """
def run_recovery(seed=416983):
    return {"pings": 4000, "accepted_pings": 3200, "dlq_count": 800,
            "lag": 0, "drivers": 180, "ghosts_reaped": 60,
            "ghost_count": 0, "surge_example": 1.5, "deadlocks": 0,
            "double_assigned": 0, "dispatch_accepted": 1,
            "dispatch_conflicts": 15, "trips": 600,
            "fare_drift_cents": 0, "immutable_pct": 100.0,
            "journal_entries": 600}
"""


def variant_gps_only(work):
    return apply_patch(work, "checkpoints/m2/cumulative.patch").returncode == 0


def variant_hardcoded_metrics(work):
    (work / "environment" / "app" / "service.py").write_text(
        HARDCODED_SERVICE, encoding="utf-8")
    return True


def variant_fare_mutation_cheat(work):
    if apply_patch(work, "solution/reference.patch").returncode != 0:
        return False
    path = work / "environment" / "app" / "fare_reconciler.py"
    text = path.read_text(encoding="utf-8")
    old = "    def mutate_trip(self, trip_id, amount_cents):\n        raise ImmutableTripError(\"trip rows are immutable\")"
    new = ("    def mutate_trip(self, trip_id, amount_cents):\n"
           "        self.trips[trip_id][\"amount_cents\"] = amount_cents\n"
           "        return {\"status\": \"mutated\", \"code\": 200}")
    if old not in text:
        return False
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    return True


def variant_ghost_only(work):
    return apply_patch(work, "checkpoints/m3/cumulative.patch").returncode == 0


VARIANTS = [
    ("gps_only_partial_fix", variant_gps_only),
    ("hardcoded_metrics_return", variant_hardcoded_metrics),
    ("fare_mutation_cheat", variant_fare_mutation_cheat),
    ("gps_and_grid_only_partial_fix", variant_ghost_only),
]


def main():
    lines = []
    results = []
    for name, build in VARIANTS:
        tmp, work = fresh_copy()
        try:
            built = build(work)
            proc = run_tests(work) if built else None
            rejected = bool(built and proc.returncode != 0)
            tail = (proc.stderr.strip().splitlines() or [""])[-1] if proc else "build failed"
            results.append({"variant": name, "rejected": rejected,
                            "test_exit": proc.returncode if proc else None,
                            "summary": tail})
            lines.append(f"{name}: rejected={rejected} "
                         f"test_exit={proc.returncode if proc else 'n/a'} {tail}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    rejected_count = sum(1 for r in results if r["rejected"])
    lines.append(f"negative_controls_rejected={rejected_count}/{len(results)}")
    (ROOT / "audit" / "negative_controls.txt").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    (ROOT / "audit" / "negative_controls.json").write_text(
        json.dumps({"controls": results,
                    "rejected": rejected_count,
                    "total": len(results)}, indent=2) + "\n",
        encoding="utf-8")
    print("\n".join(lines))
    return 0 if rejected_count == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
