# coding=utf-8
"""
YAML-driven harness for query_string suites.

Query-string handling of the asynchronous flow (draft-05 Section 8.3.2, Section 8.3.4):
"parse" turns a raw query string into parameter name/value pairs, "filter"
removes parameters from the raw string without re-encoding (the signing input).

expect.invalid: true -> the query string is rejected (Python: InvalidData)

Python binding: qsutil.qs2dict and qsutil.qsfilter.
"""
import unittest

from domainconnectzone import InvalidData
from domainconnectzone.qsutil import qs2dict, qsfilter

try:
    from .harness_utils import STRICT_DIR, inject_tests, validate_case, validate_suites
except ImportError:
    from harness_utils import (  # type: ignore[no-redef]
        STRICT_DIR, inject_tests, validate_case, validate_suites)

SUITE_TYPE = "query_string"
_INPUT_KEYS = {"operation", "qs", "filter"}
_EXPECT_KEYS = {"params", "filtered", "invalid"}


def _validate(case, ctx):
    validate_case(case, _INPUT_KEYS, _EXPECT_KEYS, ctx)
    op = case["input"].get("operation")
    want = {"parse": "params", "filter": "filtered"}.get(op)
    if want is None:
        raise ValueError("{}: operation must be parse or filter".format(ctx))
    if case["expect"] == {"invalid": True}:
        return
    if set(case["expect"]) != {want}:
        raise ValueError("{}: operation parse expects params, filter expects filtered, "
                         "or invalid: true".format(ctx))


def _make_test(case):
    inp, exp = case["input"], case["expect"]
    title = case.get("description", case["id"])

    def test_fn(self):
        kwargs = {"filter_items": inp["filter"]} if "filter" in inp else {}
        if exp.get("invalid"):
            fn = qs2dict if inp["operation"] == "parse" else qsfilter
            with self.assertRaises(InvalidData, msg=title):
                fn(inp["qs"], **kwargs)
        elif inp["operation"] == "parse":
            self.assertEqual(qs2dict(inp["qs"], **kwargs), exp["params"], title)
        else:
            self.assertEqual(qsfilter(inp["qs"], **kwargs), exp["filtered"], title)

    test_fn.__doc__ = title
    return test_fn


class QueryStringTests(unittest.TestCase):
    """Query-string tests loaded from *.yaml suites."""


validate_suites(SUITE_TYPE, _validate)
inject_tests(QueryStringTests, SUITE_TYPE, STRICT_DIR, _make_test)

if __name__ == "__main__":
    unittest.main()
