#!/bin/sh
# Checkpoint m4 verification in a scratch copy. The workspace is
# left untouched and the test exit code decides the verdict.
set -u
export PYTHONDONTWRITEBYTECODE=1
script_dir=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
repo_root=$(CDPATH= cd -- "$script_dir/../.." && pwd)
tmp_dir=$(mktemp -d)
trap 'rm -rf "$tmp_dir"' EXIT INT TERM
mkdir -p "$tmp_dir/repo"
cp -r "$repo_root/environment" "$tmp_dir/repo/environment"
cp -r "$repo_root/tests" "$tmp_dir/repo/tests"
cp -r "$repo_root/fixtures" "$tmp_dir/repo/fixtures"
cd "$tmp_dir/repo"
if git apply "$script_dir/cumulative.patch" 2>/dev/null; then
  echo "cumulative patch applied"
else
  patch -p1 -i "$script_dir/cumulative.patch" > "$tmp_dir/patch.txt" 2>&1
  patch_code=$?
  tail -n 5 "$tmp_dir/patch.txt"
  if [ "$patch_code" -ne 0 ]; then
    exit 1
  fi
fi
python3 -B -m unittest tests.test_outputs tests.test_anti_cheat tests.test_live_integration > "$tmp_dir/out.txt" 2>&1
code=$?
tail -n 5 "$tmp_dir/out.txt"
echo "checkpoint_m4_test_exit=$code"
if [ "$code" -ne 0 ]; then
  echo "checkpoint_m4_failed"
  exit 1
fi
echo "checkpoint_m4_ok"
exit 0
