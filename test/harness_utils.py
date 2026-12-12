# coding=utf-8
"""
Shared utilities for the YAML-driven compliance test harnesses.

Used by all YAML harnesses (test_process_records.py, test_apply_template.py,
...).

The YAML suites live in two sets:
  test_definitions/standard-strict/  conformance with draft-ietf-dconn-domainconnect-05,
                                     reusable by any implementation; run with
                                     compliance_mode "standard-strict".
  test_definitions/legacy/           cases whose expectation is this library's
                                     pre-draft-05 behaviour; run with
                                     compliance_mode "legacy" (issue #90).
"""
import glob
import inspect
import os
import unittest

import yaml

try:
    from .known_failures import KNOWN_FAILURES
except ImportError:
    from known_failures import KNOWN_FAILURES  # type: ignore[no-redef]

# Root directory for compliance test assets (YAML suites and template files).
DEFINITIONS_DIR = os.path.join(os.path.dirname(os.path.realpath(__file__)), "test_definitions")
STRICT_DIR      = os.path.join(DEFINITIONS_DIR, "standard-strict")
LEGACY_DIR      = os.path.join(DEFINITIONS_DIR, "legacy")
TEMPLATE_DIR    = os.path.join(DEFINITIONS_DIR, "templates")

# compliance_mode values (issue #90) and the suite set run with each.
STRICT = "standard-strict"
LEGACY = "legacy"
SUITE_DIRS = {STRICT: STRICT_DIR, LEGACY: LEGACY_DIR}

from domainconnectzone import (
    HostRequired,
    InvalidData,
    InvalidSignature,
    InvalidTemplate,
    MissingParameter,
)

# ---------------------------------------------------------------------------
# Exception name → class mapping
# ---------------------------------------------------------------------------
EXCEPTION_MAP = {
    "HostRequired":     HostRequired,
    "InvalidData":      InvalidData,
    "InvalidSignature": InvalidSignature,
    "InvalidTemplate":  InvalidTemplate,
    "MissingParameter": MissingParameter,
    "TypeError":        TypeError,
    "ValueError":       ValueError,
}

# ---------------------------------------------------------------------------
# Allowed YAML keys shared by both harnesses
# ---------------------------------------------------------------------------
_SUITE_KEYS  = {"version", "suite_type", "description", "tests"}
_CASE_KEYS   = {"id", "description", "input", "expect"}
_EXPECT_KEYS = {"new_count", "delete_count", "records", "exception"}

_ZONE_RECORD_KEYS = {
    "type", "name", "data", "ttl",
    "priority", "protocol", "service", "weight", "port",
    "_dc", "_dc2",
}

# ---------------------------------------------------------------------------
# Key-validation helpers
# ---------------------------------------------------------------------------
def check_keys(mapping, allowed, context):
    """Raise ValueError if *mapping* contains any key not in *allowed*."""
    unknown = set(mapping) - allowed
    if unknown:
        raise ValueError(
            "Unknown key(s) {} in {}".format(sorted(unknown), context)
        )


def validate_zone_record(record, context):
    """Validate a single zone record (input or expected output)."""
    check_keys(record, _ZONE_RECORD_KEYS, context)
    if "_dc" in record and not isinstance(record["_dc"], object):
        raise ValueError("_dc not an object: {}".format(record["_dc"]))
    if "_dc2" in record and not isinstance(record["_dc2"], list):
        raise ValueError("_dc2 not a list: {}".format(record["_dc2"]))


def validate_common_case(case, inp, ctx, input_keys):
    """
    Validate fields that are common to every test case regardless of suite type:
    case-level keys, input-level keys, expect-level keys, and all zone records
    (both in input.zone_records and expect.records).

    *input_keys* is the suite-specific set of allowed input keys.
    """
    check_keys(case, _CASE_KEYS, ctx)
    check_keys(inp, input_keys, "input of {}".format(ctx))
    check_keys(case.get("expect", {}), _EXPECT_KEYS, "expect of {}".format(ctx))
    for i, rec in enumerate(inp.get("zone_records") or []):
        validate_zone_record(rec, "zone_records[{}] of {}".format(i, ctx))
    for i, rec in enumerate((case.get("expect") or {}).get("records") or []):
        validate_zone_record(rec, "expect.records[{}] of {}".format(i, ctx))


def validate_case(case, input_keys, expect_keys, ctx):
    """
    Validate a test case of one of the smaller suite types (query_string,
    public_key, verify_signature, validate_template, template_variables).
    """
    check_keys(case, _CASE_KEYS, ctx)
    check_keys(case.get("input") or {}, input_keys, "input of {}".format(ctx))
    check_keys(case.get("expect") or {}, expect_keys, "expect of {}".format(ctx))


def validate_suites(suite_type, validate_fn):
    """
    Call *validate_fn(case, ctx)* for every case of every *suite_type* suite
    in both the standard-strict and the legacy set.
    """
    for directory in SUITE_DIRS.values():
        for path, suite in load_suites(directory, suite_type):
            for case in suite.get("tests") or []:
                validate_fn(case, "test case {!r} in {!r}".format(case.get("id", "?"), path))


# ---------------------------------------------------------------------------
# compliance_mode (issue #90)
# ---------------------------------------------------------------------------
def compliance_kwargs(fn, mode):
    """
    Return ``{"compliance_mode": mode}`` if *fn* accepts that parameter, else
    an empty dict.

    Until #90 is implemented the library has no compliance_mode and behaves as
    "legacy" for the differences covered by the legacy set; draft-05 fixes are
    tracked as known failures of the standard-strict set.  The PR for #90
    removes this detection and always passes the mode.
    """
    if "compliance_mode" in inspect.signature(fn).parameters:
        return {"compliance_mode": mode}
    return {}


