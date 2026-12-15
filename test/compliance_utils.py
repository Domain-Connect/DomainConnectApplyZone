# coding=utf-8
"""
Running the implementation-agnostic compliance suite (``compliance/`` at the
repository root, issue #121) against this library.

A compliance case is written with plain DNS records (``{name, type, ttl,
rdata}``) and an inline Domain Connect template.  Everything that only this
library can check lives in an *augmentation* entry with the same id
(``test_definitions/standard-strict/*.augmentation.yaml``): the exception
class, new/delete counts, ownership metadata (``_dc2``), library-only inputs
and the library entry point (``binding``).  Legacy overrides
(``test_definitions/legacy/*.override.yaml``) change single fields of a case
for the deprecated legacy API (issue #130).

This module holds:
  * the converter between compliance records and this library's zone model;
  * the comparison rules of compliance/README.md;
  * loading and merging of compliance suites, augmentations and legacy
    overrides;
  * the runners for the ``apply`` and ``apply_sequence`` suite types.
"""
import copy
import glob
import ipaddress
import json
import os
import warnings

import yaml

try:
    from .harness_utils import (
        CHANGE_KEYS, EXCEPTION_MAP, LEGACY, LEGACY_DIR, STRICT, STRICT_DIR, TEMPLATE_DIR,
        api_domain_connect, check_changes, check_keys, mock_dns, normalise_result_ids,
        sorted_records)
except ImportError:
    from harness_utils import (  # type: ignore[no-redef]
        CHANGE_KEYS, EXCEPTION_MAP, LEGACY, LEGACY_DIR, STRICT, STRICT_DIR, TEMPLATE_DIR,
        api_domain_connect, check_changes, check_keys, mock_dns, normalise_result_ids,
        sorted_records)

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
COMPLIANCE_DIR = os.path.join(ROOT_DIR, "compliance")
SCHEMA_PATH = os.path.join(COMPLIANCE_DIR, "schema", "compliance-suite.schema.json")

TRACKING = "tracking"
NON_TRACKING = "non-tracking"
BOTH = "both"
KINDS = (TRACKING, NON_TRACKING, BOTH)
TAGS = ("apexcname", "redirect", "spfm", "signature", "multi-instance")

# Redirect records given to DomainConnect for all apply_template cases.
REDIR_TEMPLATE_RECORDS = [
    {"type": "A",    "pointsTo": "127.0.0.1", "ttl": 600},
    {"type": "AAAA", "pointsTo": "::1",        "ttl": 600},
]

_TARGET_TYPES = ("CNAME", "NS", "APEXCNAME")


# ---------------------------------------------------------------------------
# Conversion: library zone record <-> compliance record
# ---------------------------------------------------------------------------
def _origin(domain):
    return domain.rstrip(".") + "."


def owner_fqdn(name, domain):
    """Library owner name (relative, "@" = apex) -> FQDN with trailing dot."""
    if name in ("", "@"):
        return _origin(domain)
    if name.endswith("."):
        return name
    return "{}.{}".format(name, _origin(domain))


def owner_relative(fqdn, domain):
    """FQDN -> library owner name ("@" for the apex)."""
    origin = _origin(domain)
    if fqdn.lower() == origin.lower():
        return "@"
    if fqdn.lower().endswith("." + origin.lower()):
        return fqdn[:-len(origin) - 1]
    return fqdn


def _abs(target):
    return target if target.endswith(".") else target + "."


def _unabs(target):
    return target if target == "." else target[:-1] if target.endswith(".") else target


def quote_txt(value):
    """TXT value -> presentation format (quoted strings of at most 255 chars)."""
    def esc(ch):
        cp = ord(ch)
        if cp < 0x20 or cp == 0x7F:
            return "\\{:03d}".format(cp)
        if ch in ('"', "\\"):
            return "\\" + ch
        return ch
    chunks = []
    for i in range(0, max(len(value), 1), 255):
        chunks.append('"{}"'.format("".join(esc(c) for c in value[i:i + 255])))
    return " ".join(chunks)


