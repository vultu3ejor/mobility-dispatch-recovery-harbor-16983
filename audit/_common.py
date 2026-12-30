import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")


def fresh_copy():
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="harbor16983-"))
    work = tmp / "repo"
    shutil.copytree(ROOT, work, ignore=shutil.ignore_patterns(
        ".git", "__pycache__", "*.pyc"))
    return tmp, work


def apply_patch(work, patch_rel):
    proc = subprocess.run(["git", "apply", patch_rel], cwd=work,
                          capture_output=True, text=True, env=ENV)
    if proc.returncode != 0:
        proc = subprocess.run(["patch", "-p1", "-i", patch_rel], cwd=work,
                              capture_output=True, text=True, env=ENV)
    return proc


def run_tests(work, targets=("tests.test_outputs", "tests.test_anti_cheat",
                      "tests.test_live_integration")):
    env = dict(ENV, HARBOR_APP_DIR=str(work / "environment" / "app"))
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", *targets],
        cwd=work, capture_output=True, text=True, env=env, timeout=120)
    return proc
