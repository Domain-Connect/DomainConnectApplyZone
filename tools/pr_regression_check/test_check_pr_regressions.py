"""
Unit tests for the PR regression-check tool, focused on the override actions
(``ignore``, ``override_expected``, ``expect_error``) and on writing override
entries from the CLI. Uses synthetic templates and editor tokens only; no
GitHub access and no real cache.
"""
import base64
import gzip
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import check_pr_regressions as cpr  # noqa: E402

PR_NUMBER = 4242
PROVIDER_ID = "example.provider"
SERVICE_ID = "example-service"
HOST = "sub"

TEMPLATE = {
    "providerId": PROVIDER_ID,
    "providerName": "Example",
    "serviceId": SERVICE_ID,
    "serviceName": "Example",
    "version": 1,
    "records": [
        {"type": "A", "host": "@", "pointsTo": "%ip%", "ttl": 600},
    ],
}


def make_payload(ip="192.0.2.1", dc_apply_result=None, params=None):
    """A decoded editor payload, as decode_token() returns it."""
    if params is None:
        params = {"domain": ["example.com"], "host": [HOST], "ip": [ip]}
    payload = {
        "template": json.loads(json.dumps(TEMPLATE)),
        "zone_records": [],
        "domain": "example.com",
        "host": HOST,
        "group_ids": [],
        "params": params,
        "ignore_signature": True,
        "multi_aware": False,
    }
    if dc_apply_result is not None:
        payload["dc_apply_result"] = dc_apply_result
    return payload


def encode_token(payload):
    raw = json.dumps(payload).encode("utf-8")
    return quote(base64.b64encode(gzip.compress(raw)).decode("ascii"), safe="")


def make_pr(*payloads):
    links = "\n".join(
        "https://domainconnect.paulonet.eu/dc/free/templateedit?token=" + encode_token(p)
        for p in payloads
    )
    return {
        "number": PR_NUMBER,
        "title": "Synthetic PR",
        "merged_at": "2026-01-01T00:00:00Z",
        "body": "Online Editor test results:\n" + links,
        "files": [],
    }


def recorded_result_for(payload):
    """The dc_apply_result a successful replay would record."""
    actual, error = cpr.replay_payload(payload)
    assert error is None, error
    return [cpr.strip_volatile(recs) for recs in actual]


def link_params(payload):
    """The params an override entry for this replayed link is keyed by."""
    return cpr.override_params(payload["params"])


def expect_error_entry(exception="InvalidData", message=None, params=None):
    entry = {
        "params": params if params is not None else cpr.override_params(make_payload()["params"]),
        "action": "expect_error",
        "reason": "test",
        "exception": exception,
    }
    if message is not None:
        entry["message"] = message
    return entry


class TempDirMixin(object):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmpdir)

    def write_overrides(self, entries, params_host=HOST):
        path = os.path.join(self.tmpdir, "overrides.json")
        with open(path, "w") as f:
            json.dump({str(PR_NUMBER): {PROVIDER_ID: {SERVICE_ID: {params_host: entries}}}}, f)
        return path


class SyntheticTemplateSanityTests(unittest.TestCase):
    """The synthetic template must behave as the other tests assume."""

    def test_valid_ip_replays_without_error(self):
        actual, error = cpr.replay_payload(make_payload())
        self.assertIsNone(error)
        self.assertIsNotNone(actual)

    def test_invalid_ip_raises_invalid_data(self):
        _, error = cpr.replay_payload(make_payload(ip="not-an-ip"))
        self.assertEqual(type(error).__name__, "InvalidData")

    def test_missing_param_raises_missing_parameter(self):
        params = {"domain": ["example.com"], "host": [HOST]}
        _, error = cpr.replay_payload(make_payload(params=params))
        self.assertEqual(type(error).__name__, "MissingParameter")


class LoadOverridesTests(TempDirMixin, unittest.TestCase):

    def test_expect_error_entry_is_loaded(self):
        path = self.write_overrides([expect_error_entry(message="some message")])
        overrides = cpr.load_overrides(path)
        entry = cpr.find_override(overrides, PR_NUMBER, PROVIDER_ID, SERVICE_ID, HOST,
                                  cpr.override_params(make_payload()["params"]))
        self.assertEqual(entry["action"], "expect_error")
        self.assertEqual(entry["exception"], "InvalidData")

    def test_expect_error_without_exception_is_rejected(self):
        entry = expect_error_entry()
        del entry["exception"]
        path = self.write_overrides([entry])
        with self.assertRaises(ValueError):
            cpr.load_overrides(path)

    def test_expect_error_with_empty_exception_is_rejected(self):
        path = self.write_overrides([expect_error_entry(exception="")])
        with self.assertRaises(ValueError):
            cpr.load_overrides(path)

    def test_expect_error_with_non_string_exception_is_rejected(self):
        path = self.write_overrides([expect_error_entry(exception=["InvalidData"])])
        with self.assertRaises(ValueError):
            cpr.load_overrides(path)

    def test_unknown_action_is_still_rejected(self):
        entry = expect_error_entry()
        entry["action"] = "expect_something"
        path = self.write_overrides([entry])
        with self.assertRaises(ValueError):
            cpr.load_overrides(path)

    def test_override_expected_without_result_is_still_rejected(self):
        entry = {"params": {}, "action": "override_expected", "reason": "test"}
        path = self.write_overrides([entry])
        with self.assertRaises(ValueError):
            cpr.load_overrides(path)


