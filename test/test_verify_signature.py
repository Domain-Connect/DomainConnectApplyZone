# coding=utf-8
"""
YAML-driven harness for verify_signature suites.

Signature verification of the synchronous flow (draft-05 Section 8.3.4):
input.query_string is the received query string with sig and key; the
signature over it minus sig and key is checked with the public key published
at {key}.{sync_pub_key_domain}.  DNS answers come from input.dns.

expect.valid: true  -> the signature verifies
expect.valid: false -> verification fails (Python: InvalidSignature)

Python binding: domainconnectzone.v2.DomainConnect.verify_sig(query_string);
each case also runs the deprecated DomainConnect.verify_sig(qs, sig, key)
with the query string split by qsutil (issue #130).
"""
import unittest
import warnings

from domainconnectzone import DomainConnect, InvalidSignature, v2
from domainconnectzone.qsutil import _split_signed_query_string

try:
    from .harness_utils import (
        STRICT_DIR, inject_tests, mock_dns, validate_case, validate_suites)
except ImportError:
    from harness_utils import (  # type: ignore[no-redef]
        STRICT_DIR, inject_tests, mock_dns, validate_case, validate_suites)

try:
    from .compliance_utils import inject_compliance_simple
except ImportError:
    from compliance_utils import inject_compliance_simple  # type: ignore[no-redef]

SUITE_TYPE = "verify_signature"
_INPUT_KEYS = {"sync_pub_key_domain", "dns", "query_string"}
_EXPECT_KEYS = {"valid"}


def _validate(case, ctx):
    validate_case(case, _INPUT_KEYS, _EXPECT_KEYS, ctx)
    if not isinstance(case["expect"].get("valid"), bool):
        raise ValueError("{}: expect.valid must be true or false".format(ctx))


def _make_test(case):
    inp, exp = case["input"], case["expect"]
    title = case.get("description", case["id"])

    def test_fn(self):
        template = {"providerId": "example.org", "serviceId": "sig",
                    "syncPubKeyDomain": inp["sync_pub_key_domain"]}
        query_string = inp["query_string"]

        def v2_call():
            v2.DomainConnect(template=template).verify_sig(query_string)

        def legacy_call():
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                dc = DomainConnect(template=template)
            dc.verify_sig(*_split_signed_query_string(query_string))

        for name, call in (("v2", v2_call), ("legacy", legacy_call)):
            with self.subTest(api=name), mock_dns(inp.get("dns")):
                if exp["valid"]:
                    call()
                else:
                    with self.assertRaises(InvalidSignature, msg=title):
                        call()

    test_fn.__doc__ = title
    return test_fn


class VerifySignatureTests(unittest.TestCase):
    """Signature verification tests loaded from *.yaml suites."""


validate_suites(SUITE_TYPE, _validate)
inject_tests(VerifySignatureTests, SUITE_TYPE, STRICT_DIR, _make_test)
inject_compliance_simple(VerifySignatureTests, SUITE_TYPE, _make_test, _validate)  # compliance/, #121

if __name__ == "__main__":
    unittest.main()
