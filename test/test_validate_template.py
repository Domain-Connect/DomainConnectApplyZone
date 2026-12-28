# coding=utf-8
"""
YAML-driven harness for validate_template suites.

Syntax validation of a template definition (draft-05 Section 3, Section 6), without any
external JSON schema.

expect.valid: true  -> the template is accepted
expect.valid: false -> the template is rejected (Python: InvalidTemplate,
                       #81 decision Q10)

Python binding: DomainConnectTemplates.validate_template, on a template
directory that has no template.schema.
"""
import shutil
import tempfile
import unittest

from domainconnectzone import DomainConnectTemplates, InvalidTemplate

try:
    from .harness_utils import STRICT_DIR, inject_tests, validate_case, validate_suites
except ImportError:
    from harness_utils import (  # type: ignore[no-redef]
        STRICT_DIR, inject_tests, validate_case, validate_suites)

try:
    from .compliance_utils import inject_compliance_simple
except ImportError:
    from compliance_utils import inject_compliance_simple  # type: ignore[no-redef]

SUITE_TYPE = "validate_template"
_INPUT_KEYS = {"template", "understood_extensions"}  # D8, #63
_EXPECT_KEYS = {"valid"}


def _validate(case, ctx):
    validate_case(case, _INPUT_KEYS, _EXPECT_KEYS, ctx)
    if not isinstance(case["expect"].get("valid"), bool):
        raise ValueError("{}: expect.valid must be true or false".format(ctx))


def _make_test(case):
    inp, exp = case["input"], case["expect"]
    title = case.get("description", case["id"])

    kwargs = {}
    if "understood_extensions" in inp:
        kwargs["understood_extensions"] = inp["understood_extensions"]

    def test_fn(self):
        if exp["valid"]:
            self.validator.validate_template(inp["template"], **kwargs)
        else:
            with self.assertRaises(InvalidTemplate, msg=title):
                self.validator.validate_template(inp["template"], **kwargs)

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
inject_tests(ValidateTemplateTests, SUITE_TYPE, STRICT_DIR, _make_test)
inject_compliance_simple(ValidateTemplateTests, SUITE_TYPE, _make_test, _validate)  # compliance/, #121

if __name__ == "__main__":
    unittest.main()
