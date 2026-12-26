"""Synthetic transport regressions; no credentials or live API requests."""
import os
import subprocess
import unittest
from unittest.mock import call, patch

import github_review_api as api


def response(status=0, stdout='{"state": "APPROVED"}', stderr=""):
    return subprocess.CompletedProcess([], status, stdout, stderr)


class GithubReviewApiTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"GH_TOKEN": "synthetic-test-token"})
        run = patch.object(api.subprocess, "run")
        sleep = patch.object(api.time, "sleep")
        self.addCleanup(env.stop)
        self.addCleanup(run.stop)
        self.addCleanup(sleep.stop)
        env.start()
        self.run = run.start()
        self.sleep = sleep.start()
        self.path = "repos/example/project/pulls/1/reviews"

    def test_success_is_one_live_get(self):
        self.run.return_value = response()
        self.assertEqual(api.fetch_review_json(self.path), {"state": "APPROVED"})
        self.run.assert_called_once_with(
            ["gh", "api", "--method", "GET", self.path],
            capture_output=True, text=True, check=False,
            timeout=api.ATTEMPT_TIMEOUT_SECONDS,
        )
        self.sleep.assert_not_called()

    def test_503_then_recovery_uses_fresh_response(self):
        self.run.side_effect = [
            response(1, stderr="gh: HTTP 503"),
            response(1, stderr="gh: Bad Gateway (HTTP 502)\n"),
            response(stdout='{"state": "CHANGES_REQUESTED"}'),
        ]
        self.assertEqual(api.fetch_review_json(self.path), {"state": "CHANGES_REQUESTED"})
        self.assertEqual(self.run.call_count, 3)
        self.assertEqual(self.sleep.call_args_list, [call(1), call(2)])

    def test_exhausted_transient_errors_fail_closed(self):
        for status in (500, 502, 503, 504):
            with self.subTest(status=status):
                self.run.reset_mock()
                self.sleep.reset_mock()
                self.run.return_value = response(1, stderr=f"gh: HTTP {status}")
                with self.assertRaisesRegex(ValueError, f"HTTP {status}.*3 attempt"):
                    api.fetch_review_json(self.path)
                self.assertEqual(self.run.call_count, 3)
                self.assertEqual(self.sleep.call_args_list, [call(1), call(2)])

    def test_permission_not_found_and_rate_limit_fail_without_retry(self):
        for status in (401, 403, 404, 422, 429):
            with self.subTest(status=status):
                self.run.reset_mock()
                self.run.return_value = response(1, stderr=f"gh: HTTP {status}")
                with self.assertRaisesRegex(ValueError, f"HTTP {status}.*1 attempt"):
                    api.fetch_review_json(self.path)
                self.run.assert_called_once()
        self.sleep.assert_not_called()

    def test_timeout_then_success(self):
        self.run.side_effect = [subprocess.TimeoutExpired("gh", 30), response()]
        self.assertEqual(api.fetch_review_json(self.path), {"state": "APPROVED"})
        self.assertEqual(self.run.call_count, 2)
        self.sleep.assert_called_once_with(1)

    def test_timeout_exhaustion_fails_closed(self):
        self.run.side_effect = subprocess.TimeoutExpired("gh", 30)
        with self.assertRaisesRegex(ValueError, "timed out.*3 attempt"):
            api.fetch_review_json(self.path)
        self.assertEqual(self.run.call_count, 3)

    def test_invalid_json_is_not_approval_and_not_retried(self):
        for invalid in ("", "{broken", "not json"):
            self.run.reset_mock()
            self.run.return_value = response(stdout=invalid)
            with self.assertRaisesRegex(ValueError, "invalid JSON"):
                api.fetch_review_json(self.path)
            self.run.assert_called_once()
        self.sleep.assert_not_called()

    def test_missing_token_never_calls_api(self):
        with patch.dict(os.environ, {"GH_TOKEN": ""}):
            with self.assertRaisesRegex(ValueError, "GH_TOKEN required"):
                api.fetch_review_json(self.path)
        self.run.assert_not_called()
        self.sleep.assert_not_called()

    def test_unknown_error_does_not_expose_stderr_or_retry(self):
        self.run.return_value = response(1, stderr="token synthetic-test-token; HTTP 503")
        with self.assertRaises(ValueError) as ctx:
            api.fetch_review_json(self.path)
        self.assertNotIn("synthetic-test-token", str(ctx.exception))
        self.run.assert_called_once()
        self.sleep.assert_not_called()

    def test_missing_cli_fails_immediately(self):
        self.run.side_effect = FileNotFoundError("gh")
        with self.assertRaisesRegex(ValueError, "cannot run gh"):
            api.fetch_review_json(self.path)
        self.run.assert_called_once()
        self.sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()
