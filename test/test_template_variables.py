# coding=utf-8
"""
YAML-driven harness for template_variables suites.

The variables a caller has to supply to apply the given template records with
the given groupId parameter (draft-05 Section 9.1, Section 10.3): the variables of all
active records.  Built-in variables (domain, host, fqdn, @) are not listed.

expect.variables is compared as a set.  expect.exception names an exception
the call must raise instead (see harness_utils.EXCEPTION_MAP).

Python binding: domainconnectzone.v2.get_records_variables(template_records, group) for the
standard-strict set, the deprecated get_records_variables for the legacy set
(issue #130).
"""
import unittest


try:
    from .harness_utils import (
        EXCEPTION_MAP, api_get_records_variables, inject_suite_sets, validate_case,
        validate_suites)
except ImportError:
    from harness_utils import (  # type: ignore[no-redef]
        EXCEPTION_MAP, api_get_records_variables, inject_suite_sets, validate_case,
        validate_suites)

SUITE_TYPE = "template_variables"
_INPUT_KEYS = {"template_records", "group_ids"}
_EXPECT_KEYS = {"variables", "exception"}
_BUILT_INS = {"domain", "host", "fqdn", "group"}


def _validate(case, ctx):
    validate_case(case, _INPUT_KEYS, _EXPECT_KEYS, ctx)
    exp = case.get("expect") or {}
    if ("variables" in exp) == ("exception" in exp):
        raise ValueError("{}: expect needs exactly one of variables, "
                         "exception".format(ctx))
    if "exception" in exp and exp["exception"] not in EXCEPTION_MAP:
        raise ValueError("{}: unknown exception {}".format(
            ctx, exp["exception"]))


def _make_test(case, mode):
    inp, exp = case["input"], case["expect"]
    title = case.get("description", case["id"])

    def test_fn(self):
        args = [inp["template_records"]]
        if inp.get("group_ids"):
            args.append(inp["group_ids"])
        if "exception" in exp:
            with self.assertRaises(EXCEPTION_MAP[exp["exception"]], msg=title):
                api_get_records_variables(mode, *args)
            return
        result = set(api_get_records_variables(mode, *args)) - _BUILT_INS
        self.assertEqual(result, set(exp["variables"]), title)

    test_fn.__doc__ = title
    return test_fn


class TemplateVariablesTests(unittest.TestCase):
    """Template variable extraction tests, standard-strict set."""


class LegacyTemplateVariablesTests(unittest.TestCase):
    """Template variable extraction tests, legacy set."""


validate_suites(SUITE_TYPE, _validate)
inject_suite_sets(TemplateVariablesTests, LegacyTemplateVariablesTests,
                  SUITE_TYPE, _make_test)

if __name__ == "__main__":
    unittest.main()
