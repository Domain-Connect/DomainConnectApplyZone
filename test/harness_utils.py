# coding=utf-8
"""
Shared utilities for the YAML-driven compliance test harnesses.

Used by all YAML harnesses (test_process_records.py, test_apply_template.py,
...).

The YAML suites live in two sets:
  test_definitions/standard-strict/  conformance with draft-ietf-dconn-domainconnect-05,
                                     reusable by any implementation; run with
                                     the draft-05 v2 API (domainconnectzone.v2.DomainConnect,
                                     process_records, issue #130).
  test_definitions/legacy/           cases whose expectation is this library's
                                     pre-draft-05 behaviour; run with the
                                     deprecated legacy API (DomainConnect,
                                     process_records).
"""
import glob
import os
import unittest
import warnings

import yaml

try:
    from .known_failures import KNOWN_FAILURES
except ImportError:
    from known_failures import KNOWN_FAILURES  # type: ignore[no-redef]

# Root directory for compliance test assets (YAML suites and template files).
DEFINITIONS_DIR = os.path.join(os.path.dirname(os.path.realpath(__file__)), "test_definitions")
STRICT_DIR      = os.path.join(DEFINITIONS_DIR, "standard-strict")
LEGACY_DIR      = os.path.join(DEFINITIONS_DIR, "legacy")
# Template files loaded by provider_id/service_id: vendored in the compliance
# suite (compliance/templates/, #121) and shared with the project-specific tests.
TEMPLATE_DIR    = os.path.join(os.path.dirname(os.path.dirname(DEFINITIONS_DIR)), "compliance", "templates")

# The two test sets and the API each runs with (issue #130): STRICT runs the
# draft-05 v2 API, LEGACY the deprecated legacy API.
STRICT = "standard-strict"
LEGACY = "legacy"
SUITE_DIRS = {STRICT: STRICT_DIR, LEGACY: LEGACY_DIR}

from domainconnectzone import (
    DomainConnect,
    DomainConnectTemplates,
    process_records,
    HostRequired,
    InvalidData,
    InvalidGroupId,
    InvalidSignature,
    InvalidTemplate,
    MissingParameter,
)

from domainconnectzone.DomainConnectImpl import get_records_variables
from domainconnectzone import v2


# ---------------------------------------------------------------------------
# API of a test set (issue #130): v2 for STRICT, the deprecated API for LEGACY
# ---------------------------------------------------------------------------
def result_tuple(result):
    """An ApplyResult as the legacy 3-tuple (new, deleted, final): each change
    counts as one delete (before) plus one create (after)."""
    return (list(result.created) + [after for _, after in result.changed],
            list(result.deleted) + [before for before, _ in result.changed],
            list(result.final))