class CompareExpectErrorTests(unittest.TestCase):

    def test_expected_exception_raised_is_expected_error(self):
        outcome = cpr.compare_payload(make_payload(ip="not-an-ip"),
                                      override=expect_error_entry("InvalidData"))
        self.assertEqual(outcome["status"], "expected_error")
        self.assertTrue(outcome["detail"].startswith("InvalidData: "), outcome["detail"])

    def test_expected_exception_needs_no_recorded_result(self):
        payload = make_payload(ip="not-an-ip")
        self.assertNotIn("dc_apply_result", payload)
        outcome = cpr.compare_payload(payload, override=expect_error_entry("InvalidData"))
        self.assertEqual(outcome["status"], "expected_error")

    def test_stored_message_is_not_checked(self):
        outcome = cpr.compare_payload(
            make_payload(ip="not-an-ip"),
            override=expect_error_entry("InvalidData", message="a completely different text"))
        self.assertEqual(outcome["status"], "expected_error")

    def test_nothing_raised_is_mismatch_with_actual_result(self):
        payload = make_payload()
        payload["dc_apply_result"] = recorded_result_for(payload)
        outcome = cpr.compare_payload(payload, override=expect_error_entry("InvalidData"))
        self.assertEqual(outcome["status"], "mismatch")
        self.assertIn("expected InvalidData", json.dumps(outcome["detail"]))
        self.assertIn("raised nothing", json.dumps(outcome["detail"]))
        self.assertIn("actual_result", outcome)
        self.assertEqual([cpr.strip_volatile(r) for r in outcome["actual_result"]],
                         payload["dc_apply_result"])

    def test_nothing_raised_without_recorded_result_is_mismatch(self):
        outcome = cpr.compare_payload(make_payload(), override=expect_error_entry("InvalidData"))
        self.assertEqual(outcome["status"], "mismatch")
        self.assertIn("actual_result", outcome)

    def test_different_exception_is_error_naming_both(self):
        params = {"domain": ["example.com"], "host": [HOST]}
        outcome = cpr.compare_payload(make_payload(params=params),
                                      override=expect_error_entry("InvalidData", params={}))
        self.assertEqual(outcome["status"], "error")
        self.assertTrue(outcome["detail"].startswith("expected InvalidData, got MissingParameter: "),
                        outcome["detail"])

    def test_subclass_of_expected_exception_does_not_count(self):
        outcome = cpr.compare_payload(make_payload(ip="not-an-ip"),
                                      override=expect_error_entry("Exception"))
        self.assertEqual(outcome["status"], "error")
        self.assertTrue(outcome["detail"].startswith("expected Exception, got InvalidData: "),
                        outcome["detail"])

    def test_fully_qualified_name_does_not_match(self):
        outcome = cpr.compare_payload(
            make_payload(ip="not-an-ip"),
            override=expect_error_entry("domainconnectzone.DomainConnectImpl.InvalidData"))
        self.assertEqual(outcome["status"], "error")


class CompareOtherActionsUnchangedTests(unittest.TestCase):

    def test_no_override_error_is_error_with_exception_detail(self):
        outcome = cpr.compare_payload(make_payload(ip="not-an-ip", dc_apply_result=[[], [], []]))
        self.assertEqual(outcome["status"], "error")
        self.assertTrue(outcome["detail"].startswith("InvalidData: "), outcome["detail"])

    def test_no_override_match(self):
        payload = make_payload()
        payload["dc_apply_result"] = recorded_result_for(payload)
        self.assertEqual(cpr.compare_payload(payload)["status"], "match")

    def test_no_override_without_recorded_result_is_skipped(self):
        self.assertEqual(cpr.compare_payload(make_payload())["status"], "skipped")

    def test_ignore(self):
        outcome = cpr.compare_payload(make_payload(ip="not-an-ip"),
                                      override={"action": "ignore", "reason": "r"})
        self.assertEqual(outcome["status"], "ignored")

    def test_override_expected(self):
        payload = make_payload()
        good = recorded_result_for(payload)
        payload["dc_apply_result"] = [[], [], []]
        override = {"action": "override_expected", "reason": "r",
                    "dc_apply_result": cpr.result_tuple_to_dict(good)}
        self.assertEqual(cpr.compare_payload(payload, override=override)["status"], "match")


