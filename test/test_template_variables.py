# coding=utf-8
"""
YAML-driven harness for template_variables suites.

The variables a caller has to supply to apply the given template records with
the given groupId parameter (draft-05 §9.1, §10.3): the variables of all
active records.  Built-in variables (domain, host, fqdn, @) are not listed.

expect.variables is compared as a set.

Python binding: get_records_variables(template_records, group).
"""
import unittest

from domainconnectzone.DomainConnectImpl import get_records_variables

try:
    from .harness_utils import (
        compliance_kwargs, inject_suite_sets, validate_case, validate_suites)
except ImportError:
    from harness_utils import (  # type: ignore[no-redef]
        compliance_kwargs, inject_suite_sets, validate_case, validate_suites)

SUITE_TYPE = "template_variables"
_INPUT_KEYS = {"template_records", "group_ids"}
_EXPECT_KEYS = {"variables"}
_BUILT_INS = {"domain", "host", "fqdn", "group"}


def _validate(case, ctx):
    validate_case(case, _INPUT_KEYS, _EXPECT_KEYS, ctx)


def _make_test(case, mode):
    inp, exp = case["input"], case["expect"]
    title = case.get("description", case["id"])

    def test_fn(self):
        args = [inp["template_records"]]
        if inp.get("group_ids"):
            args.append(inp["group_ids"])
        kwargs = compliance_kwargs(get_records_variables, mode)
        result = set(get_records_variables(*args, **kwargs)) - _BUILT_INS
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
