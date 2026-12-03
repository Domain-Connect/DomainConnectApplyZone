# coding=utf-8
"""
Tests for the template test runner (domainconnectzone.templatetest).

Usage
-----
    pytest test/test_templatetest.py -v
"""
import contextlib
import copy
import io
import json
import os
import shutil
import tempfile
import unittest

import yaml

from domainconnectzone.templatetest import (
    TemplateTestResult,
    load_template_tests,
    main,
    run_template_test,
    run_template_tests,
)

try:
    from .harness_utils import DEFINITIONS_DIR, TEMPLATE_DIR, load_suites
except ImportError:
    from harness_utils import DEFINITIONS_DIR, TEMPLATE_DIR, load_suites  # type: ignore[no-redef]

# Template tests written for one template, covering every record type.
TEMPLATE_TESTS_DIR = os.path.join(DEFINITIONS_DIR, "template_tests")
ALL_TYPES_TEMPLATE = os.path.join(TEMPLATE_TESTS_DIR, "exampleservice.domainconnect.org.alltypes.json")
ALL_TYPES_TESTS = os.path.join(TEMPLATE_TESTS_DIR, "exampleservice.domainconnect.org.alltypes.tests.yaml")

# The redirect records used by the apply_template compliance suite.
REDIR_TEMPLATE_RECORDS = [
    {"type": "A",    "pointsTo": "127.0.0.1", "ttl": 600},
    {"type": "AAAA", "pointsTo": "::1",        "ttl": 600},
]

PROVIDER_ID = "exampleservice.domainconnect.org"

TEMPLATE = {
    "providerId": PROVIDER_ID,
    "providerName": "Example Domain Connect Service",
    "serviceId": "website",
    "serviceName": "Example Website",
    "version": 1,
    "records": [
        {"type": "A", "host": "@", "pointsTo": "%ip%", "ttl": 600},
        {"type": "CNAME", "host": "www", "pointsTo": "@", "ttl": 600},
    ],
}

SIGNED_TEMPLATE = dict(TEMPLATE, serviceId="signed", syncPubKeyDomain="exampleservice.domainconnect.org")

PASSING_CASE = {
    "id": "apex_empty_zone",
    "description": "Zone Apex, empty zone",
    "input": {
        "zone_records": [],
        "domain": "example.com",
        "host": "",
        "params": {"ip": "192.0.2.1"},
    },
    "expect": {
        "new_count": 2,
        "delete_count": 0,
        "records": [
            {"type": "A", "name": "@", "data": "192.0.2.1", "ttl": 600},
            {"type": "CNAME", "name": "www", "data": "example.com", "ttl": 600},
        ],
    },
}


def with_expect(case, **expect):
    """A copy of *case* with its ``expect`` replaced."""
    c = copy.deepcopy(case)
    c["expect"] = expect
    return c


def with_input(case, **inp):
    """A copy of *case* with fields of its ``input`` replaced."""
    c = copy.deepcopy(case)
    c["input"].update(inp)
    return c