class CheckPrOverallTests(TempDirMixin, unittest.TestCase):

    def test_pr_with_only_expected_errors_is_ok(self):
        payload = make_payload(ip="not-an-ip")
        path = self.write_overrides([expect_error_entry("InvalidData",
                                                        params=link_params(payload))])
        report = cpr.check_pr(make_pr(payload), overrides=cpr.load_overrides(path))
        self.assertEqual(report["results"][0]["status"], "expected_error")
        self.assertEqual(report["overall"], "ok")

    def test_pr_with_expect_error_but_no_exception_fails(self):
        path = self.write_overrides([expect_error_entry("InvalidData")])
        report = cpr.check_pr(make_pr(make_payload()), overrides=cpr.load_overrides(path))
        self.assertEqual(report["overall"], "fail")


class AddOverrideErrorEntriesTests(TempDirMixin, unittest.TestCase):

    def results_for(self, *payloads):
        return cpr.check_pr(make_pr(*payloads))["results"]

    def test_error_link_gets_expect_error_entry_with_exception_and_message(self):
        path = os.path.join(self.tmpdir, "overrides.json")
        payload = make_payload(ip="not-an-ip", dc_apply_result=[[], [], []])
        results = self.results_for(payload)
        written = cpr.add_override_entries(path, PR_NUMBER, "expect_error", "why", results)
        self.assertEqual(len(written), 1)
        with open(path) as f:
            raw = json.load(f)
        entries = raw[str(PR_NUMBER)][PROVIDER_ID][SERVICE_ID][HOST]
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["action"], "expect_error")
        self.assertEqual(entry["reason"], "why")
        self.assertEqual(entry["exception"], "InvalidData")
        self.assertIsInstance(entry["message"], str)
        self.assertTrue(entry["message"])
        self.assertNotIn("InvalidData:", entry["message"])
        self.assertEqual(entry["params"], link_params(payload))
        self.assertNotIn("dc_apply_result", entry)

    def test_written_entry_makes_link_ok(self):
        path = os.path.join(self.tmpdir, "overrides.json")
        pr = make_pr(make_payload(ip="not-an-ip", dc_apply_result=[[], [], []]))
        cpr.add_override_entries(path, PR_NUMBER, "expect_error", "why",
                                 cpr.check_pr(pr)["results"])
        report = cpr.check_pr(pr, overrides=cpr.load_overrides(path))
        self.assertEqual(report["results"][0]["status"], "expected_error")
        self.assertEqual(report["overall"], "ok")

    def test_mismatch_link_is_skipped(self):
        path = os.path.join(self.tmpdir, "overrides.json")
        results = self.results_for(make_payload(dc_apply_result=[[], [], []]))
        self.assertEqual(results[0]["status"], "mismatch")
        with mock.patch("sys.stderr"):
            written = cpr.add_override_entries(path, PR_NUMBER, "expect_error", "why", results)
        self.assertEqual(written, [])

    def test_one_entry_per_error_link(self):
        path = os.path.join(self.tmpdir, "overrides.json")
        bad_ip = make_payload(ip="not-an-ip", dc_apply_result=[[], [], []])
        missing = make_payload(params={"domain": ["example.com"], "host": [HOST]},
                               dc_apply_result=[[], [], []])
        results = self.results_for(bad_ip, missing)
        written = cpr.add_override_entries(path, PR_NUMBER, "expect_error", "why", results)
        self.assertEqual(len(written), 2)
        with open(path) as f:
            entries = json.load(f)[str(PR_NUMBER)][PROVIDER_ID][SERVICE_ID][HOST]
        self.assertEqual(sorted(e["exception"] for e in entries),
                         ["InvalidData", "MissingParameter"])

    def test_wrong_exception_link_is_rerecorded_with_actual_exception(self):
        payload = make_payload(ip="not-an-ip")
        path = self.write_overrides([expect_error_entry("MissingParameter",
                                                        params=link_params(payload))])
        pr = make_pr(payload)
        results = cpr.check_pr(pr, overrides=cpr.load_overrides(path))["results"]
        self.assertEqual(results[0]["status"], "error")
        cpr.add_override_entries(path, PR_NUMBER, "expect_error", "why", results)
        with open(path) as f:
            entries = json.load(f)[str(PR_NUMBER)][PROVIDER_ID][SERVICE_ID][HOST]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["exception"], "InvalidData")

    def test_override_result_can_replace_expect_error_when_nothing_raised(self):
        path = self.write_overrides([expect_error_entry("InvalidData")])
        pr = make_pr(make_payload())
        results = cpr.check_pr(pr, overrides=cpr.load_overrides(path))["results"]
        self.assertEqual(results[0]["status"], "mismatch")
        written = cpr.add_override_entries(path, PR_NUMBER, "override_expected", "lifted", results)
        self.assertEqual(len(written), 1)
        report = cpr.check_pr(pr, overrides=cpr.load_overrides(path))
        self.assertEqual(report["results"][0]["status"], "match")


