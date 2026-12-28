"""
Unit tests for the --offline option of the PR regression-check tool. They use a
synthetic cache and never contact GitHub.
"""
import base64
import contextlib
import gzip
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import check_pr_regressions as cpr  # noqa: E402


def make_pr(number, expected_ip="192.0.2.1"):
    """A cached PR with one editor link; it matches if expected_ip is the default."""
    record = {"type": "A", "name": "@", "data": expected_ip, "ttl": 600}
    payload = {
        "template": {
            "providerId": "example.provider",
            "providerName": "Example",
            "serviceId": "example-service",
            "serviceName": "Example",
            "records": [{"type": "A", "host": "@", "pointsTo": "%ip%", "ttl": 600}],
        },
        "zone_records": [],
        "domain": "example.com",
        "host": "",
        "group_ids": [],
        "params": {"ip": ["192.0.2.1"]},
        "ignore_signature": True,
        "multi_aware": False,
        "dc_apply_result": [[record], [], [record]],
    }
    token = base64.b64encode(gzip.compress(json.dumps(payload).encode("utf-8"))).decode("ascii")
    return {
        "number": number,
        "title": "Synthetic PR",
        "body": "https://domainconnect.paulonet.eu/dc/free/templateedit?token=" + token,
        "merged_at": "2026-01-01T00:00:00Z",
        "files": [],
    }


class OfflineTests(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.cache_file = os.path.join(self.dir, "prs.jsonl")
        patches = [
            unittest.mock.patch.object(cpr, "CACHE_DIR", self.dir),
            unittest.mock.patch.object(cpr, "PR_CACHE_FILE", self.cache_file),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        run_patch = unittest.mock.patch.object(cpr.subprocess, "run",
                                      side_effect=AssertionError("contacted GitHub"))
        self.gh = run_patch.start()
        self.addCleanup(run_patch.stop)

    def write_cache(self, *prs):
        with open(self.cache_file, "w") as f:
            for pr in prs:
                f.write(json.dumps(pr) + "\n")

    def run_main(self, *args):
        """Run the tool; return (exit code, stdout, stderr)."""
        argv = ["check_pr_regressions.py", "--report", os.path.join(self.dir, "report.json")]
        out, err = io.StringIO(), io.StringIO()
        with unittest.mock.patch.object(sys, "argv", argv + list(args)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cpr.main()
        return code, out.getvalue(), err.getvalue()

    def test_checks_all_cached_prs_without_github(self):
        self.write_cache(make_pr(1), make_pr(2))
        code, out, _ = self.run_main("--offline")
        self.assertEqual(code, 0)
        self.assertIn("Checked 2 PR(s)", out)
        self.gh.assert_not_called()

    def test_reports_mismatch(self):
        self.write_cache(make_pr(1), make_pr(2, expected_ip="192.0.2.99"))
        code, out, _ = self.run_main("--offline")
        self.assertEqual(code, 1)
        self.assertIn("PR #2: ", out)
        self.assertNotIn("PR #1: ", out)

    def test_single_cached_pr(self):
        self.write_cache(make_pr(1), make_pr(2, expected_ip="192.0.2.99"))
        code, out, _ = self.run_main("--offline", "--pr", "1")
        self.assertEqual(code, 0)
        self.assertIn("Checked 1 PR(s)", out)

    def test_single_pr_not_cached(self):
        self.write_cache(make_pr(1))
        code, _, err = self.run_main("--offline", "--pr", "7")
        self.assertEqual(code, 1)
        self.assertIn("PR #7 is not in the cache", err)
        self.gh.assert_not_called()

    def test_missing_cache_is_an_error(self):
        code, _, err = self.run_main("--offline")
        self.assertEqual(code, 1)
        self.assertIn("no cached PRs", err)
        self.gh.assert_not_called()

    def test_rejects_options_that_fetch(self):
        self.write_cache(make_pr(1))
        for args in (["--refresh"], ["--limit", "5"]):
            with self.subTest(args=args):
                code, _, err = self.run_main("--offline", *args)
                self.assertEqual(code, 1)
                self.assertIn("--offline", err)
        # --refresh must not have emptied the cache
        self.assertEqual(list(cpr.load_cache()), [1])


if __name__ == "__main__":
    unittest.main()