class RunTemplateTestTests(unittest.TestCase):

    def test_matching_result_passes(self):
        result = run_template_test(TEMPLATE, PASSING_CASE)
        self.assertIsInstance(result, TemplateTestResult)
        self.assertTrue(result.passed, result.problems)
        self.assertEqual(result.problems, [])
        self.assertEqual(result.test_id, "apex_empty_zone")
        self.assertEqual(result.description, "Zone Apex, empty zone")

    def test_actual_result_is_reported_in_expect_format(self):
        result = run_template_test(TEMPLATE, PASSING_CASE)
        self.assertEqual(result.actual["new_count"], 2)
        self.assertEqual(result.actual["delete_count"], 0)
        self.assertEqual(sorted(r["type"] for r in result.actual["records"]), ["A", "CNAME"])

    def test_description_defaults_to_id(self):
        case = copy.deepcopy(PASSING_CASE)
        del case["description"]
        self.assertEqual(run_template_test(TEMPLATE, case).description, "apex_empty_zone")

    def test_record_order_is_not_significant(self):
        case = copy.deepcopy(PASSING_CASE)
        case["expect"]["records"].reverse()
        self.assertTrue(run_template_test(TEMPLATE, case).passed)

    def test_different_records_fail(self):
        case = copy.deepcopy(PASSING_CASE)
        case["expect"]["records"][0]["data"] = "192.0.2.2"
        result = run_template_test(TEMPLATE, case)
        self.assertFalse(result.passed)
        self.assertTrue(any("records" in p for p in result.problems), result.problems)

    def test_different_counts_fail(self):
        case = copy.deepcopy(PASSING_CASE)
        case["expect"]["new_count"] = 3
        case["expect"]["delete_count"] = 1
        result = run_template_test(TEMPLATE, case)
        self.assertFalse(result.passed)
        self.assertTrue(any("new_count" in p for p in result.problems), result.problems)
        self.assertTrue(any("delete_count" in p for p in result.problems), result.problems)

    def test_only_given_expectations_are_checked(self):
        case = with_expect(PASSING_CASE, new_count=2)
        self.assertTrue(run_template_test(TEMPLATE, case).passed)

    def test_conflicting_zone_records_are_deleted(self):
        case = with_input(PASSING_CASE, zone_records=[
            {"type": "A", "name": "@", "data": "198.51.100.1", "ttl": 3600},
            {"type": "MX", "name": "@", "data": "mx.example.net", "ttl": 3600, "priority": 10},
        ])
        case["expect"] = {
            "new_count": 2,
            "delete_count": 1,
            "records": [
                {"type": "A", "name": "@", "data": "192.0.2.1", "ttl": 600},
                {"type": "CNAME", "name": "www", "data": "example.com", "ttl": 600},
                {"type": "MX", "name": "@", "data": "mx.example.net", "ttl": 3600, "priority": 10},
            ],
        }
        result = run_template_test(TEMPLATE, case)
        self.assertTrue(result.passed, result.problems)

    def test_expected_exception_passes(self):
        case = with_input(PASSING_CASE, params={})
        case["expect"] = {"exception": "MissingParameter"}
        result = run_template_test(TEMPLATE, case)
        self.assertTrue(result.passed, result.problems)
        self.assertEqual(result.actual, {"exception": "MissingParameter"})

    def test_other_exception_fails(self):
        case = with_input(PASSING_CASE, params={})
        case["expect"] = {"exception": "InvalidData"}
        result = run_template_test(TEMPLATE, case)
        self.assertFalse(result.passed)
        self.assertTrue(any("MissingParameter" in p for p in result.problems), result.problems)

    def test_missing_exception_fails(self):
        case = with_expect(PASSING_CASE, exception="MissingParameter")
        result = run_template_test(TEMPLATE, case)
        self.assertFalse(result.passed)
        self.assertTrue(any("MissingParameter" in p for p in result.problems), result.problems)

    def test_unexpected_exception_fails(self):
        case = with_input(PASSING_CASE, params={})
        result = run_template_test(TEMPLATE, case)
        self.assertFalse(result.passed)
        self.assertEqual(result.actual, {"exception": "MissingParameter"})

    def test_signature_is_not_checked_by_default(self):
        result = run_template_test(SIGNED_TEMPLATE, PASSING_CASE)
        self.assertTrue(result.passed, result.problems)

    def test_signature_is_checked_when_asked(self):
        case = with_input(PASSING_CASE, ignore_signature=False)
        case["expect"] = {"exception": "InvalidSignature"}
        result = run_template_test(SIGNED_TEMPLATE, case)
        self.assertTrue(result.passed, result.problems)

    def test_group_ids_filter_records(self):
        template = copy.deepcopy(TEMPLATE)
        template["records"][0]["groupId"] = "a"
        template["records"][1]["groupId"] = "b"
        case = with_input(PASSING_CASE, group_ids=["b"], params={})
        case["expect"] = {
            "new_count": 1,
            "records": [{"type": "CNAME", "name": "www", "data": "example.com", "ttl": 600}],
        }
        result = run_template_test(template, case)
        self.assertTrue(result.passed, result.problems)

    def test_host_is_applied(self):
        case = with_input(PASSING_CASE, host="shop")
        case["expect"] = {"records": [
            {"type": "A", "name": "shop", "data": "192.0.2.1", "ttl": 600},
            {"type": "CNAME", "name": "www.shop", "data": "shop.example.com", "ttl": 600},
        ]}
        result = run_template_test(TEMPLATE, case)
        self.assertTrue(result.passed, result.problems)

    def test_case_for_the_template_by_ids_is_accepted(self):
        case = with_input(PASSING_CASE, provider_id=PROVIDER_ID.upper(), service_id="website")
        self.assertTrue(run_template_test(TEMPLATE, case).passed)

    def test_case_for_another_template_is_refused(self):
        case = with_input(PASSING_CASE, provider_id=PROVIDER_ID, service_id="other")
        with self.assertRaises(ValueError):
            run_template_test(TEMPLATE, case)

    def test_unknown_keys_are_refused(self):
        for bad in (
            dict(PASSING_CASE, extra=1),
            with_input(PASSING_CASE, extra=1),
            with_expect(PASSING_CASE, extra=1),
            with_expect(PASSING_CASE, records=[{"type": "A", "name": "@", "data": "192.0.2.1", "extra": 1}]),
        ):
            with self.assertRaises(ValueError):
                run_template_test(TEMPLATE, bad)

    def test_case_without_id_or_domain_is_refused(self):
        no_id = copy.deepcopy(PASSING_CASE)
        del no_id["id"]
        no_domain = copy.deepcopy(PASSING_CASE)
        del no_domain["input"]["domain"]
        for bad in (no_id, no_domain):
            with self.assertRaises(ValueError):
                run_template_test(TEMPLATE, bad)

    def test_unknown_exception_name_is_refused(self):
        with self.assertRaises(ValueError):
            run_template_test(TEMPLATE, with_expect(PASSING_CASE, exception="NoSuchError"))

    def test_zone_records_of_the_case_are_not_changed(self):
        zone = [{"type": "A", "name": "@", "data": "198.51.100.1", "ttl": 3600}]
        case = with_input(PASSING_CASE, zone_records=zone)
        before = copy.deepcopy(case)
        run_template_test(TEMPLATE, case)
        self.assertEqual(case, before)