def txt_strings(rdata):
    """Presentation-format TXT RDATA -> list of character-strings."""
    out, i, n = [], 0, len(rdata)
    while i < n:
        if rdata[i].isspace():
            i += 1
            continue
        if rdata[i] != '"':
            j = i
            while j < n and not rdata[j].isspace():
                j += 1
            out.append(rdata[i:j])
            i = j
            continue
        i += 1
        buf = []
        while i < n and rdata[i] != '"':
            if rdata[i] == "\\" and i + 1 < n:
                if rdata[i + 1:i + 4].isdigit() and len(rdata[i + 1:i + 4]) == 3:
                    buf.append(chr(int(rdata[i + 1:i + 4])))
                    i += 4
                else:
                    buf.append(rdata[i + 1])
                    i += 2
            else:
                buf.append(rdata[i])
                i += 1
        if i >= n:
            raise ValueError("unterminated TXT string: {!r}".format(rdata))
        out.append("".join(buf))
        i += 1
    return out


def to_compliance(rec, domain):
    """Library zone record -> compliance record (ownership fields dropped)."""
    t = rec["type"].upper()
    data = rec.get("data")
    name = owner_fqdn(rec["name"], domain)
    if t == "SRV":
        name = "{}._{}.{}".format(rec.get("service"), rec.get("protocol"), name)
        rdata = "{} {} {} {}".format(rec.get("priority"), rec.get("weight"),
                                     rec.get("port"), _abs(data))
    elif t == "MX":
        rdata = "{} {}".format(rec.get("priority"), _abs(data))
    elif t in _TARGET_TYPES:
        rdata = _abs(data)
    elif t == "TXT":
        rdata = quote_txt(data)
    else:
        rdata = data
    out = {"name": name, "type": t}
    if "ttl" in rec:
        out["ttl"] = rec["ttl"]
    out["rdata"] = rdata
    return out


def to_library(rr, domain):
    """Compliance record -> library zone record (without ownership)."""
    t = rr["type"]
    out = {"type": t}
    name = owner_relative(rr["name"], domain)
    rdata = rr["rdata"]
    if t == "SRV":
        labels = name.split(".")
        out["service"] = labels[0]
        out["protocol"] = labels[1][1:] if labels[1].startswith("_") else labels[1]
        name = ".".join(labels[2:]) or "@"
        prio, weight, port, target = rdata.split()
        out.update(priority=int(prio), weight=int(weight), port=int(port))
        out["data"] = _unabs(target)
    elif t == "MX":
        prio, target = rdata.split()
        out["priority"] = int(prio)
        out["data"] = _unabs(target)
    elif t in _TARGET_TYPES:
        out["data"] = _unabs(rdata)
    elif t == "TXT":
        out["data"] = "".join(txt_strings(rdata))
    else:
        out["data"] = rdata
    out["name"] = name
    if "ttl" in rr:
        out["ttl"] = rr["ttl"]
    return out


def template_file(ref):
    """Path of the vendored template file named by a ``template_ref``."""
    return os.path.join(TEMPLATE_DIR, "{}.{}.json".format(ref["providerId"], ref["serviceId"]))


def case_template(inp):
    """The template of an apply case: inline or vendored (template_ref)."""
    if "template_ref" in inp:
        with open(template_file(inp["template_ref"])) as f:
            return json.load(f)
    return inp["template"]


def case_template_of(templates, ref):
    """The template of *templates* (a sequence case's input.templates) with
    the ids of *ref*, or None."""
    for t in templates or []:
        if (t.get("providerId"), t.get("serviceId")) == (ref["providerId"], ref["serviceId"]):
            return t
    return None


def step_template(case_input, step):
    """
    (template, vendored) of a sequence step (#130): its template_ref names a
    template of the case's input.templates, else a vendored file.
    """
    t = case_template_of(case_input.get("templates"), step["template_ref"])
    if t is not None:
        return t, False
    return case_template(step), True


def zone_to_compliance(records, domain):
    return [to_compliance(r, domain) for r in records or []]


def zone_to_library(rrs, domain):
    return [to_library(rr, domain) for rr in rrs or []]


def rr_key(rr):
    return (rr["name"], rr["type"], rr["rdata"])


def library_records(rrs, domain, ownership=None, extra=None):
    """
    Expected library-model records: *rrs* converted back, each record that
    matches an *ownership* entry (by name, type, rdata; entries are used in
    order) gets the entry's "_" fields; *extra* library records are appended.
    """
    pending = {}
    for entry in ownership or []:
        pending.setdefault(rr_key(entry), []).append(entry)
    out = []
    for rr in rrs or []:
        rec = to_library(rr, domain)
        entries = pending.get(rr_key(rr))
        if entries:
            entry = entries.pop(0)
            rec.update({k: copy.deepcopy(v) for k, v in entry.items() if k.startswith("_")})
        out.append(rec)
    left = [e for es in pending.values() for e in es]
    if left:
        raise ValueError("ownership entries match no record: {}".format(left))
    out.extend(copy.deepcopy(extra or []))
    return out


