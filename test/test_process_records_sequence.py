# coding=utf-8
"""
YAML-driven harness for process_records_sequence suites.

A sequence applies several templates one after the other to the same zone:
the final zone of one step is the input zone of the next.  This covers
behaviour that spans template instances (re-apply, removal of a conflicting
instance, shared records, SPF merging) without fixing the form of the
ownership metadata stored in between.

Records are compared without ownership metadata (fields starting with "_"),
unless the step sets ``compare_ownership: true``.  An SPF record's terms are
compared as a set.  A step may also give the v2 result (``created``,
``deleted``, ``changed``, #130) or ``new_count`` / ``delete_count``; the
deprecated (legacy) API is checked by counts only.

Python binding: process_records.
"""
import copy
import unittest

from domainconnectzone import process_records_v2


try:
    from .harness_utils import (
        EXCEPTION_MAP, STRICT, api_process_records, check_changes, check_keys,
        inject_suite_sets, sorted_records, validate_suites, validate_zone_record)
except ImportError:
    from harness_utils import (  # type: ignore[no-redef]
        EXCEPTION_MAP, STRICT, api_process_records, check_changes, check_keys,
        inject_suite_sets, sorted_records, validate_suites, validate_zone_record)

try:
    from .compliance_utils import inject_compliance
except ImportError:
    from compliance_utils import inject_compliance  # type: ignore[no-redef]

SUITE_TYPE = "process_records_sequence"
_CASE_KEYS = {"id", "description", "input"}
_INPUT_KEYS = {"domain", "zone_records", "steps"}
_STEP_KEYS = {
    "template_records", "host", "params", "group_ids",
    "multi_aware", "multi_instance", "provider_id", "service_id", "unique_id",
    "redirect_records", "expect",
}
_STEP_EXPECT_KEYS = {"exception", "zone_unchanged", "records", "contains", "spf_terms",
                     "created", "deleted", "changed", "new_count", "delete_count",
                     "compare_ownership"}


def _validate(case, ctx):
    check_keys(case, _CASE_KEYS, ctx)
    inp = case["input"]
    check_keys(inp, _INPUT_KEYS, "input of {}".format(ctx))
    for i, rec in enumerate(inp.get("zone_records") or []):
        validate_zone_record(rec, "zone_records[{}] of {}".format(i, ctx))
    for n, step in enumerate(inp["steps"]):
        sctx = "steps[{}] of {}".format(n, ctx)
        check_keys(step, _STEP_KEYS, sctx)
        exp = step.get("expect") or {}
        check_keys(exp, _STEP_EXPECT_KEYS, "expect of " + sctx)
        if "zone_unchanged" in exp and "exception" not in exp:
            raise ValueError("{}: zone_unchanged needs exception".format(sctx))
        for key in ("records", "contains"):
            for i, rec in enumerate(exp.get(key) or []):
                validate_zone_record(rec, "expect.{}[{}] of {}".format(key, i, sctx))


def _spf_canon(rec):
    """*rec* with the terms of an SPF record in sorted order."""
    data = rec.get("data")
    if rec.get("type", "").upper() == "TXT" and isinstance(data, str) and \
            (data.lower() == "v=spf1" or data.lower().startswith("v=spf1 ")):
        terms = data.split()
        rec = dict(rec, data=" ".join([terms[0]] + sorted(terms[1:])))
    return rec


def _strip(records, private=False):
    return sorted_records([_spf_canon({k: v for k, v in r.items()
                                       if private or not k.startswith("_")})
                           for r in records])


def _spf_terms(zone, name):
    spf = [r for r in zone if r["type"] == "TXT" and r["name"] == name
           and r["data"].lower().startswith("v=spf1")]
    if not spf:
        return None
    if len(spf) > 1:
        return "more than one SPF record: {}".format(spf)
    return set(spf[0]["data"].split()[1:])


def _make_test(case, mode):
    inp = case["input"]
    title = case.get("description", case["id"])

    def test_fn(self):
        zone = list(inp.get("zone_records") or [])
        for n, step in enumerate(inp["steps"]):
            msg = "{} (step {})".format(title, n + 1)
            exp = step.get("expect") or {}
            args = (step["template_records"], zone, inp["domain"],
                    step.get("host", ""), step.get("params") or {},
                    step.get("group_ids") or ())
            kwargs = {
                "multi_aware":    step.get("multi_aware", False),
                "multi_instance": step.get("multi_instance", False),
                "provider_id":    step.get("provider_id"),
                "service_id":     step.get("service_id"),
                "unique_id":      step.get("unique_id"),
                "redirect_records": step.get("redirect_records"),
            }
            if "exception" in exp:
                before = copy.deepcopy(zone)
                with self.assertRaises(EXCEPTION_MAP[exp["exception"]], msg=msg):
                    api_process_records(mode, *args, **kwargs)
                if exp.get("zone_unchanged"):
                    self.assertEqual(zone, before, msg)
                zone = before
                continue
            outcome = process_records_v2(*args, **kwargs) if mode == STRICT \
                else api_process_records(mode, *args, **kwargs)
            private = exp.get("compare_ownership", False)
            check_changes(self, exp, outcome, mode, msg, private=private, canon=_spf_canon)
            zone = outcome.final if mode == STRICT else outcome[2]
            if "records" in exp:
                self.assertEqual(_strip(zone, private), _strip(exp["records"], private), msg)
            for rec in exp.get("contains") or []:
                self.assertIn(_strip([rec])[0], _strip(zone), msg)
            for name, terms in (exp.get("spf_terms") or {}).items():
                self.assertEqual(_spf_terms(zone, name), set(terms), msg)

    test_fn.__doc__ = title
    return test_fn


class ProcessRecordsSequenceTests(unittest.TestCase):
    """Multi-step process_records tests, standard-strict set."""


class LegacyProcessRecordsSequenceTests(unittest.TestCase):
    """Multi-step process_records tests, legacy set."""


validate_suites(SUITE_TYPE, _validate)
inject_suite_sets(ProcessRecordsSequenceTests, LegacyProcessRecordsSequenceTests,
                  SUITE_TYPE, _make_test)

# Compliance suite (compliance/apply_sequence, #121).
inject_compliance(ProcessRecordsSequenceTests, LegacyProcessRecordsSequenceTests, "apply_sequence")

if __name__ == "__main__":
    unittest.main()
