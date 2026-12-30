#!/usr/bin/env bash
# Local verification. Live tests skip here unless REQUIRE_LIVE_INFRA
# or PGHOST is set. The compose verify service runs the same suite
# against real Postgres, Redis, and the api container.
set -u
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
PY="${PYTHON:-python3}"
fail=0
note() { echo "== $1"; }

note "nop baseline must fail"
"$PY" -B -m unittest tests.test_outputs tests.test_anti_cheat tests.test_live_integration > audit/nop_result.txt 2>&1
nop_code=$?
echo "nop_exit_code=$nop_code" >> audit/nop_result.txt
tail -3 audit/nop_result.txt
if [ "$nop_code" -eq 0 ]; then echo "FAIL nop passed"; fail=1; fi

note "oracle reference patch must pass"
TMP1="$(mktemp -d)"
mkdir -p "$TMP1/repo"
cp -r environment tests solution fixtures "$TMP1/repo/"
(cd "$TMP1/repo" && git apply solution/reference.patch 2>/dev/null || patch -p1 -i solution/reference.patch)
(cd "$TMP1/repo" && HARBOR_APP_DIR="$TMP1/repo/environment/app" "$PY" -B -m unittest tests.test_outputs tests.test_anti_cheat tests.test_live_integration) > audit/oracle_result.txt 2>&1
oracle_code=$?
echo "oracle_exit_code=$oracle_code" >> audit/oracle_result.txt
tail -3 audit/oracle_result.txt
if [ "$oracle_code" -ne 0 ]; then echo "FAIL oracle"; fail=1; fi
rm -rf "$TMP1"

note "alt implementation must pass"
TMP2="$(mktemp -d)"
mkdir -p "$TMP2/repo"
cp -r environment tests solution fixtures "$TMP2/repo/"
(cd "$TMP2/repo" && git apply solution/alt_impl.patch 2>/dev/null || patch -p1 -i solution/alt_impl.patch)
(cd "$TMP2/repo" && HARBOR_APP_DIR="$TMP2/repo/environment/app" "$PY" -B -m unittest tests.test_outputs tests.test_anti_cheat tests.test_live_integration) > audit/alt_impl_result.txt 2>&1
alt_code=$?
echo "alt_impl_exit_code=$alt_code" >> audit/alt_impl_result.txt
tail -3 audit/alt_impl_result.txt
if [ "$alt_code" -ne 0 ]; then echo "FAIL alt_impl"; fail=1; fi
rm -rf "$TMP2"

note "negative controls"
"$PY" -B audit/run_negative_controls.py || fail=1

note "mutants"
"$PY" -B audit/run_mutants.py || fail=1

note "milestones replay"
"$PY" -B audit/verify_milestones.py || fail=1

note "checkpoint scripts"
for checkpoint in m1 m2 m3 m4; do
  PATH="$(dirname "$PY"):$PATH" sh "checkpoints/$checkpoint/verify.sh" > "/tmp/checkpoint_${checkpoint}_16983.txt" 2>&1
  checkpoint_code=$?
  tail -3 "/tmp/checkpoint_${checkpoint}_16983.txt"
  if [ "$checkpoint_code" -ne 0 ]; then echo "FAIL checkpoint $checkpoint"; fail=1; fi
done

note "compliance and SPDX scan"
"$PY" -B audit/compliance_scan.py || fail=1

note "repro hashes"
{
  sha256sum environment/logs/incident.jsonl db/init/001_schema.sql \
    environment/seed_outage.py environment/app/service.py \
    requirements.lock fixtures/scenario.json
} > audit/repro_hashes.txt
cat audit/repro_hashes.txt

note "clean bytecode and write SHA256SUMS last"
find . -name __pycache__ -type d -prune -exec rm -rf {} +
find . -name "*.pyc" -delete
"$PY" -B - <<'SHAEOF'
import hashlib, pathlib
root = pathlib.Path(".")
entries = []
for path in sorted(root.rglob("*")):
    if not path.is_file():
        continue
    rel = path.relative_to(root).as_posix()
    if rel.startswith(".git/") or rel == "audit/SHA256SUMS":
        continue
    if "__pycache__" in rel.split("/"):
        continue
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    entries.append(f"{digest}  {rel}")
pathlib.Path("audit/SHA256SUMS").write_text("\n".join(entries) + "\n")
print(f"sha256_files={len(entries)}")
SHAEOF
sha256sum -c audit/SHA256SUMS > /tmp/sha_check_16983.txt 2>&1
sha_code=$?
tail -2 /tmp/sha_check_16983.txt
echo "sha256sum_exit_code=$sha_code"
if [ "$sha_code" -ne 0 ]; then echo "FAIL sha256"; fail=1; fi
if [ "$fail" -eq 0 ]; then echo "VERIFY_ALL_PASS"; else echo "VERIFY_ALL_FAIL"; fi
exit "$fail"