def strip_private(records):
    return [{k: v for k, v in r.items() if not k.startswith("_")} for r in records]


# ---------------------------------------------------------------------------
# Comparison rules (compliance/README.md)
# ---------------------------------------------------------------------------
def _norm_name(name):
    name = name.rstrip(".").lower()
    labels = []
    for label in name.split("."):
        try:
            label.encode("ascii")
            labels.append(label)
        except UnicodeEncodeError:
            try:
                import idna
                labels.append(idna.encode(label, uts46=True).decode("ascii"))
            except Exception:
                labels.append(label)
    return ".".join(labels) + "."


def _norm_rdata(t, rdata):
    try:
        if t == "A":
            return str(ipaddress.IPv4Address(rdata))
        if t == "AAAA":
            return str(ipaddress.IPv6Address(rdata))
        if t in _TARGET_TYPES:
            return _norm_name(rdata) if rdata != "." else "."
        if t == "MX":
            prio, target = rdata.split()
            return (int(prio), _norm_name(target))
        if t == "SRV":
            prio, weight, port, target = rdata.split()
            return (int(prio), int(weight), int(port),
                    "." if target == "." else _norm_name(target))
        if t == "TXT":
            text = "".join(txt_strings(rdata))
            if text.lower() == "v=spf1" or text.lower().startswith("v=spf1 "):
                terms = text.split()
                return ("spf", terms[0].lower(), tuple(sorted(terms[1:])))
            return text
    except (ValueError, IndexError):
        # RDATA that does not parse for its type is compared as text below.
        pass
    return " ".join(rdata.split())


def normalise_rr(rr):
    t = rr["type"].upper()
    return (_norm_name(rr["name"]), t, _norm_rdata(t, rr["rdata"]))


def compare_zones(actual, expected):
    """
    Compare two compliance zones as unordered sets by the README rules.
    Returns (missing, unexpected, ttl_warnings).
    """
    exp = {}
    for rr in expected:
        exp.setdefault(normalise_rr(rr), []).append(rr)
    unexpected, ttl_warnings = [], []
    for rr in actual:
        k = normalise_rr(rr)
        if exp.get(k):
            e = exp[k].pop(0)
            if "ttl" in e and e.get("ttl") != rr.get("ttl"):
                ttl_warnings.append((rr, e))
        else:
            unexpected.append(rr)
    missing = [e for es in exp.values() for e in es]
    return missing, unexpected, ttl_warnings


def assert_compliance_zone(testcase, actual_rrs, expected_rrs, msg):
    missing, unexpected, ttl_warnings = compare_zones(actual_rrs, expected_rrs)
    if missing or unexpected:
        testcase.fail("{}: compliance zone differs\n  missing: {}\n  unexpected: {}".format(
            msg, missing, unexpected))
    for got, want in ttl_warnings:
        warnings.warn("{}: TTL {} != {} for {}".format(msg, got.get("ttl"), want.get("ttl"), want))


def spf_terms(rrs, fqdn):
    """Terms (set) of the single SPF record at *fqdn*, as compared by the README."""
    found = []
    for rr in rrs:
        if rr["type"] != "TXT" or _norm_name(rr["name"]) != _norm_name(fqdn):
            continue
        text = "".join(txt_strings(rr["rdata"]))
        if text.lower() == "v=spf1" or text.lower().startswith("v=spf1 "):
            found.append(text)
    if not found:
        return None
    if len(found) > 1:
        return "more than one SPF record: {}".format(found)
    return set(found[0].split()[1:])


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------
_SCHEMA = None


def schema():
    global _SCHEMA
    if _SCHEMA is None:
        with open(SCHEMA_PATH) as f:
            _SCHEMA = json.load(f)
    return _SCHEMA


def compliance_files(suite_type=None):
    """Yield (relative path, suite) of every compliance suite file."""
    for path in sorted(glob.glob(os.path.join(COMPLIANCE_DIR, "*", "*.yaml"))):
        with open(path) as f:
            suite = yaml.safe_load(f)
        if suite_type is None or suite.get("suite_type") == suite_type:
            yield os.path.relpath(path, COMPLIANCE_DIR), suite