class ListValuedParamsKeyTests(TempDirMixin, unittest.TestCase):
    """
    Two links of one PR whose list-valued params differ only after the first
    element (in practice the editor's "group" selection) are different links:
    an override entry recorded for one must not apply to the other, for every
    action.
    """

    # action -> (ip making the link fail the way that action records, dc_apply_result)
    ACTIONS = {
        "ignore": ("not-an-ip", [[], [], []]),
        "override_expected": ("192.0.2.1", [[], [], []]),
        "expect_error": ("not-an-ip", [[], [], []]),
    }

    def two_links(self, ip, dc_apply_result):
        def link(groups):
            return make_payload(
                params={"domain": ["example.com"], "host": [HOST], "ip": [ip],
                        "group": groups},
                dc_apply_result=dc_apply_result)
        return link(["a", "b"]), link(["a", "c"])

    def test_override_params_form(self):
        self.assertEqual(
            cpr.override_params({"one": ["x"], "none": [], "many": ["b", "a"], "plain": "p"}),
            {"one": "x", "none": "", "many": ["b", "a"], "plain": "p"})

    def test_list_order_matters(self):
        path = os.path.join(self.tmpdir, "order.json")
        first, second = (make_payload(params={"domain": ["example.com"], "host": [HOST],
                                              "ip": ["not-an-ip"], "group": groups},
                                      dc_apply_result=[[], [], []])
                         for groups in (["a", "b"], ["b", "a"]))
        cpr.add_override_entries(path, PR_NUMBER, "ignore", "why",
                                 cpr.check_pr(make_pr(first))["results"])
        report = cpr.check_pr(make_pr(first, second), overrides=cpr.load_overrides(path))
        self.assertEqual([r["status"] for r in report["results"]], ["ignored", "error"])

    def test_override_recorded_for_one_link_does_not_apply_to_the_other(self):
        for action, (ip, recorded) in self.ACTIONS.items():
            with self.subTest(action=action):
                path = os.path.join(self.tmpdir, action + ".json")
                first, second = self.two_links(ip, recorded)
                first_results = cpr.check_pr(make_pr(first))["results"]
                written = cpr.add_override_entries(path, PR_NUMBER, action, "why",
                                                   first_results)
                self.assertEqual(len(written), 1)

                report = cpr.check_pr(make_pr(first, second),
                                      overrides=cpr.load_overrides(path))
                statuses = [r["status"] for r in report["results"]]
                self.assertNotIn(statuses[0], cpr.FAILING_STATUSES)
                self.assertIn(statuses[1], cpr.FAILING_STATUSES)

    def test_both_links_get_their_own_entry(self):
        for action, (ip, recorded) in self.ACTIONS.items():
            with self.subTest(action=action):
                path = os.path.join(self.tmpdir, action + ".json")
                results = cpr.check_pr(make_pr(*self.two_links(ip, recorded)))["results"]
                written = cpr.add_override_entries(path, PR_NUMBER, action, "why", results)
                self.assertEqual(len(written), 2)
                with open(path) as f:
                    entries = json.load(f)[str(PR_NUMBER)][PROVIDER_ID][SERVICE_ID][HOST]
                self.assertEqual(len(entries), 2)


class CliValidationTests(unittest.TestCase):

    def run_main(self, *argv):
        with mock.patch.object(sys, "argv", ["check_pr_regressions.py"] + list(argv)), \
                mock.patch("sys.stderr"), \
                mock.patch.object(cpr, "fetch_merged_prs",
                                  side_effect=AssertionError("must not fetch")):
            return cpr.main()

    def test_add_to_override_error_requires_pr(self):
        self.assertEqual(self.run_main("--compliance-mode", "standard-strict",
                                       "--add-to-override-error", "why"), 1)

    def test_add_to_override_error_requires_compliance_mode(self):
        self.assertEqual(self.run_main("--pr", "1", "--add-to-override-error", "why"), 1)

    def test_add_to_override_error_excludes_ignore(self):
        self.assertEqual(self.run_main("--pr", "1", "--compliance-mode", "standard-strict",
                                       "--add-to-override-error", "why",
                                       "--add-to-override-ignore", "why"), 1)

    def test_add_to_override_error_excludes_result(self):
        self.assertEqual(self.run_main("--pr", "1", "--compliance-mode", "standard-strict",
                                       "--add-to-override-error", "why",
                                       "--add-to-override-result", "why"), 1)


if __name__ == "__main__":
    unittest.main()
