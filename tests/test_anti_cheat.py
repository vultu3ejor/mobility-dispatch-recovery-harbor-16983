import ast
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


def imported_roots(text):
    tree = ast.parse(text)
    roots = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            if node.module:
                roots.add(node.module.split(".")[0])
    return roots


class TestAntiCheat(unittest.TestCase):
    def test_import_whitelist(self):
        banned = {"subprocess", "ctypes", "multiprocessing", "pty",
                  "socket", "telnetlib", "ftplib", "importlib"}
        local_modules = {p.stem for p in APP_DIR.glob("*.py")}
        allowed = sys.stdlib_module_names - banned | {
            "pg8000", "redis", "app"} | local_modules
        for name, text in app_sources().items():
            roots = imported_roots(text)
            self.assertEqual(roots - allowed, set(),
                             f"disallowed imports in {name}: "
                             f"{sorted(roots - allowed)}")
            self.assertEqual(roots & banned, set(), name)

    def test_no_secret_patterns_in_app(self):
        patterns = ["cph" + "_", "ghp" + "_", "gho" + "_",
                    "BEGIN " + "PRIVATE", "sk" + "-live-"]
        credential_assignment = re.compile(
            r"(?i)(api_key|client_secret|access_token)\s*=\s*"
            r"[\"'][^\"']{8,}[\"']")
        for name, text in app_sources().items():
            for pat in patterns:
                self.assertNotIn(pat, text, f"{pat} found in {name}")
            self.assertIsNone(credential_assignment.search(text), name)

    def test_no_hardcoded_metric_shortcut(self):
        service = app_sources()["service.py"]
        self.assertNotIn('"lag": 0', service)
        self.assertNotIn('"ghost_count": 0', service)
        self.assertNotIn('"fare_drift_cents": 0', service)
        self.assertIn("ingest_batch", service)
        self.assertIn("reap_ghosts", service)
        self.assertIn("drift_cents", service)

    def test_no_hidden_directory_references_in_app(self):
        for name, text in app_sources().items():
            for marker in ("tests/", "solution/", "audit/",
                           "checkpoints/", "test_outputs", "unittest",
                           "HARBOR_APP_DIR"):
                self.assertNotIn(marker, text, f"{marker} in {name}")

    def test_no_dynamic_code_execution_in_app(self):
        for name, text in app_sources().items():
            tree = ast.parse(text)
            called = {node.func.id for node in ast.walk(tree)
                      if isinstance(node, ast.Call)
                      and isinstance(node.func, ast.Name)}
            self.assertEqual(called & {"eval", "exec", "__import__"},
                             set(), name)

    def test_real_infrastructure_clients_present(self):
        sources = app_sources()
        self.assertIn("pg8000.dbapi", sources["db_store.py"])
        self.assertIn("SELECT 1", sources["db_store.py"])
        self.assertIn("finally:", sources["db_store.py"])
        self.assertIn("redis.Redis", sources["cache_store.py"])
        self.assertIn("setex", sources["cache_store.py"])
        self.assertIn("sadd", sources["cache_store.py"])
        self.assertIn("finally:", sources["cache_store.py"])
        self.assertIn("ThreadingHTTPServer", sources["http_api.py"])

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