_AUG_FILE_KEYS = {"version", "suite_type", "description", "compliance", "binding", "tests"}
_OVR_FILE_KEYS = {"version", "suite_type", "description", "compliance", "tests"}
AUG_KEYS = {
    "binding", "exception", "new_count", "delete_count", "ownership",
    "created", "deleted", "changed", "zone",
    "extra_records", "inputs", "zone_records", "records", "skip_legacy",
    "steps", TRACKING, NON_TRACKING,
}
AUG_STEP_KEYS = {
    "binding", "exception", "new_count", "delete_count", "ownership",
    "created", "deleted", "changed", "zone",
    "extra_records", "inputs", "records", "zone_unchanged",
}
AUG_INPUT_KEYS = {
    "provider_id", "service_id", "unique_id", "ignore_signature",
    "redirect_records", "mode",
}
OVR_KEYS = {"reason", "input", "expect", "augmentation", TRACKING, NON_TRACKING}


def _load_dir(directory, suite_type, file_keys):
    out = {}
    for path in sorted(glob.glob(os.path.join(directory, "*.yaml"))):
        with open(path) as f:
            suite = yaml.safe_load(f)
        if suite.get("suite_type") != suite_type:
            continue
        check_keys(suite, file_keys, "suite file {!r}".format(path))
        out[path] = suite
    return out


def augmentation_files():
    return _load_dir(STRICT_DIR, "augmentation", _AUG_FILE_KEYS)


def override_files():
    return _load_dir(LEGACY_DIR, "legacy_override", _OVR_FILE_KEYS)


def load_cases(suite_type):
    """
    Return a list of (case, augmentation entry, binding, legacy override or
    None) for every compliance case of *suite_type*.  Raises ValueError for a
    case without augmentation; orphans are reported by the meta tests.
    """
    augs = {}
    for path, suite in augmentation_files().items():
        for cid, entry in (suite.get("tests") or {}).items():
            augs[(suite["compliance"], cid)] = (entry or {}, suite.get("binding"))
    ovrs = {}
    for path, suite in override_files().items():
        for cid, entry in (suite.get("tests") or {}).items():
            ovrs[(suite["compliance"], cid)] = entry or {}
    out = []
    for rel, suite in compliance_files(suite_type):
        for case in suite.get("tests") or []:
            key = (rel, case["id"])
            if key not in augs:
                raise ValueError("compliance case {!r} in {} has no augmentation".format(
                    case["id"], rel))
            entry, binding = augs[key]
            check_keys(entry, AUG_KEYS, "augmentation of {!r}".format(case["id"]))
            out.append((case, entry, entry.get("binding", binding), ovrs.get(key)))
    return out


def _update(target, changes):
    for k, v in (changes or {}).items():
        if v is None:
            target.pop(k, None)
        else:
            target[k] = copy.deepcopy(v)


def _override_part(case, aug, part, section=None):
    case["input"] = dict(case["input"])
    _update(case["input"], part.get("input"))
    case["expect"] = dict(case.get("expect") or {})
    _update(case["expect"], part.get("expect"))
    if section is not None:
        # a mode section of the override changes that mode's augmentation
        aug[section] = dict(aug.get(section) or {})
        aug = aug[section]
    for k, v in (part.get("augmentation") or {}).items():
        if k in (TRACKING, NON_TRACKING) and isinstance(v, dict):
            aug[k] = dict(aug.get(k) or {})
            _update(aug[k], v)
        elif v is None:
            aug.pop(k, None)
        else:
            aug[k] = copy.deepcopy(v)


def apply_override(case, aug, ovr, track):
    """
    Return (case, aug) with the legacy override *ovr* applied for a run with
    multi_aware *track*: first its common part (input, expect, augmentation),
    then the part of the run's mode ("tracking" / "non-tracking" section).
    A value of null removes the key.
    """
    check_keys(ovr, OVR_KEYS, "legacy override of {!r}".format(case["id"]))
    case = copy.deepcopy(case)
    aug = copy.deepcopy(aug)
    _override_part(case, aug, ovr)
    name = TRACKING if track else NON_TRACKING
    section = ovr.get(name) or {}
    check_keys(section, OVR_KEYS - {"reason", TRACKING, NON_TRACKING},
               "legacy override section of {!r}".format(case["id"]))
    _override_part(case, aug, section, name)
    return case, aug


