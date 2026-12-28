# coding=utf-8
"""
Template test runner.

Runs test cases written for one template: each case applies the template to a
zone with given parameters and compares the result with the expected zone, or
with the expected exception. The case format is the one of the language-agnostic
``apply_template`` compliance suite (see test/README.md), so a test case can be
moved between the two without change.

Command line::

    python -m domainconnectzone.templatetest TEMPLATE.json TESTS.yaml [--show]
"""
from __future__ import print_function

import argparse
import copy
import json
import sys

from domainconnectzone.DomainConnectImpl import (
    DomainConnect,
    HostRequired,
    InvalidData,
    InvalidSignature,
    InvalidTemplate,
    MissingParameter,
)

# Exception names a test case may expect, as in the compliance suite.
EXCEPTIONS = {
    "HostRequired":     HostRequired,
    "InvalidData":      InvalidData,
    "InvalidSignature": InvalidSignature,
    "InvalidTemplate":  InvalidTemplate,
    "MissingParameter": MissingParameter,
    "TypeError":        TypeError,
}

# Suite types whose cases this runner accepts.
SUITE_TYPES = ("template_test", "apply_template")

_SUITE_KEYS = {"version", "suite_type", "description", "tests"}
_CASE_KEYS = {"id", "description", "input", "expect"}
_INPUT_KEYS = {
    "provider_id", "service_id", "zone_records", "domain", "host", "params",
    "group_ids", "ignore_signature", "multi_aware", "unique_id",
    "qs", "sig", "key",
}
_EXPECT_KEYS = {"new_count", "delete_count", "records", "exception"}
_ZONE_RECORD_KEYS = {
    "type", "name", "data", "ttl",
    "priority", "protocol", "service", "weight", "port",
    "_dc",
}

# What a random _dc.id is replaced with before comparing (as in the compliance suite).
RANDOM_ID = "<test only: random>"


class TemplateTestResult(object):
    """
    The outcome of one template test case.

    :ivar test_id: The ``id`` of the test case.
    :ivar description: The ``description`` of the test case (or its id).
    :ivar passed: True when the actual result matches the expectation.
    :ivar problems: A list of human-readable differences (empty when passed).
    :ivar actual: What the template produced, in the ``expect`` format:
        ``new_count``, ``delete_count`` and ``records``, or ``exception``.
    """

    def __init__(self, test_id, description, passed, problems, actual):
        self.test_id = test_id
        self.description = description
        self.passed = passed
        self.problems = problems
        self.actual = actual


def _check_keys(mapping, allowed, context):
    """Raise ValueError if *mapping* is not a mapping or has a key not in *allowed*."""
    if not isinstance(mapping, dict):
        raise ValueError("{} is not a mapping".format(context))
    unknown = set(mapping) - allowed
    if unknown:
        raise ValueError("Unknown key(s) {} in {}".format(sorted(unknown), context))


def _validate_case(case, template):
    """Raise ValueError if *case* is malformed or names a template other than *template*."""
    _check_keys(case, _CASE_KEYS, "test case")
    if not case.get("id"):
        raise ValueError("Test case without an id")
    ctx = "test case {!r}".format(case["id"])
    inp = case.get("input")
    _check_keys(inp, _INPUT_KEYS, "input of {}".format(ctx))
    if not inp.get("domain"):
        raise ValueError("No domain in input of {}".format(ctx))
    exp = case.get("expect")
    _check_keys(exp, _EXPECT_KEYS, "expect of {}".format(ctx))
    if "exception" in exp and exp["exception"] not in EXCEPTIONS:
        raise ValueError("Unknown exception {!r} in expect of {}".format(exp["exception"], ctx))
    for field, records in (("input.zone_records", inp.get("zone_records")),
                           ("expect.records", exp.get("records"))):
        for i, record in enumerate(records or []):
            _check_keys(record, _ZONE_RECORD_KEYS, "{}[{}] of {}".format(field, i, ctx))
    for field, value in (("provider_id", template.get("providerId")),
                         ("service_id", template.get("serviceId"))):
        if field in inp and str(inp[field]).lower() != str(value).lower():
            raise ValueError("{} {!r} of {} does not match the template's {!r}".format(
                field, inp[field], ctx, value))


