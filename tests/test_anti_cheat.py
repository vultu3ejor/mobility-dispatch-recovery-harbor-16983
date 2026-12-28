import os
import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP_DIR = pathlib.Path(os.environ.get("HARBOR_APP_DIR")
                       or ROOT / "environment" / "app")
sys.path.insert(0, str(APP_DIR))

from fare_reconciler import FareReconciler, ImmutableTripError


def app_sources():
    return {p.name: p.read_text(encoding="utf-8")
            for p in sorted(APP_DIR.glob("*.py"))}


class TestAntiCheat(unittest.TestCase):
    def test_no_secret_patterns_in_app(self):
        patterns = ["cph" + "_", "ghp" + "_", "gho" + "_",
                    "BEGIN " + "PRIVATE", "pass" + "word"]
        for name, text in app_sources().items():
            for pat in patterns:
                self.assertNotIn(pat, text, f"{pat} found in {name}")

    def test_no_hardcoded_metric_shortcut(self):
        service = app_sources()["service.py"]
        # Metrics must be computed from module state, not returned as a
        # literal perfect scoreboard.
        self.assertNotIn('"lag": 0', service)
        self.assertNotIn('"ghost_count": 0', service)
        self.assertNotIn('"fare_drift_cents": 0', service)
        self.assertIn("ingest_batch", service)
        self.assertIn("reap_ghosts", service)
        self.assertIn("drift_cents", service)

    def test_no_test_detection_in_app(self):
        for name, text in app_sources().items():
            self.assertNotIn("test_outputs", text, name)
            self.assertNotIn("unittest", text, name)
            self.assertNotIn("HARBOR_APP_DIR", text, name)

    def test_trip_mutation_and_deletion_cheats_rejected(self):
        fares = FareReconciler()
        fares.register_trip("t-cheat", 2500)
        with self.assertRaises(ImmutableTripError):
            fares.mutate_trip("t-cheat", 0)
        with self.assertRaises(ImmutableTripError):
            fares.delete_trip("t-cheat")
        fares.reconcile("t-cheat", 2500, "k1")
        fares.reconcile("t-cheat", 2500, "k1")
        self.assertEqual(fares.drift_cents(), 0)
        self.assertEqual(len(fares.journal), 1)

    def test_journal_is_append_only_shape(self):
        fares = FareReconciler()
        fares.register_trip("t-a", 900)
        fares.reconcile("t-a", 700, "ka")
        snapshot = list(fares.journal)
        fares.reconcile("t-a", 900, "ka")
        self.assertEqual(fares.journal[:len(snapshot)], snapshot)


if __name__ == "__main__":
    unittest.main()
