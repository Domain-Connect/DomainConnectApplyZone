# coding=utf-8
"""
YAML-driven harness for validate_template suites.

Syntax validation of a template definition (draft-05 §3, §6), without any
external JSON schema.

expect.valid: true  -> the template is accepted
expect.valid: false -> the template is rejected (Python: InvalidTemplate or
                       InvalidData)

Python binding: DomainConnectTemplates.validate_template, on a template
directory that has no template.schema.
"""
import shutil
import tempfile
import unittest

from domainconnectzone import DomainConnectTemplates, InvalidData, InvalidTemplate

try:
    from .harness_utils import DEFINITIONS_DIR, inject_tests, validate_case, validate_suites
except ImportError:
    from harness_utils import (  # type: ignore[no-redef]
        DEFINITIONS_DIR, inject_tests, validate_case, validate_suites)

SUITE_TYPE = "validate_template"
_INPUT_KEYS = {"template"}
_EXPECT_KEYS = {"valid"}


def _validate(case, ctx):
    validate_case(case, _INPUT_KEYS, _EXPECT_KEYS, ctx)
    if not isinstance(case["expect"].get("valid"), bool):
        raise ValueError("{}: expect.valid must be true or false".format(ctx))


def _make_test(case):
    inp, exp = case["input"], case["expect"]
    title = case.get("description", case["id"])

    def test_fn(self):
        if exp["valid"]:
            self.validator.validate_template(inp["template"])
        else:
            with self.assertRaises((InvalidTemplate, InvalidData), msg=title):
                self.validator.validate_template(inp["template"])

    test_fn.__doc__ = title
    return test_fn


class ValidateTemplateTests(unittest.TestCase):
    """Template validation tests loaded from *.yaml suites."""

    @classmethod
    def setUpClass(cls):
        cls._dir = tempfile.mkdtemp()
        cls.validator = DomainConnectTemplates(cls._dir)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls._dir, ignore_errors=True)


validate_suites(SUITE_TYPE, _validate)
inject_tests(ValidateTemplateTests, SUITE_TYPE, DEFINITIONS_DIR, _make_test)

if __name__ == "__main__":
    unittest.main()
