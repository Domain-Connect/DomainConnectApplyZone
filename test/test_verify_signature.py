# coding=utf-8
"""
YAML-driven harness for verify_signature suites.

Signature verification of the synchronous flow (draft-05 §8.3.4): the
signature `sig` over the query string `qs` is checked with the public key
published at {key}.{sync_pub_key_domain}.  DNS answers come from input.dns.

expect.valid: true  -> the signature verifies
expect.valid: false -> verification fails (Python: InvalidSignature)

Python binding: DomainConnect.verify_sig.
"""
import unittest

from domainconnectzone import DomainConnect, InvalidSignature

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
_INPUT_KEYS = {"sync_pub_key_domain", "dns", "qs", "sig", "key"}
_EXPECT_KEYS = {"valid"}


def _validate(case, ctx):
    validate_case(case, _INPUT_KEYS, _EXPECT_KEYS, ctx)
    if not isinstance(case["expect"].get("valid"), bool):
        raise ValueError("{}: expect.valid must be true or false".format(ctx))


def _make_test(case):
    inp, exp = case["input"], case["expect"]
    title = case.get("description", case["id"])

    def test_fn(self):
        dc = DomainConnect(template={"providerId": "example.org", "serviceId": "sig",
                                     "syncPubKeyDomain": inp["sync_pub_key_domain"]})
        with mock_dns(inp.get("dns")):
            if exp["valid"]:
                dc.verify_sig(inp.get("qs"), inp.get("sig"), inp.get("key"))
            else:
                with self.assertRaises(InvalidSignature, msg=title):
                    dc.verify_sig(inp.get("qs"), inp.get("sig"), inp.get("key"))

    test_fn.__doc__ = title
    return test_fn


class VerifySignatureTests(unittest.TestCase):
    """Signature verification tests loaded from *.yaml suites."""


validate_suites(SUITE_TYPE, _validate)
inject_tests(VerifySignatureTests, SUITE_TYPE, STRICT_DIR, _make_test)
inject_compliance_simple(VerifySignatureTests, SUITE_TYPE, _make_test, _validate)  # compliance/, #121

if __name__ == "__main__":
    unittest.main()
