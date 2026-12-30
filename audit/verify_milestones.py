import json
import pathlib
import shutil
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _common import ROOT, apply_patch, fresh_copy, run_tests

PLAN = [
    ("m1", None, "tests.test_outputs", False),
    ("m2", "checkpoints/m2/cumulative.patch",
     "tests.test_outputs.TestGps", True),
    ("m3", "checkpoints/m3/cumulative.patch",
     "tests.test_outputs.TestGrid", True),
    ("m4", "checkpoints/m4/cumulative.patch", "tests.test_outputs", True),
]


def dag_ok():
    dag = json.loads((ROOT / "milestones" / "DAG.json").read_text(
        encoding="utf-8"))
    nodes = {n["id"]: n.get("depends_on", []) for n in dag["milestones"]}
    seen = set()

    def visit(node, stack):
        if node in stack:
            return False
        if node in seen:
            return True
        for dep in nodes.get(node, []):
            if dep not in nodes or not visit(dep, stack | {node}):
                return False
        seen.add(node)
        return True

    return all(visit(n, set()) for n in nodes) and len(nodes) == 4


def main():
    entries = []
    for mid, patch, target, expect_pass in PLAN:
        tmp, work = fresh_copy()
        try:
            patch_ok = True
            if patch:
                patch_ok = apply_patch(work, patch).returncode == 0
            proc = run_tests(work, (target,))
            passed = proc.returncode == 0
            ok = patch_ok and passed == expect_pass
            entries.append({"milestone": mid, "patch": patch,
                            "patch_applied": patch_ok, "target": target,
                            "expected_pass": expect_pass,
                            "actual_pass": passed, "ok": ok})
            print(f"{mid}: patch_applied={patch_ok} pass={passed} "
                  f"expected_pass={expect_pass} ok={ok}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    scripts_ok = True
    for mid, _patch, _target, _expect in PLAN:
        script = ROOT / "checkpoints" / mid / "verify.sh"
        text = script.read_text(encoding="utf-8") if script.is_file() else ""
        scripts_ok = scripts_ok and bool(text) and "|" not in text
        scripts_ok = scripts_ok and "PYTHONDONTWRITEBYTECODE=1" in text
        scripts_ok = scripts_ok and "python3 -B" in text
    report = {"dag_acyclic": dag_ok(), "milestones": entries,
              "checkpoint_scripts_ok": scripts_ok,
              "all_ok": dag_ok() and scripts_ok
              and all(e["ok"] for e in entries)}
    (ROOT / "audit" / "milestones_report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"dag_acyclic={report['dag_acyclic']} "
          f"checkpoint_scripts_ok={scripts_ok} "
          f"all_ok={report['all_ok']}")
    return 0 if report["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