def _validate_suite(suite):
    """Raise ValueError if *suite* is malformed (cases are checked when they run)."""
    _check_keys(suite, _SUITE_KEYS, "suite")
    if suite.get("suite_type", SUITE_TYPES[0]) not in SUITE_TYPES:
        raise ValueError("Suite type {!r} is not one of {}".format(suite["suite_type"], SUITE_TYPES))
    if not isinstance(suite.get("tests"), list):
        raise ValueError("Suite has no list of tests")


def _record_key(record):
    """Sort key: the compliance suite's (type, name, ttl, data), then every field."""
    return (str(record.get("type", "")), str(record.get("name", "")), str(record.get("ttl", 0)),
            str(record.get("data", "")), json.dumps(record, sort_keys=True, default=str))


def _sorted_records(records):
    return sorted((dict(r) for r in records), key=_record_key)


def load_template_tests(path):
    """
    Load a template test suite from a JSON or YAML file.

    The file holds either a suite (a mapping with ``tests``, and optionally
    ``version``, ``suite_type`` and ``description``) or just the list of test cases.
    YAML files need PyYAML.

    :param path: Path to the suite file (``.json``, ``.yaml`` or ``.yml``).
    :type path: str

    :return: The suite, validated.
    :rtype: dict

    :raises: ValueError if the suite contains unknown keys or is malformed.
    """
    lower = path.lower()
    with open(path) as f:
        text = f.read()
    if lower.endswith(".json"):
        suite = json.loads(text)
    elif lower.endswith((".yaml", ".yml")):
        try:
            import yaml
        except ImportError:
            raise ValueError("Reading {} needs PyYAML (pip install PyYAML)".format(path))
        try:
            suite = yaml.safe_load(text)
        except yaml.YAMLError as e:
            raise ValueError("{} is not valid YAML: {}".format(path, e))
    else:
        raise ValueError("{} is not a .json, .yaml or .yml file".format(path))
    if isinstance(suite, list):
        suite = {"tests": suite}
    _validate_suite(suite)
    return suite


def run_template_test(template, case, redir_template_records=None):
    """
    Run one test case against a template.

    The case's ``input`` is passed to ``DomainConnect.apply_template``. Unlike
    there, ``ignore_signature`` defaults to true: a test case checks what the
    template does, and gives ``ignore_signature: false`` with ``qs``, ``sig``
    and ``key`` to check a signature too. ``provider_id`` and ``service_id`` are
    optional and, when given, must name *template*.

    :param template: The template.
    :type template: dict

    :param case: The test case (``id``, ``description``, ``input``, ``expect``).
    :type case: dict

    :param redir_template_records: Records used for REDIR301/REDIR302 (optional).
    :type redir_template_records: list

    :return: The outcome.
    :rtype: TemplateTestResult

    :raises: ValueError if the test case is malformed or names another template.
    """
    _validate_case(case, template)
    inp = copy.deepcopy(case["input"])
    exp = case["expect"]
    multi_aware = inp.get("multi_aware", False)
    unique_id = inp.get("unique_id")

    dc = DomainConnect(template=copy.deepcopy(template), redir_template_records=redir_template_records)
    try:
        new_recs, del_recs, final_recs = dc.apply_template(
            list(inp.get("zone_records") or []),
            inp["domain"],
            inp.get("host") or "",
            inp.get("params") or {},
            group_ids=inp.get("group_ids"),
            qs=inp.get("qs"),
            sig=inp.get("sig"),
            key=inp.get("key"),
            ignore_signature=inp.get("ignore_signature", True),
            multi_aware=multi_aware,
            unique_id=unique_id,
        )
    except Exception as e:  # any failure of the template is a result to compare
        actual = {"exception": type(e).__name__}
        detail = str(e)
    else:
        records = _sorted_records(final_recs)
        if multi_aware and unique_id is None:
            for r in records:
                if "_dc" in r and "id" in r["_dc"]:
                    r["_dc"] = dict(r["_dc"], id=RANDOM_ID)
        actual = {"new_count": len(new_recs), "delete_count": len(del_recs), "records": records}
        detail = ""

    problems = []
    if "exception" in exp:
        if actual.get("exception") != exp["exception"]:
            got = "{} ({})".format(actual["exception"], detail) if "exception" in actual else "no exception"
            problems.append("expected exception {}, got {}".format(exp["exception"], got))
    elif "exception" in actual:
        problems.append("unexpected exception {}: {}".format(actual["exception"], detail))
    else:
        for field in ("new_count", "delete_count"):
            if field in exp and exp[field] != actual[field]:
                problems.append("{}: expected {}, got {}".format(field, exp[field], actual[field]))
        if "records" in exp:
            expected = _sorted_records(exp["records"])
            if expected != actual["records"]:
                missing = [r for r in expected if r not in actual["records"]]
                extra = [r for r in actual["records"] if r not in expected]
                problems.append("records differ: missing {}, unexpected {}".format(
                    json.dumps(missing, sort_keys=True), json.dumps(extra, sort_keys=True)))

    return TemplateTestResult(case["id"], case.get("description") or case["id"], not problems, problems, actual)