class RunTemplateTestsTests(unittest.TestCase):

    def test_every_case_is_run_in_order(self):
        failing = copy.deepcopy(PASSING_CASE)
        failing["id"] = "wrong_ip"
        failing["expect"]["records"][0]["data"] = "192.0.2.2"
        suite = {"suite_type": "template_test", "tests": [PASSING_CASE, failing]}
        results = run_template_tests(TEMPLATE, suite)
        self.assertEqual([r.test_id for r in results], ["apex_empty_zone", "wrong_ip"])
        self.assertEqual([r.passed for r in results], [True, False])

    def test_duplicate_ids_are_refused(self):
        with self.assertRaises(ValueError):
            run_template_tests(TEMPLATE, {"tests": [PASSING_CASE, PASSING_CASE]})

    def test_unknown_suite_keys_are_refused(self):
        with self.assertRaises(ValueError):
            run_template_tests(TEMPLATE, {"tests": [PASSING_CASE], "extra": 1})

    def test_all_types_template_tests_pass(self):
        """The example template covering every record type passes its own tests."""
        with open(ALL_TYPES_TEMPLATE) as f:
            template = json.load(f)
        suite = load_template_tests(ALL_TYPES_TESTS)
        results = run_template_tests(template, suite, REDIR_TEMPLATE_RECORDS)
        self.assertGreater(len(results), 0)
        for r in results:
            self.assertTrue(r.passed, "{}: {}".format(r.test_id, r.problems))

    def test_apply_template_compliance_suite_passes(self):
        """Every case of the apply_template compliance suite passes through the runner."""
        count = 0
        for _path, suite in load_suites(DEFINITIONS_DIR, "apply_template"):
            for case in suite["tests"]:
                inp = case["input"]
                with open(os.path.join(TEMPLATE_DIR, "{}.{}.json".format(
                        inp["provider_id"].lower(), inp["service_id"].lower()))) as f:
                    template = json.load(f)
                case = copy.deepcopy(case)
                case["input"].setdefault("ignore_signature", False)
                result = run_template_test(template, case, REDIR_TEMPLATE_RECORDS)
                self.assertTrue(result.passed, "{}: {}".format(result.test_id, result.problems))
                count += 1
        self.assertGreater(count, 0)