def effective_aug(aug, track):
    """Augmentation for one run: top-level keys merged with the mode section."""
    eff = {k: v for k, v in aug.items() if k not in (TRACKING, NON_TRACKING)}
    eff.update(aug.get(TRACKING if track else NON_TRACKING) or {})
    return eff


def runs(kind):
    """(test name suffix, multi_aware) pairs for a case of *kind*."""
    if kind == BOTH:
        return [("__tracking", True), ("__non_tracking", False)]
    return [("", kind == TRACKING)]


# ---------------------------------------------------------------------------
# Calling the library
# ---------------------------------------------------------------------------
def call_library(binding, template, zone, domain, host, params, group_ids,
                 track, mode, inputs, plain):
    """
    Apply *template* to the library-model *zone* with the library entry point
    *binding* ("process_records" or "apply_template") of the API of *mode*
    (STRICT: process_records_v2 / DomainConnectV2; LEGACY: the deprecated
    process_records / DomainConnect, issue #130).  *plain* holds the
    remaining compliance inputs (mode, qs, sig, key, dns).
    Returns the ApplyResult (STRICT) or the 3-tuple (LEGACY), or raises.
    """
    import warnings
    from domainconnectzone import process_records, process_records_v2
    # The library may change its arguments in place; every call gets copies.
    template, params, group_ids, plain = copy.deepcopy((template, params, group_ids, plain))
    inputs = copy.deepcopy(inputs or {})
    if binding == "process_records":
        kwargs = {
            "multi_aware":      track,
            "multi_instance":   bool(template.get("multiInstance", False)),
            "provider_id":      inputs.get("provider_id",
                                           template.get("providerId") if track else None),
            "service_id":       inputs.get("service_id",
                                           template.get("serviceId") if track else None),
            "unique_id":        inputs.get("unique_id"),
            "redirect_records": inputs.get("redirect_records"),
            "group_ids":        group_ids or (),
        }
        args = (template["records"], zone, domain, "" if host is None else host, params or {})
        if mode == STRICT:
            return process_records_v2(*args, **kwargs)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            return process_records(*args, **kwargs)
    if binding != "apply_template":
        raise ValueError("unknown binding {!r}".format(binding))

    def run():
        ctor = {"redir_template_records": REDIR_TEMPLATE_RECORDS}
        if "provider_id" in inputs:
            dc = make_dc(mode, inputs["provider_id"], inputs["service_id"], TEMPLATE_DIR, **ctor)
        elif "template_ref" in plain:
            ref = plain["template_ref"]
            dc = make_dc(mode, ref["providerId"], ref["serviceId"], TEMPLATE_DIR, **ctor)
        else:
            dc = make_dc(mode, template=copy.deepcopy(template), **ctor)
        kwargs = {
            "group_ids":        group_ids,
            "qs":               plain.get("qs"),
            "sig":              plain.get("sig"),
            "key":              plain.get("key"),
            "ignore_signature": inputs.get("ignore_signature", False),
            "multi_aware":      track,
            "unique_id":        inputs.get("unique_id"),
        }
        apply_mode = inputs.get("mode", plain.get("mode"))
        if apply_mode is not None and mode == STRICT:
            # the deprecated legacy API has no apply mode (#130, Q2)
            kwargs["mode"] = apply_mode
        result = dc.apply_template(zone, domain, host or "", params or {}, **kwargs)
        if track and inputs.get("unique_id") is None:
            normalise_result_ids(result)
        return result

    if "dns" in plain:
        with mock_dns(plain["dns"]):
            return run()
    return run()


def make_dc(mode, *args, **kwargs):
    """DomainConnectV2 (STRICT) or the deprecated DomainConnect (LEGACY)."""
    import warnings
    from domainconnectzone import DomainConnect, DomainConnectV2
    if mode == STRICT:
        return DomainConnectV2(*args, **kwargs)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        return DomainConnect(*args, **kwargs)


def final_zone(outcome):
    """The final records of an ApplyResult or a 3-tuple."""
    return outcome[2] if isinstance(outcome, tuple) else outcome.final


def expected_record(domain):
    """Converter of an expected created/deleted/changed record (#130): a
    compliance record ({name, type, ttl, rdata}, with optional "_" fields) or
    a library-model record."""
    def convert(rr):
        if "rdata" not in rr:
            return copy.deepcopy(rr)
        rec = to_library({k: v for k, v in rr.items() if not k.startswith("_")}, domain)
        rec.update({k: copy.deepcopy(v) for k, v in rr.items() if k.startswith("_")})
        return rec
    return convert


