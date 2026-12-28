#!/bin/sh
# Apply the reference fix to the degraded baseline in place.
set -eu
cd "$(dirname "$0")/.."
if git apply solution/reference.patch 2>/dev/null; then
  echo "reference patch applied with git apply"
else
  patch -p1 -i solution/reference.patch
  echo "reference patch applied with patch"
fi