class LoadTemplateTestsTests(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir)

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, "w") as f:
            f.write(text)
        return path

    def test_json_and_yaml_load_the_same(self):
        suite = {"suite_type": "template_test", "tests": [PASSING_CASE]}
        from_json = load_template_tests(self.write("t.json", json.dumps(suite)))
        from_yaml = load_template_tests(self.write("t.yaml", yaml.safe_dump(suite)))
        from_yml = load_template_tests(self.write("t.yml", yaml.safe_dump(suite)))
        self.assertEqual(from_json, suite)
        self.assertEqual(from_yaml, suite)
        self.assertEqual(from_yml, suite)

    def test_a_list_of_cases_is_a_suite(self):
        loaded = load_template_tests(self.write("t.json", json.dumps([PASSING_CASE])))
        self.assertEqual(loaded["tests"], [PASSING_CASE])

    def test_malformed_suites_are_refused(self):
        for name, text in (
            ("a.json", "{not json"),
            ("b.json", json.dumps({"tests": "nope"})),
            ("c.json", json.dumps({"suite_type": "process_records", "tests": []})),
            ("d.json", json.dumps({"tests": [PASSING_CASE], "extra": 1})),
            ("e.txt", json.dumps([PASSING_CASE])),
        ):
            with self.assertRaises(ValueError, msg=name):
                load_template_tests(self.write(name, text))


class MainTests(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.template = os.path.join(self.dir, "template.json")
        with open(self.template, "w") as f:
            json.dump(TEMPLATE, f)

    def tearDown(self):
        shutil.rmtree(self.dir)

    def suite(self, cases):
        path = os.path.join(self.dir, "tests.yaml")
        with open(path, "w") as f:
            yaml.safe_dump({"suite_type": "template_test", "tests": cases}, f)
        return path

    def run_main(self, argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = main(argv)
        return code, out.getvalue()

    def test_all_passing_exits_0(self):
        code, out = self.run_main([self.template, self.suite([PASSING_CASE])])
        self.assertEqual(code, 0, out)
        self.assertIn("PASS apex_empty_zone", out)
        self.assertIn("1 passed, 0 failed", out)

    def test_any_failing_exits_1_and_shows_what_differs(self):
        failing = with_expect(PASSING_CASE, new_count=5)
        code, out = self.run_main([self.template, self.suite([failing])])
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL apex_empty_zone", out)
        self.assertIn("new_count", out)

    def test_show_prints_actual_result(self):
        code, out = self.run_main([self.template, self.suite([PASSING_CASE]), "--show"])
        self.assertEqual(code, 0, out)
        self.assertIn("192.0.2.1", out)

    def test_invalid_input_exits_2(self):
        bad = dict(PASSING_CASE, extra=1)
        code, out = self.run_main([self.template, self.suite([bad])])
        self.assertEqual(code, 2, out)
        code, out = self.run_main([os.path.join(self.dir, "missing.json"), self.suite([PASSING_CASE])])
        self.assertEqual(code, 2, out)

    def test_redirect_records_can_be_given(self):
        code, out = self.run_main([self.template, self.suite([PASSING_CASE]),
                                   "--redirect-ipv4", "127.0.0.1", "--redirect-ipv6", "::1"])
        self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