def compliance_canon(domain):
    """The compared form of a created/deleted/changed record (#130): DNS
    fields by the README comparison rules (normalise_rr: names, targets,
    TXT strings, SPF terms as a set), TTL, and the "_" fields."""
    def canon(rec):
        plain = {k: v for k, v in rec.items() if not k.startswith("_")}
        rr = plain if "rdata" in plain else to_compliance(plain, domain)
        out = {"rr": json.loads(json.dumps(normalise_rr(rr))), "ttl": rr.get("ttl")}
        out.update({k: v for k, v in rec.items() if k.startswith("_")})
        return out
    return canon


def _check_success(testcase, aug, domain, outcome, expect, msg, mode=STRICT,
                   skip_legacy=False):
    final = final_zone(outcome)
    if "zone" in aug:
        # #130: the full expected zone of a case that gives none (compliance format)
        if "zone" in expect:
            raise ValueError("{}: augmentation zone, but the case has expect.zone".format(msg))
        expect = dict(expect, zone=aug["zone"])
    check_changes(testcase, aug, outcome, mode, msg, expected_record(domain),
                  private="ownership" in aug, derive_legacy_counts=not skip_legacy,
                  canon=compliance_canon(domain))
    extra = aug.get("extra_records") or []
    # Library check (exact, as before #121): library-model records incl. TTL.
    if "zone" in expect:
        if "records" in aug:
            want = aug["records"]
        else:
            want = library_records(expect["zone"], domain, aug.get("ownership"), extra)
        got = final
        # Ownership fields are compared only when the augmentation gives them.
        if "ownership" not in aug:
            got, want = strip_private(got), strip_private(want)
        if "zone" in aug:
            # a resolved zone (#130) is compared by the README rules (e.g.
            # SPF terms as a set), with TTL and ownership
            canon = compliance_canon(domain)
            key = lambda r: json.dumps(canon(r), sort_keys=True, default=str)
            testcase.assertEqual(sorted(map(key, got)), sorted(map(key, want)), msg)
        else:
            testcase.assertEqual(sorted_records(got), sorted_records(want), msg)
    # Compliance check: plain DNS records by the README rules.
    actual = zone_to_compliance(final, domain)
    for e in zone_to_compliance(extra, domain):
        for i, rr in enumerate(actual):
            if normalise_rr(rr) == normalise_rr(e):
                del actual[i]
                break
    if "zone" in expect:
        assert_compliance_zone(testcase, actual, expect["zone"], msg)
    for rr in expect.get("contains") or []:
        missing, _, _ = compare_zones(actual, [rr])
        testcase.assertFalse(missing, "{}: zone does not contain {}".format(msg, rr))
        # library check, as before #121
        testcase.assertIn(strip_private([to_library(rr, domain)])[0],
                          strip_private(final), msg)
    for fqdn, terms in (expect.get("spf_terms") or {}).items():
        testcase.assertEqual(spf_terms(actual, fqdn), None if terms is None else set(terms), msg)


def run_apply(testcase, case, aug, binding, mode, track):
    """Run one ``apply`` compliance case."""
    inp, expect = case["input"], case.get("expect") or {"outcome": "success"}
    msg = case.get("description", case["id"])
    domain = inp["domain"]
    a = effective_aug(aug, track)
    zone = copy.deepcopy(a["zone_records"]) if "zone_records" in a \
        else zone_to_library(inp.get("zone"), domain)
    args = (binding, case_template(inp), zone, domain, inp.get("host"), inp.get("params"),
            inp.get("group_ids"), track, mode, a.get("inputs"), inp)
    if expect["outcome"] == "error":
        exc = EXCEPTION_MAP[a["exception"]] if "exception" in a else Exception
        with testcase.assertRaises(exc, msg=msg):
            call_library(*args)
        return
    outcome = call_library(*args)
    _check_success(testcase, a, domain, outcome, expect, msg, mode,
                   skip_legacy=bool(a.get("skip_legacy")))


