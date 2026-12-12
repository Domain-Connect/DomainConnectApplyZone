# coding=utf-8
"""
YAML-driven harness for public_key suites.

Assembling the public key from the TXT records published at
{key}.{syncPubKeyDomain} (draft-05 §6.4).  Each record is given as a list of
character-strings, as a DNS answer delivers them.

expect.key is the assembled key material (base64, without PEM armour), or
null when the records do not yield a usable key.

Python binding: sigutil.get_publickey (returns a PEM string or None).
"""
import unittest

from domainconnectzone.sigutil import get_publickey

try:
    from .harness_utils import (
        DEFINITIONS_DIR, inject_tests, mock_dns, validate_case, validate_suites)
except ImportError:
    from harness_utils import (  # type: ignore[no-redef]
        DEFINITIONS_DIR, inject_tests, mock_dns, validate_case, validate_suites)

SUITE_TYPE = "public_key"
_INPUT_KEYS = {"txt_records"}
_EXPECT_KEYS = {"key"}
_NAME = "_dck1.keys.example.net"


def _validate(case, ctx):
    validate_case(case, _INPUT_KEYS, _EXPECT_KEYS, ctx)
    if "key" not in case["expect"]:
        raise ValueError("{}: expect.key is required (null for no key)".format(ctx))


def _key_material(pem):
    if pem is None:
        return None
    return "".join(line for line in pem.strip().splitlines() if not line.startswith("-----"))


def _make_test(case):
    inp, exp = case["input"], case["expect"]
    title = case.get("description", case["id"])

    def test_fn(self):
        with mock_dns({_NAME: inp["txt_records"]}):
            result = get_publickey(_NAME)
        self.assertEqual(_key_material(result), exp["key"], title)

    test_fn.__doc__ = title
    return test_fn


class PublicKeyTests(unittest.TestCase):
    """Public key assembly tests loaded from *.yaml suites."""


validate_suites(SUITE_TYPE, _validate)
inject_tests(PublicKeyTests, SUITE_TYPE, DEFINITIONS_DIR, _make_test)

if __name__ == "__main__":
    unittest.main()