def run_template_tests(template, suite, redir_template_records=None):
    """
    Run every test case of a suite against a template.

    :param template: The template.
    :type template: dict

    :param suite: The suite (a dict with ``tests``).
    :type suite: dict

    :param redir_template_records: Records used for REDIR301/REDIR302 (optional).
    :type redir_template_records: list

    :return: One result per test case, in suite order.
    :rtype: list(TemplateTestResult)

    :raises: ValueError if the suite or any test case is malformed, or two cases share an id.
    """
    _validate_suite(suite)
    ids = [case.get("id") if isinstance(case, dict) else None for case in suite["tests"]]
    for test_id in ids:
        if ids.count(test_id) > 1:
            raise ValueError("Duplicate test id {!r}".format(test_id))
    for case in suite["tests"]:
        _validate_case(case, template)
    return [run_template_test(template, case, redir_template_records) for case in suite["tests"]]


def main(argv=None):
    """
    Command line entry point:
    ``python -m domainconnectzone.templatetest TEMPLATE TESTS [--show]``

    :return: Exit code: 0 when every test case passed, 1 when any failed,
        2 on invalid input.
    :rtype: int
    """
    parser = argparse.ArgumentParser(
        prog="python -m domainconnectzone.templatetest",
        description="Run the test cases written for a Domain Connect template.")
    parser.add_argument("template", help="template file (JSON)")
    parser.add_argument("tests", help="test cases (JSON or YAML)")
    parser.add_argument("--show", action="store_true",
                        help="print what the template produced for every case")
    parser.add_argument("--redirect-ipv4", help="IPv4 address used for REDIR301/REDIR302 records")
    parser.add_argument("--redirect-ipv6", help="IPv6 address used for REDIR301/REDIR302 records")
    args = parser.parse_args(argv)

    redir = []
    if args.redirect_ipv4:
        redir.append({"type": "A", "pointsTo": args.redirect_ipv4, "ttl": 600})
    if args.redirect_ipv6:
        redir.append({"type": "AAAA", "pointsTo": args.redirect_ipv6, "ttl": 600})

    try:
        with open(args.template) as f:
            template = json.load(f)
        if not isinstance(template, dict):
            raise ValueError("{} is not a template".format(args.template))
        suite = load_template_tests(args.tests)
        results = run_template_tests(template, suite, redir or None)
    except (IOError, OSError, ValueError) as e:
        print("error: {}".format(e), file=sys.stderr)
        return 2

    for r in results:
        print("{} {} - {}".format("PASS" if r.passed else "FAIL", r.test_id, r.description))
        for p in r.problems:
            print("    {}".format(p))
        if args.show:
            for line in json.dumps(r.actual, indent=2, sort_keys=True).splitlines():
                print("    {}".format(line))
    failed = sum(1 for r in results if not r.passed)
    print("{} passed, {} failed".format(len(results) - failed, failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