def run_sequence(testcase, case, aug, binding, mode, track):
    """Run one ``apply_sequence`` compliance case."""
    inp = case["input"]
    title = case.get("description", case["id"])
    domain = inp["domain"]
    a = effective_aug(aug, track)
    zone = copy.deepcopy(a["zone_records"]) if "zone_records" in a \
        else zone_to_library(inp.get("zone"), domain)
    step_augs = a.get("steps") or [{}] * len(inp["steps"])
    if len(step_augs) != len(inp["steps"]):
        raise ValueError("{}: augmentation has {} steps, case {}".format(
            case["id"], len(step_augs), len(inp["steps"])))
    for n, (step, sa) in enumerate(zip(inp["steps"], step_augs)):
        msg = "{} (step {})".format(title, n + 1)
        sa = sa or {}
        check_keys(sa, AUG_STEP_KEYS, "augmentation step {} of {!r}".format(n + 1, case["id"]))
        expect = step.get("expect") or {"outcome": "success"}
        template, vendored = step_template(inp, step)
        plain = step if vendored else {k: v for k, v in step.items() if k != "template_ref"}
        args = (sa.get("binding", binding), template, zone, domain, step.get("host"),
                step.get("params"), step.get("group_ids"), track, mode, sa.get("inputs"), plain)
        if expect["outcome"] == "error":
            before = copy.deepcopy(zone)
            exc = EXCEPTION_MAP[sa["exception"]] if "exception" in sa else Exception
            with testcase.assertRaises(exc, msg=msg):
                call_library(*args)
            if sa.get("zone_unchanged"):
                testcase.assertEqual(zone, before, msg)
            zone = before
            continue
        outcome = call_library(*args)
        zone = final_zone(outcome)
        _check_success(testcase, sa, domain, outcome, expect, msg, mode,
                       skip_legacy=bool(a.get("skip_legacy")))


# ---------------------------------------------------------------------------
# Test injection
# ---------------------------------------------------------------------------
def _known_failure(fn, cid):
    try:
        from .known_failures import KNOWN_FAILURES
    except ImportError:
        from known_failures import KNOWN_FAILURES  # type: ignore[no-redef]
    import unittest
    return unittest.expectedFailure(fn) if cid in KNOWN_FAILURES else fn


def _attach(cls, name, fn, where):
    if hasattr(cls, name):
        raise ValueError("Duplicate test id {!r} ({})".format(name, where))
    fn.__name__ = name
    setattr(cls, name, fn)


def inject_compliance(strict_class, legacy_class, suite_type, binding=None):
    """
    Attach one test per run of every ``apply`` / ``apply_sequence``
    compliance case (with *binding*, if given): the strict run to
    *strict_class*, the legacy run (with its legacy override when the
    augmentation has skip_legacy) to *legacy_class*.  A case of kind "both"
    runs twice, as test_<id>__tracking and test_<id>__non_tracking.
    """
    runner = run_sequence if suite_type == "apply_sequence" else run_apply
    for case, aug, b, ovr in load_cases(suite_type):
        if binding is not None and b != binding:
            continue
        if aug.get("skip_legacy") and ovr is None:
            raise ValueError("{!r}: skip_legacy without legacy override".format(case["id"]))
        for suffix, track in runs(case["kind"]):
            name = "test_" + case["id"] + suffix

            def strict_fn(self, case=case, aug=aug, b=b, track=track):
                runner(self, case, aug, b, STRICT, track)

            def legacy_fn(self, case=case, aug=aug, b=b, track=track, ovr=ovr):
                c, a = (case, aug)
                if aug.get("skip_legacy"):
                    c, a = apply_override(case, aug, ovr, track)
                runner(self, c, a, b, LEGACY, track)

            strict_fn.__doc__ = legacy_fn.__doc__ = case.get("description", case["id"])
            _attach(strict_class, name, _known_failure(strict_fn, case["id"]), suite_type)
            _attach(legacy_class, name, legacy_fn, suite_type)


def inject_compliance_simple(test_class, suite_type, make_test_fn, validate_fn=None):
    """
    Attach test_<id> = make_test_fn(case) for every compliance case of
    *suite_type* (validate_template, verify_signature, public_key; these
    library functions have only one behaviour, so there is no legacy run).
    """
    for case, aug, b, ovr in load_cases(suite_type):
        if validate_fn is not None:
            validate_fn(case, "compliance case {!r}".format(case["id"]))
        if aug:
            raise ValueError("{!r}: augmentation of {} must be empty".format(case["id"], suite_type))
        _attach(test_class, "test_" + case["id"],
                _known_failure(make_test_fn(case), case["id"]), suite_type)
