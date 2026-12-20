#!/usr/bin/env bash
# Capture stdout/stderr and exit status of a local test command with provenance.
# Usage: bash capture_host_evidence.sh NEW_DIR COMMIT -- COMMAND [ARGS...]
set -euo pipefail
umask 077

if [[ $# -lt 4 || $3 != -- || ! $2 =~ ^[0-9a-f]{40}$ ]]; then
    printf 'Usage: %s NEW_DIR COMMIT_SHA -- COMMAND [ARGS...]\n' "$0" >&2
    exit 2
fi
output=$1
revision=$2
shift 3

# Never overwrite evidence from an earlier run. Parent must exist and be trusted.
mkdir -- "$output"

if "$@" > "$output/test.log" 2>&1; then
    status=0
else
    status=$?
fi

# A manifest is published only after both files exist; checksum entries are
# relative, allowing verification after downloading the evidence directory.
printf 'schema=1\ncommit=%s\nexit_code=%d\n' "$revision" "$status" > "$output/metadata.txt"
(
    cd -- "$output"
    sha256sum -- metadata.txt test.log > SHA256SUMS
    sha256sum --check --strict SHA256SUMS
)
cat -- "$output/test.log"
exit "$status"