def _legacy_call(fn, *args, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        return fn(*args, **kwargs)


def api_process_records(mode, *args, **kwargs):
    """process_records of the API of *mode*; returns the 3-tuple."""
    if mode == STRICT:
        return result_tuple(v2.process_records(*args, **kwargs))
    return _legacy_call(process_records, *args, **kwargs)


def api_get_records_variables(mode, *args, **kwargs):
    if mode == STRICT:
        return v2.get_records_variables(*args, **kwargs)
    return _legacy_call(get_records_variables, *args, **kwargs)


def api_get_variable_names(mode, *args, **kwargs):
    if mode == STRICT:
        return v2.DomainConnectTemplates.get_variable_names(*args, **kwargs)
    return _legacy_call(DomainConnectTemplates.get_variable_names, *args, **kwargs)


class _TupleV2(v2.DomainConnect):
    """v2.DomainConnect whose apply_template returns the 3-tuple (tests only)."""

    def apply_template(self, *args, **kwargs):
        return result_tuple(super(_TupleV2, self).apply_template(*args, **kwargs))


def signature_kwargs(mode, query_string):
    """apply_template keyword arguments for the received *query_string*:
    the v2 API takes it unchanged; for the deprecated API it is split into
    qs / sig / key with qsutil (the same split the v2 API does, #130)."""
    if mode == STRICT:
        return {"query_string": query_string}
    from domainconnectzone.qsutil import _split_signed_query_string
    signed, sig, key = _split_signed_query_string(query_string)
    return {"qs": signed or None, "sig": sig, "key": key}


def api_domain_connect(mode, *args, **kwargs):
    """DomainConnect of the API of *mode*; apply_template returns the 3-tuple."""
    if mode == STRICT:
        return _TupleV2(*args, **kwargs)
    return _legacy_call(DomainConnect, *args, **kwargs)


# ---------------------------------------------------------------------------
# Exception name → class mapping
# ---------------------------------------------------------------------------
EXCEPTION_MAP = {
    "HostRequired":     HostRequired,
    "InvalidData":      InvalidData,
    "InvalidGroupId":   InvalidGroupId,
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
_EXPECT_KEYS = {"new_count", "delete_count", "records", "exception",
                "created", "deleted", "changed", "compare_ownership"}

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
# created / deleted / changed expectations (issue #130)
# ---------------------------------------------------------------------------
#: Keys of an expectation of the v2 result (lists; the counts are their lengths).
CHANGE_KEYS = ("created", "deleted", "changed")


def _plain(records, private):
    import json
    out = []
    for r in records:
        r = {k: v for k, v in r.items()
             if private or not k.startswith("_")}
        out.append(r)
    return out


def _pair_sort_key(pair):
    import json
    return json.dumps(pair, sort_keys=True, default=str)


def check_changes(testcase, spec, outcome, mode, msg, to_record=None,
                  private=False, derive_legacy_counts=True, canon=None):
    """
    Check the counts / records of an apply against *spec* (a dict that may
    hold new_count, delete_count, created, deleted, changed).

    *outcome* is the ApplyResult (STRICT, v2 API) or the 3-tuple (LEGACY).
    In the strict run created / deleted / changed are compared as lists
    (order ignored; ownership fields only if *private*), each record
    converted by *to_record* (expected records only).  In the legacy run
    (deprecated API) they are checked as counts, each change counting as one
    delete plus one create; explicit new_count / delete_count win, and
    counts are derived only if *derive_legacy_counts*.  *canon*, if given,
    maps each (converted) record to the form compared (the compliance
    harness compares by the README rules, e.g. SPF terms as a set).
    """
    to_record = to_record or (lambda r: r)
    if canon is not None:
        conv = to_record
        to_record = lambda r: canon(conv(r))
    has_changes = any(k in spec for k in CHANGE_KEYS)
    if mode == STRICT:
        new, deleted, _ = result_tuple(outcome)
        if has_changes:
            got_rec = canon or (lambda r: r)
            for key in ("created", "deleted"):
                want = [to_record(r) for r in spec.get(key) or []]
                got = [got_rec(r) for r in getattr(outcome, key)]
                if canon is None:
                    got, want = (sorted_records(_plain(got, private)),
                                 sorted_records(_plain(want, private)))
                else:
                    got, want = (sorted(_plain(got, private), key=_pair_sort_key),
                                 sorted(_plain(want, private), key=_pair_sort_key))
                testcase.assertEqual(got, want, "{}: {}".format(msg, key))
            want = [[_plain([to_record(c["before"])], private)[0],
                     _plain([to_record(c["after"])], private)[0]]
                    for c in spec.get("changed") or []]
            got = [[_plain([got_rec(b)], private)[0], _plain([got_rec(a)], private)[0]]
                   for b, a in outcome.changed]
            testcase.assertEqual(sorted(got, key=_pair_sort_key),
                                 sorted(want, key=_pair_sort_key),
                                 "{}: changed".format(msg))
    else:
        new, deleted, _ = outcome
    new_count, delete_count = spec.get("new_count"), spec.get("delete_count")
    if mode != STRICT and has_changes and derive_legacy_counts:
        changes = len(spec.get("changed") or [])
        if new_count is None:
            new_count = len(spec.get("created") or []) + changes
        if delete_count is None:
            delete_count = len(spec.get("deleted") or []) + changes
    if new_count is not None:
        testcase.assertEqual(len(new), new_count, "{}: new_count".format(msg))
    if delete_count is not None:
        testcase.assertEqual(len(deleted), delete_count, "{}: delete_count".format(msg))


def normalise_result_ids(outcome):
    """normalise_random_ids on every record of an ApplyResult or 3-tuple."""
    if isinstance(outcome, tuple):
        for records in outcome:
            normalise_random_ids(records)
        return
    for key in ("created", "deleted", "final"):
        normalise_random_ids(getattr(outcome, key))
    for pair in outcome.changed:
        normalise_random_ids(list(pair))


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
    suite of the standard-strict set nor of the compliance suite
    (compliance/, #121), so that stale or misspelt entries cannot pile up.
    Known failures apply to the standard-strict runs only; every legacy case
    must pass.
    """
    ids = set()
    paths = glob.glob(os.path.join(STRICT_DIR, "*.yaml")) + \
        glob.glob(os.path.join(os.path.dirname(DEFINITIONS_DIR), "..", "compliance", "*", "*.yaml"))
    for path in paths:
        with open(path) as f:
            suite = yaml.safe_load(f)
        tests = suite.get("tests") or []
        if isinstance(tests, list):
            ids.update(case.get("id") for case in tests)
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
    mode)* receives the set (STRICT: v2 API, LEGACY: deprecated API).
    """
    inject_tests(strict_class, suite_type, STRICT_DIR,
                 lambda case: make_test_fn(case, STRICT))
    inject_tests(legacy_class, suite_type, LEGACY_DIR,
                 lambda case: make_test_fn(case, LEGACY), known_failures=False)
