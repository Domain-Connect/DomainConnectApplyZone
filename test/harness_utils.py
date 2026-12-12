# coding=utf-8
"""
Shared utilities for the YAML-driven compliance test harnesses.

Used by test_process_records.py and test_apply_template.py.
"""
import glob
import os
import unittest

import yaml

try:
    from .known_failures import CONTRADICTS_DRAFT05, KNOWN_FAILURES
except ImportError:
    from known_failures import CONTRADICTS_DRAFT05, KNOWN_FAILURES  # type: ignore[no-redef]

# Root directory for compliance test assets (YAML suites and template files).
DEFINITIONS_DIR = os.path.join(os.path.dirname(os.path.realpath(__file__)), "test_definitions")
TEMPLATE_DIR    = os.path.join(DEFINITIONS_DIR, "templates")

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
    """Call *validate_fn(case, ctx)* for every case of every *suite_type* suite."""
    for path, suite in load_suites(DEFINITIONS_DIR, suite_type):
        for case in suite.get("tests") or []:
            validate_fn(case, "test case {!r} in {!r}".format(case.get("id", "?"), path))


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
def check_known_failures(directory):
    """
    Raise ValueError if KNOWN_FAILURES or CONTRADICTS_DRAFT05 names a case id
    that exists in no YAML suite in *directory*, so that stale or misspelt
    entries cannot pile up, or if a CONTRADICTS_DRAFT05 case has no aligned
    "_d05" counterpart.
    """
    ids = set()
    for path in glob.glob(os.path.join(directory, "*.yaml")):
        with open(path) as f:
            suite = yaml.safe_load(f)
        for case in suite.get("tests") or []:
            ids.add(case.get("id"))
    for name, mapping in (("KNOWN_FAILURES", KNOWN_FAILURES),
                          ("CONTRADICTS_DRAFT05", CONTRADICTS_DRAFT05)):
        unknown = set(mapping) - ids
        if unknown:
            raise ValueError(
                "{} lists unknown test id(s): {}".format(name, sorted(unknown)))
    missing = {i + "_d05" for i in CONTRADICTS_DRAFT05} - ids
    if missing:
        raise ValueError(
            "CONTRADICTS_DRAFT05 entries without aligned counterpart: {}".format(sorted(missing)))


def inject_tests(test_class, suite_type, directory, make_test_fn):
    """
    Scan *directory* for YAML suites matching *suite_type*, call
    *make_test_fn(case)* for each test case, and attach the returned method
    to *test_class*.  Raises ValueError on duplicate test IDs.

    Cases listed in KNOWN_FAILURES are wrapped in unittest.expectedFailure.
    """
    check_known_failures(directory)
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
            if case["id"] in KNOWN_FAILURES:
                test_fn = unittest.expectedFailure(test_fn)
            setattr(test_class, test_name, test_fn)
