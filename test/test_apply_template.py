# coding=utf-8
"""
YAML-driven compliance test harness for apply_template tests.

Scans test_definitions/standard-strict/ and test_definitions/legacy/ for
*.yaml files whose top-level `suite_type` is "apply_template", and synthesises
one unittest.TestCase method per test case: the standard-strict set into
ApplyTemplateTests (run with compliance_mode "standard-strict"), the legacy set into
LegacyApplyTemplateTests (run with compliance_mode "legacy").

Usage
-----
    pytest test/test_apply_template.py -v
    pytest test/test_apply_template.py::ApplyTemplateTests::test_template_apply_basic -v
"""
import os
import unittest

from domainconnectzone import DomainConnect

try:
    from .harness_utils import (
        EXCEPTION_MAP, SUITE_DIRS, inject_suite_sets,
        load_suites, mock_dns, normalise_random_ids, sorted_records,
        TEMPLATE_DIR, validate_common_case,
    )
except ImportError:
    from harness_utils import (  # type: ignore[no-redef]
        EXCEPTION_MAP, SUITE_DIRS, inject_suite_sets,
        load_suites, mock_dns, normalise_random_ids, sorted_records,
        TEMPLATE_DIR, validate_common_case,
    )

try:
    from .compliance_utils import inject_compliance
except ImportError:
    from compliance_utils import inject_compliance  # type: ignore[no-redef]

_DIR = os.path.dirname(os.path.realpath(__file__))

# Redirect records injected for all apply_template tests.
_REDIR_TEMPLATE_RECORDS = [
    {"type": "A",    "pointsTo": "127.0.0.1", "ttl": 600},
    {"type": "AAAA", "pointsTo": "::1",        "ttl": 600},
]

# ---------------------------------------------------------------------------
# apply_template-specific allowed input keys
# ---------------------------------------------------------------------------
_INPUT_KEYS = {
    "provider_id", "service_id", "zone_records", "domain", "host", "params",
    "group_ids", "ignore_signature", "multi_aware", "unique_id",
    "qs", "sig", "key",
    # draft-05 additions, all optional and passed only when present:
    "template",               # inline template instead of provider_id/service_id
    "mode",                   # apply_template mode: sync / async (D1, #65)
    "ttl_policy",             # DomainConnect constructor TTL policy (D3, #72)
    "understood_extensions",  # DomainConnect constructor, for "crit" (D8, #63)
    "dns",                    # TXT answers for the public key lookup (mocked)
}

# Optional DomainConnect constructor / apply_template keyword arguments.
_OPTIONAL_CTOR_KWARGS  = ("ttl_policy", "understood_extensions")
_OPTIONAL_APPLY_KWARGS = ("mode",)


# ---------------------------------------------------------------------------
# Suite validation
# ---------------------------------------------------------------------------
def _validate_suite(suite, path):
    for case in suite.get("tests", []):
        ctx = "test case {!r} in {!r}".format(case.get("id", "?"), path)
        inp = case.get("input", {})
        validate_common_case(case, inp, ctx, _INPUT_KEYS)
        if ("template" in inp) == ("provider_id" in inp or "service_id" in inp):
            raise ValueError(
                "{}: give either template or provider_id/service_id".format(ctx))


# ---------------------------------------------------------------------------
# Test factory
# ---------------------------------------------------------------------------
def _make_test(case, mode):
    """Return a test method that exercises DomainConnect.apply_template."""
    inp = case["input"]
    exp = case["expect"]
    title = case.get("description", case["id"])

    expected_exception = EXCEPTION_MAP.get(exp.get("exception"))
    expected_records = exp.get("records")
    new_count = exp.get("new_count")
    delete_count = exp.get("delete_count")

    multi_aware = inp.get("multi_aware", False)
    unique_id   = inp.get("unique_id")

    def test_fn(self):
        if "dns" in inp:
            with mock_dns(inp["dns"]):
                _run(self)
        else:
            _run(self)

    def _run(self):
        ctor_kwargs = {"redir_template_records": _REDIR_TEMPLATE_RECORDS}
        for name in _OPTIONAL_CTOR_KWARGS:
            if name in inp:
                ctor_kwargs[name] = inp[name]
        ctor_kwargs["compliance_mode"] = mode
        if "template" in inp:
            dc = DomainConnect(template=inp["template"], **ctor_kwargs)
        else:
            dc = DomainConnect(
                inp["provider_id"],
                inp["service_id"],
                TEMPLATE_DIR,
                **ctor_kwargs
            )

        zone_records = list(inp.get("zone_records") or [])

        apply_kwargs = {
            "group_ids":        inp.get("group_ids"),
            "qs":               inp.get("qs"),
            "sig":              inp.get("sig"),
            "key":              inp.get("key"),
            "ignore_signature": inp.get("ignore_signature", False),
            "multi_aware":      multi_aware,
            "unique_id":        unique_id,
        }
        for name in _OPTIONAL_APPLY_KWARGS:
            if name in inp:
                apply_kwargs[name] = inp[name]

        if expected_exception is not None:
            with self.assertRaises(expected_exception, msg=title):
                dc.apply_template(
                    zone_records,
                    inp["domain"],
                    inp.get("host") or "",
                    inp.get("params") or {},
                    **apply_kwargs,
                )
            return

        new_recs, del_recs, final_recs = dc.apply_template(
            zone_records,
            inp["domain"],
            inp.get("host") or "",
            inp.get("params") or {},
            **apply_kwargs,
        )

        # Normalise random _dc.id / _dc2[].id values when no unique_id was
        # supplied.
        if multi_aware and unique_id is None and final_recs is not None:
            normalise_random_ids(final_recs)

        if new_count is not None:
            self.assertEqual(len(new_recs), new_count, title)
        if delete_count is not None:
            self.assertEqual(len(del_recs), delete_count, title)
        if expected_records is not None:
            self.assertEqual(
                sorted_records(final_recs),
                sorted_records(expected_records),
                title,
            )

    test_fn.__name__ = "test_" + case["id"]
    test_fn.__doc__ = title
    return test_fn


# ---------------------------------------------------------------------------
# Load suites, validate, and inject tests
# ---------------------------------------------------------------------------
class ApplyTemplateTests(unittest.TestCase):
    """apply_template, standard-strict set (compliance_mode "standard-strict")."""


class LegacyApplyTemplateTests(unittest.TestCase):
    """apply_template, legacy set (compliance_mode "legacy")."""


for _dir in SUITE_DIRS.values():
    for _path, _suite in load_suites(_dir, "apply_template"):
        _validate_suite(_suite, _path)

inject_suite_sets(ApplyTemplateTests, LegacyApplyTemplateTests,
                  "apply_template", _make_test)

# Compliance suite (compliance/apply, binding apply_template, #121).
inject_compliance(ApplyTemplateTests, LegacyApplyTemplateTests, "apply", "apply_template")


if __name__ == "__main__":
    unittest.main()
