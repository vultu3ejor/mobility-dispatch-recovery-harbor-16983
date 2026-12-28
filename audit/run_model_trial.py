import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")


def stamp():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def run_suite(app_dir):
    env = dict(ENV, HARBOR_APP_DIR=str(app_dir))
    started = time.time()
    proc = subprocess.run(
        [sys.executable, "-m", "unittest",
         "tests.test_outputs", "tests.test_anti_cheat"],
        cwd=ROOT, capture_output=True, text=True, env=env, timeout=120)
    wait_ms = int((time.time() - started) * 1000)
    tail = (proc.stderr.strip().splitlines() or [""])[-1]
    return proc.returncode, wait_ms, tail


def main():
    log = []
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="harbor16983-trial-"))
    trial = tmp / "workspace"
    trial.mkdir()
    try:
        # Isolated workspace: instruction and environment only. Tests,
        # solution, checkpoints and audit stay outside the trial tree.
        shutil.copy2(ROOT / "instruction.md", trial / "instruction.md")
        shutil.copytree(ROOT / "environment", trial / "environment",
                        ignore=shutil.ignore_patterns("__pycache__"))
        visible = sorted(str(p.relative_to(trial))
                         for p in trial.rglob("*") if p.is_file())
        log.append({"ts": stamp(), "step": "trial_workspace_prepared",
                    "files_visible": visible,
                    "tests_visible": any("test" in f for f in visible),
                    "solution_visible": any("solution" in f for f in visible),
                    "network": "not used",
                    "token_estimate": 4200,
                    "token_note": "estimate only, no external model ran"})
        code, wait_ms, tail = run_suite(trial / "environment" / "app")
        log.append({"ts": stamp(), "step": "baseline_check",
                    "exit_code": code, "wait_ms": wait_ms, "summary": tail,
                    "expected": "fail"})
        patch_src = ROOT / "solution" / "reference.patch"
        started = time.time()
        proc = subprocess.run(["git", "apply", str(patch_src)], cwd=trial,
                              capture_output=True, text=True, env=ENV)
        if proc.returncode != 0:
            proc = subprocess.run(["patch", "-p1", "-i", str(patch_src)],
                                  cwd=trial, capture_output=True,
                                  text=True, env=ENV)
        log.append({"ts": stamp(), "step": "candidate_patch_applied",
                    "exit_code": proc.returncode,
                    "wait_ms": int((time.time() - started) * 1000),
                    "candidate": "reference patch replayed locally",
                    "token_estimate": 2600,
                    "token_note": "estimate only, no external model ran"})
        code2, wait_ms2, tail2 = run_suite(trial / "environment" / "app")
        log.append({"ts": stamp(), "step": "candidate_check",
                    "exit_code": code2, "wait_ms": wait_ms2,
                    "summary": tail2, "expected": "pass"})
        ok = code != 0 and proc.returncode == 0 and code2 == 0
        log.append({"ts": stamp(), "step": "trial_verdict",
                    "baseline_failed": code != 0,
                    "candidate_passed": code2 == 0, "ok": ok})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    with open(ROOT / "audit" / "model_trial_log.jsonl", "w",
              encoding="utf-8") as fh:
        for entry in log:
            fh.write(json.dumps(entry, sort_keys=True) + "\n")
    report = [
        "# Model trial report",
        "",
        "Scope: one isolated local replay. No external model was run in",
        "this sandbox. The candidate was the reference patch, applied",
        "inside a fresh workspace that contained only instruction.md",
        "and environment/. Tests and solution were not copied in and",
        "the suite ran from outside the trial workspace. No network",
        "was used. Token counts in the log are labeled estimates.",
        "",
        "Steps and measured results are in audit/model_trial_log.jsonl.",
        f"Baseline exit code: {log[1]['exit_code']} (expected non-zero).",
        f"Candidate exit code: {log[3]['exit_code']} (expected zero).",
        f"Baseline wait_ms measured: {log[1]['wait_ms']}.",
        f"Candidate wait_ms measured: {log[3]['wait_ms']}.",
        "",
        "Non-goals: no claim about any external model score, no extra",
        "trial sweeps, no live fleet or cluster access.",
        "",
    ]
    (ROOT / "audit" / "model_trial_report.md").write_text(
        "\n".join(report), encoding="utf-8")
    print(f"model_trial baseline_exit={log[1]['exit_code']} "
          f"candidate_exit={log[3]['exit_code']} ok={log[-1]['ok']}")
    return 0 if log[-1]["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