# ---------------------------------------------------------------------------
# DNS mock
# ---------------------------------------------------------------------------
def mock_dns(dns_map):
    """
    Return a context manager that answers TXT lookups from *dns_map*, a mapping
    of owner name -> list of TXT records, each a list of character-strings
    (the YAML ``dns`` input).  Names not in the map raise NXDOMAIN.
    """
    from unittest.mock import MagicMock, patch
    import dns.resolver

    zone = {name.rstrip(".").lower(): records for name, records in (dns_map or {}).items()}

    def resolve(qname, rdtype="A", *args, **kwargs):
        name = str(qname).rstrip(".").lower()
        if str(rdtype).upper() != "TXT" or name not in zone:
            raise dns.resolver.NXDOMAIN()
        rrs = []
        for strings in zone[name]:
            rr = MagicMock()
            rr.strings = [s.encode("utf-8") for s in strings]
            rrs.append(rr)
        answer = MagicMock()
        answer.__iter__.return_value = rrs
        return answer

    return patch("dns.resolver.resolve", side_effect=resolve)


# ---------------------------------------------------------------------------
# Random instance id normalisation
# ---------------------------------------------------------------------------
RANDOM_ID = "<test only: random>"


def normalise_random_ids(records):
    """
    Replace the instance ``id`` in ``_dc`` and in every ``_dc2`` entry of
    *records* with RANDOM_ID.  Used when no unique_id was supplied and the
    implementation assigned a random one.
    """
    for r in records or []:
        if isinstance(r.get("_dc"), dict) and "id" in r["_dc"]:
            r["_dc"]["id"] = RANDOM_ID
        for entry in r.get("_dc2") or []:
            if isinstance(entry, dict) and "id" in entry:
                entry["id"] = RANDOM_ID


# ---------------------------------------------------------------------------
# Record sort helpers (used when comparing expected vs actual zone state)
# ---------------------------------------------------------------------------
def _sort_key(record):
    return (
        record.get("type", ""),
        record.get("name", ""),
        record.get("ttl", 0),
        record.get("data", ""),
    )


def sorted_records(records):
    """Return *records* sorted by (type, name, ttl, data), or None."""
    if records is None:
        return None
    return sorted(records, key=_sort_key)


# ---------------------------------------------------------------------------
# Directory scanner
# ---------------------------------------------------------------------------
def load_suites(directory, suite_type):
    """
    Yield (path, suite) for every *.yaml file in *directory* whose top-level
    ``suite_type`` field equals *suite_type*.

    Also validates the top-level suite keys before yielding.
    """
    for path in sorted(glob.glob(os.path.join(directory, "*.yaml"))):
        with open(path) as f:
            suite = yaml.safe_load(f)
        if suite.get("suite_type") != suite_type:
            continue
        check_keys(suite, _SUITE_KEYS, "suite file {!r}".format(path))
        yield path, suite


# ---------------------------------------------------------------------------
# Test-injection helper
# ---------------------------------------------------------------------------
def check_known_failures():
    """
    Raise ValueError if KNOWN_FAILURES names a case id that exists in no YAML
    suite of the standard-strict set, so that stale or misspelt entries cannot
    pile up.  Known failures apply to the standard-strict set only; every
    legacy case must pass.
    """
    ids = set()
    for path in glob.glob(os.path.join(STRICT_DIR, "*.yaml")):
        with open(path) as f:
            suite = yaml.safe_load(f)
        for case in suite.get("tests") or []:
            ids.add(case.get("id"))
    unknown = set(KNOWN_FAILURES) - ids
    if unknown:
        raise ValueError(
            "KNOWN_FAILURES lists unknown test id(s): {}".format(sorted(unknown)))


def inject_tests(test_class, suite_type, directory, make_test_fn,
                 known_failures=True):
    """
    Scan *directory* for YAML suites matching *suite_type*, call
    *make_test_fn(case)* for each test case, and attach the returned method
    to *test_class*.  Raises ValueError on duplicate test IDs.

    With *known_failures* (the standard-strict set), cases listed in
    KNOWN_FAILURES are wrapped in unittest.expectedFailure.
    """
    if known_failures:
        check_known_failures()
    for path, suite in load_suites(directory, suite_type):
        for case in suite["tests"]:
            test_name = "test_" + case["id"]
            if hasattr(test_class, test_name):
                raise ValueError(
                    "Duplicate test id {!r} found in {!r}".format(
                        case["id"], path
                    )
                )
            test_fn = make_test_fn(case)
            if known_failures and case["id"] in KNOWN_FAILURES:
                test_fn = unittest.expectedFailure(test_fn)
            setattr(test_class, test_name, test_fn)


def inject_suite_sets(strict_class, legacy_class, suite_type, make_test_fn):
    """
    Inject the standard-strict set into *strict_class* (with KNOWN_FAILURES)
    and the legacy set into *legacy_class* (without).  *make_test_fn(case,
    mode)* receives the compliance_mode to run the case with.
    """
    inject_tests(strict_class, suite_type, STRICT_DIR,
                 lambda case: make_test_fn(case, STRICT))
    inject_tests(legacy_class, suite_type, LEGACY_DIR,
                 lambda case: make_test_fn(case, LEGACY), known_failures=False)
