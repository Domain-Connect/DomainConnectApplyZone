# coding=utf-8
"""
YAML-driven compliance test harness for process_records tests.

Scans test_definitions/standard-strict/ and test_definitions/legacy/ for
*.yaml files whose top-level `suite_type` is "process_records", and synthesises
one unittest.TestCase method per test case: the standard-strict set into
ProcessRecordsTests (run with the v2 API), the legacy set into
LegacyProcessRecordsTests (run with the deprecated legacy API).

Usage
-----
    pytest test/test_process_records.py -v
    pytest test/test_process_records.py::ProcessRecordsTests::test_cname_delete -v
"""
import os
import unittest
import warnings

from domainconnectzone import process_records, process_records_v2


try:
    from .harness_utils import (
        EXCEPTION_MAP, LEGACY, STRICT, SUITE_DIRS, check_changes, check_keys,
        inject_suite_sets, load_suites, sorted_records, validate_common_case,
    )
except ImportError:
    from harness_utils import (  # type: ignore[no-redef]
        EXCEPTION_MAP, LEGACY, STRICT, SUITE_DIRS, check_changes, check_keys,
        inject_suite_sets, load_suites, sorted_records, validate_common_case,
    )

try:
    from .compliance_utils import inject_compliance
except ImportError:
    from compliance_utils import inject_compliance  # type: ignore[no-redef]

_DIR = os.path.dirname(os.path.realpath(__file__))

# ---------------------------------------------------------------------------
# process_records-specific allowed input keys and template record keys
# ---------------------------------------------------------------------------
_INPUT_KEYS = {
    "zone_records", "template_records", "domain", "host", "params",
    "group_ids", "multi_aware", "multi_instance",
    "provider_id", "service_id", "unique_id", "redirect_records",
    # draft-05: optional TTL policy (D3, #72) and caller-declared extension
    # names understood for "crit" (D8, #63).  Passed only when present.
    "ttl_policy", "understood_extensions",
}

# Optional process_records keyword arguments that are passed only when the
# test case sets them, so existing cases do not depend on them.
_OPTIONAL_KWARGS = ("ttl_policy", "understood_extensions")

_TEMPLATE_RECORD_KEYS = {
    "type", "host", "ttl", "groupId", "essential",
    # A/AAAA/CNAME/NS/MX
    "pointsTo", "priority",
    # TXT
    "data", "txtConflictMatchingMode", "txtConflictMatchingPrefix",
    # SRV
    "name", "target", "protocol", "service", "weight", "port",
    # SPFM
    "spfRules",
    # REDIR301/REDIR302
    "target",
    # draft-05 must-understand marker (#63)
    "crit",
}


def _check_template_record_keys(rec, context):
    """
    Like check_keys, but also allow vendor fields ("vnd." prefix, §6.2.1) and
    fields the record itself lists in "crit" (deliberately unknown fields).
    """
    crit = rec.get("crit") if isinstance(rec.get("crit"), list) else []
    check_keys({k: v for k, v in rec.items()
                if not k.startswith("vnd.") and k not in crit},
               _TEMPLATE_RECORD_KEYS, context)


# ---------------------------------------------------------------------------
# Suite validation
# ---------------------------------------------------------------------------
def _validate_suite(suite, path):
    for case in suite.get("tests", []):
        ctx = "test case {!r} in {!r}".format(case.get("id", "?"), path)
        inp = case.get("input", {})
        validate_common_case(case, inp, ctx, _INPUT_KEYS)
        for i, rec in enumerate(inp.get("template_records") or []):
            _check_template_record_keys(
                rec, "template_records[{}] of {}".format(i, ctx))
        for i, rec in enumerate(inp.get("redirect_records") or []):
            check_keys(rec, _TEMPLATE_RECORD_KEYS,
                       "redirect_records[{}] of {}".format(i, ctx))


def _legacy_process_records(*args, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        return process_records(*args, **kwargs)


# ---------------------------------------------------------------------------
# Test factory
# ---------------------------------------------------------------------------
def _strip_private(records):
    return [{k: v for k, v in r.items() if not k.startswith("_")} for r in records]


def _make_test(case, mode):
    """Return a test method that exercises process_records in compliance *mode*."""
    inp = case["input"]
    exp = case["expect"]
    title = case.get("description", case["id"])

    expected_exception = EXCEPTION_MAP.get(exp.get("exception"))
    expected_records = exp.get("records")

    call = process_records_v2 if mode == STRICT else _legacy_process_records

    def test_fn(self):
        kwargs = {
            "multi_aware":      inp.get("multi_aware", False),
            "multi_instance":   inp.get("multi_instance", False),
            "provider_id":      inp.get("provider_id"),
            "service_id":       inp.get("service_id"),
            "unique_id":        inp.get("unique_id"),
            "redirect_records": inp.get("redirect_records"),
            "group_ids":        inp.get("group_ids") or (),
        }
        for name in _OPTIONAL_KWARGS:
            if name in inp:
                kwargs[name] = inp[name]

        zone_records = list(inp.get("zone_records") or [])

        if expected_exception is not None:
            with self.assertRaises(expected_exception, msg=title):
                call(
                    inp["template_records"],
                    zone_records,
                    inp["domain"],
                    inp.get("host", ""),
                    inp.get("params") or {},
                    **kwargs,
                )
            return

        outcome = call(
            inp["template_records"],
            zone_records,
            inp["domain"],
            inp.get("host", ""),
            inp.get("params") or {},
            **kwargs,
        )
        final_recs = outcome[2] if mode == LEGACY else outcome.final
        # compare_ownership: false (#130) compares records without "_" fields
        private = exp.get("compare_ownership", True)
        check_changes(self, exp, outcome, mode, title, private=private)
        if expected_records is not None:
            got, want = final_recs, expected_records
            if not private:
                got, want = _strip_private(got), _strip_private(want)
            self.assertEqual(sorted_records(got), sorted_records(want), title)

    test_fn.__name__ = "test_" + case["id"]
    test_fn.__doc__ = title
    return test_fn


# ---------------------------------------------------------------------------
# Load suites, validate, and inject tests
# ---------------------------------------------------------------------------
class ProcessRecordsTests(unittest.TestCase):
    """process_records, standard-strict set (v2 API)."""


class LegacyProcessRecordsTests(unittest.TestCase):
    """process_records, legacy set (deprecated legacy API)."""


for _dir in SUITE_DIRS.values():
    for _path, _suite in load_suites(_dir, "process_records"):
        _validate_suite(_suite, _path)

inject_suite_sets(ProcessRecordsTests, LegacyProcessRecordsTests,
                  "process_records", _make_test)

# Compliance suite (compliance/apply, binding process_records, #121).
inject_compliance(ProcessRecordsTests, LegacyProcessRecordsTests, "apply", "process_records")


if __name__ == "__main__":
    unittest.main()
