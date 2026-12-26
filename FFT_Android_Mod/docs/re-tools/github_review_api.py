"""Bounded, fail-closed transport for authenticated GitHub review evidence."""
import json
import os
import re
import subprocess
import time

MAX_ATTEMPTS = 3
ATTEMPT_TIMEOUT_SECONDS = 30
BACKOFF_SECONDS = 1
TRANSIENT_STATUS = {500, 502, 503, 504}
# Recognize only HTTP errors reported by gh, not numbers in arbitrary output.
HTTP_ERROR = re.compile(
    r"^gh: (?:HTTP ([1-5][0-9]{2})\b|[^\r\n]*\(HTTP ([1-5][0-9]{2})\)[ \t]*$)",
    re.MULTILINE,
)


def fetch_review_json(path):
    """Read live review evidence. Never substitute stale or synthetic data."""
    if not os.environ.get("GH_TOKEN"):
        raise ValueError("GH_TOKEN required to authenticate human PR approval")

    for attempt in range(MAX_ATTEMPTS):
        try:
            proc = subprocess.run(
                ["gh", "api", "--method", "GET", path],
                capture_output=True, text=True, check=False,
                timeout=ATTEMPT_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired:
            transient = True
            detail = "request timed out"
        except OSError as exc:
            raise ValueError("GitHub reviewer evidence unavailable: cannot run gh") from exc
        else:
            if proc.returncode == 0:
                # Invalid JSON is not a transient HTTP failure.
                try:
                    return json.loads(proc.stdout)
                except (ValueError, RecursionError):
                    raise ValueError("GitHub reviewer evidence unavailable: invalid JSON") from None
            match = HTTP_ERROR.search(proc.stderr)
            status = int(match.group(1) or match.group(2)) if match else None
            transient = status in TRANSIENT_STATUS
            # Do not propagate raw server responses/credentials into CI logs.
            detail = f"HTTP {status}" if status is not None else "gh request failed"

        if not transient or attempt + 1 == MAX_ATTEMPTS:
            raise ValueError(
                f"GitHub reviewer evidence unavailable: {detail} "
                f"({attempt + 1} attempt(s))"
            )
        time.sleep(BACKOFF_SECONDS * 2 ** attempt)
