#!/usr/bin/env python3
"""
Regression check: replay Domain-Connect/Templates PR editor-test tokens
through this library's apply_template() and flag discrepancies against the
result recorded at PR test time.

For each merged PR in Domain-Connect/Templates:
  1. Extract "Online Editor test results" editor links from the PR body,
     using the same token format as check_pr_description.py in that repo.
  2. Decode each token (signature verification is not attempted here - we
     trust the GitHub PR body as the source of truth, and the HMAC key is
     a private secret of the Templates repo's CI).
  3. Re-run apply_template() using the token's own embedded template dict
     (not the repo's current file) plus its zone_records/domain/host/params/
     group_ids/ignore_signature/multi_aware, so results reflect purely
     "did this library's behavior change" rather than template edits.
  4. Compare (new_records, deleted_records, final_records) against the
     token's stored dc_apply_result, ignoring the entire "_dc" and "_dc2"
     ownership keys (the "id" sub-field is a fresh random UUID per
     multi_aware run, standard-strict writes "_dc2" where the recorded
     result has "_dc", and the metadata may evolve independently of
     apply_template correctness).

Steps 3-4 run once per compliance mode: a "legacy" pass and a
"standard-strict" pass (issue #90), each with its own overrides file. Both
run by default; --compliance-mode selects one.

PRs without any decodable editor-test token are skipped (not flagged) but
still cached, so a re-run doesn't re-fetch them from GitHub.

Usage:
    .venv/bin/python tools/pr_regression_check/check_pr_regressions.py [--limit N] [--refresh] [--pr NUMBER]
        [--compliance-mode legacy|standard-strict]
"""
import argparse
import base64
import gzip
import json
import os
import re
import subprocess
import sys
from urllib.parse import unquote

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

import warnings  # noqa: E402

from domainconnectzone import DomainConnect  # noqa: E402
from domainconnectzone import v2  # noqa: E402

# The two passes (issue #130): "legacy" replays with the deprecated
# DomainConnect (pre-draft-05), "standard-strict" with domainconnectzone.v2.DomainConnect
# (draft-05).  The names stay those of the former compliance_mode values, so
# the overrides files and --compliance-mode keep working.
COMPLIANCE_LEGACY = "legacy"
COMPLIANCE_STANDARD_STRICT = "standard-strict"

REPO = "Domain-Connect/Templates"
CACHE_DIR = os.path.join(os.path.dirname(__file__), '.cache')
PR_CACHE_FILE = os.path.join(CACHE_DIR, 'prs.jsonl')
DEFAULT_LEGACY_OVERRIDES_FILE = os.path.join(os.path.dirname(__file__),
                                             'overrides.legacy.json')
DEFAULT_STRICT_OVERRIDES_FILE = os.path.join(os.path.dirname(__file__),
                                             'overrides.standard-strict.json')

# Passes replayed, in this order. The recorded results come from the online
# editor (legacy behaviour); each pass has its own overrides file for intended
# differences.
COMPLIANCE_MODES = (COMPLIANCE_LEGACY, COMPLIANCE_STANDARD_STRICT)

EDITOR_URL_PATTERN = re.compile(
    r"https://domainconnect\.paulonet\.eu/dc/free/templateedit\?token=([A-Za-z0-9+/=%]+)"
)

# Override actions an overrides-file entry may carry.
OVERRIDE_ACTIONS = ("ignore", "override_expected", "expect_error")

# Link statuses that make a PR fail, and that the --add-to-override-* flags act on.
FAILING_STATUSES = ("mismatch", "error")

# Ownership metadata: "_dc" (legacy) and "_dc2" (standard-strict, issue #87).
VOLATILE_KEYS = {"_dc", "_dc2"}

# REDIR301/REDIR302 records require the caller to supply "redirect_records" -
# placeholder DNS records representing the provider's own redirect infrastructure.
# The editor token does not carry these (they're not part of the template test
# state), but the online editor at domainconnect.paulonet.eu always uses this
# fixed loopback pair as its redirect-infrastructure fixture, confirmed by
# reproducing PR #1842's stored dc_apply_result byte-for-byte with it.
DEFAULT_REDIRECT_RECORDS = [
    {"type": "A", "pointsTo": "127.0.0.1", "ttl": 600},
    {"type": "AAAA", "pointsTo": "::1", "ttl": 600},
]


def load_cache():
    prs = {}
    if os.path.exists(PR_CACHE_FILE):
        with open(PR_CACHE_FILE) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                pr = json.loads(line)
                prs[pr['number']] = pr
    return prs


def append_cache(pr):
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(PR_CACHE_FILE, 'a') as f:
        f.write(json.dumps(pr) + "\n")


def rewrite_cache(prs):
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(PR_CACHE_FILE, 'w') as f:
        for pr in prs.values():
            f.write(json.dumps(pr) + "\n")


GRAPHQL_QUERY = """
query($cursor: String) {
  repository(owner: "Domain-Connect", name: "Templates") {
    pullRequests(states: MERGED, first: 50, after: $cursor, orderBy: {field: CREATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number
        title
        body
        mergedAt
        files(first: 100) {
          pageInfo { hasNextPage }
          nodes { path }
        }
      }
    }
  }
}
"""


def fetch_merged_prs(known_numbers, limit=None, stop_at_pr=None):
    """Yield PR dicts from GitHub via gh api graphql, skipping ones already cached.

    PRs are fetched newest-first. If stop_at_pr is given, fetching stops right
    after that PR is yielded (or once the given PR number is passed, in case
    it does not exist), regardless of limit.
    """
    cursor = None
    fetched = 0
    while True:
        args = [
            "gh", "api", "graphql",
            "-f", f"query={GRAPHQL_QUERY}",
        ]
        if cursor:
            args += ["-f", f"cursor={cursor}"]
        result = subprocess.run(args, capture_output=True, text=True, check=True)
        data = json.loads(result.stdout)
        pr_conn = data["data"]["repository"]["pullRequests"]
        for node in pr_conn["nodes"]:
            if stop_at_pr is not None and node["number"] < stop_at_pr:
                return
            if node["number"] in known_numbers:
                continue
            if node["files"]["pageInfo"]["hasNextPage"]:
                print(f"  WARNING: PR #{node['number']} has >100 changed files; "
                      f"file list truncated", file=sys.stderr)
            pr = {
                "number": node["number"],
                "title": node["title"],
                "body": node["body"] or "",
                "merged_at": node["mergedAt"],
                "files": [n["path"] for n in node["files"]["nodes"]],
            }
            yield pr
            fetched += 1
            if stop_at_pr is not None and node["number"] == stop_at_pr:
                return
            if limit and fetched >= limit:
                return
        if not pr_conn["pageInfo"]["hasNextPage"]:
            return
        cursor = pr_conn["pageInfo"]["endCursor"]


def params_key(params):
    """Canonical, hashable form of a (normalized) params dict for matching/equality."""
    return json.dumps(params, sort_keys=True)


def result_tuple_to_dict(result):
    """Convert an apply_template() (new, deleted, final) tuple to a named dict."""
    new_records, deleted_records, final_records = result
    return {
        "new_records": new_records,
        "deleted_records": deleted_records,
        "final_records": final_records,
    }


def result_dict_to_tuple(result):
    """Convert a named dc_apply_result dict back to an (new, deleted, final) tuple."""
    return (
        result.get("new_records", []),
        result.get("deleted_records", []),
        result.get("final_records", []),
    )


def load_overrides(path):
    """
    Load the overrides file. Format:

    {
      "<pr_number>": {
        "<providerId>": {
          "<serviceId>": {
            "<host>": [
              {
                "params": {...},
                "action": "ignore",
                "reason": "..."
              },
              {
                "params": {...},
                "action": "override_expected",
                "reason": "...",
                "dc_apply_result": {
                  "new_records": [...], "deleted_records": [...], "final_records": [...]
                }
              },
              {
                "params": {...},
                "action": "expect_error",
                "reason": "...",
                "exception": "InvalidData",
                "message": "..."
              }
            ]
          }
        }
      }
    }

    PR number stays the top-level key because different PRs can carry
    different versions of "the same" template (by providerId/serviceId)
    with legitimately different expected outcomes. Underneath, entries are
    nested by providerId/serviceId/host since that's how a human identifies
    a link; a host can hold several entries when multiple links in the same
    PR share a host but differ in params, so params is part of the match key.

    Returns a dict keyed by (pr_number, providerId, serviceId, host) mapping
    to a list of (params_dict, entry) pairs. Raises ValueError on malformed
    entries.
    """
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        raw = json.load(f)

    overrides = {}
    for pr_number_str, providers in raw.items():
        pr_number = int(pr_number_str)
        for provider_id, services in providers.items():
            for service_id, hosts in services.items():
                for host, entries in hosts.items():
                    for entry in entries:
                        ctx = (f"PR #{pr_number} {provider_id}.{service_id} "
                               f"host={host!r} params={entry.get('params')}")
                        action = entry.get("action")
                        if action not in OVERRIDE_ACTIONS:
                            raise ValueError(
                                f"overrides file: {ctx} has unknown action {action!r} "
                                f"(expected one of {', '.join(map(repr, OVERRIDE_ACTIONS))})"
                            )
                        if action == "override_expected" and "dc_apply_result" not in entry:
                            raise ValueError(
                                f"overrides file: {ctx} has action 'override_expected' "
                                f"but no 'dc_apply_result'"
                            )
                        exception = entry.get("exception")
                        if action == "expect_error" and not (
                                isinstance(exception, str) and exception):
                            raise ValueError(
                                f"overrides file: {ctx} has action 'expect_error' "
                                f"but no non-empty string 'exception'"
                            )
                        key = (pr_number, provider_id, service_id, host)
                        overrides.setdefault(key, []).append(
                            (params_key(entry.get("params", {})), entry)
                        )
    return overrides


def find_override(overrides, pr_number, provider_id, service_id, host, params):
    entries = overrides.get((pr_number, provider_id, service_id, host))
    if not entries:
        return None
    pkey = params_key(params)
    for entry_params_key, entry in entries:
        if entry_params_key == pkey:
            return entry
    return None


def add_override_entries(path, pr_number, action, reason, results):
    """
    Append override entries for every result in `results` whose status is
    'mismatch' or 'error', to the overrides file at `path`. For action
    'override_expected' only 'mismatch' results get an entry (storing the
    actual result); for 'expect_error' only 'error' results (storing the
    raised exception's class name and message). Existing entries
    for the same PR/providerId/serviceId/host/params are overwritten;
    everything else in the file is preserved. Returns a list of
    "providerId.serviceId host=... params=..." labels for what was written.
    """
    raw = {}
    if os.path.exists(path):
        with open(path) as f:
            raw = json.load(f)

    pr_key = str(pr_number)
    providers = raw.setdefault(pr_key, {})

    written = []
    for res in results:
        if res["status"] not in FAILING_STATUSES:
            continue

        template = res["template"]
        provider_id = template.get("providerId", "?")
        service_id = template.get("serviceId", "?")
        host = res["host"] or ""
        params = override_params(res["params"])
        label = f"{provider_id}.{service_id} host={host!r} params={params}"

        entry = {"params": params, "action": action, "reason": reason}
        if action == "override_expected":
            if res["status"] != "mismatch" or "actual_result" not in res:
                print(f"  WARNING: skipping {label}: no actual result available to "
                      f"store (status={res['status']})", file=sys.stderr)
                continue
            entry["dc_apply_result"] = result_tuple_to_dict(
                [strip_volatile(recs) for recs in res["actual_result"]]
            )
        elif action == "expect_error":
            if res["status"] != "error" or "exception" not in res:
                print(f"  WARNING: skipping {label}: no exception raised to store "
                      f"(status={res['status']})", file=sys.stderr)
                continue
            entry["exception"] = res["exception"]
            entry["message"] = res["exception_message"]

        hosts = providers.setdefault(provider_id, {}).setdefault(service_id, {}).setdefault(host, [])
        pkey = params_key(params)
        hosts[:] = [e for e in hosts if params_key(e.get("params", {})) != pkey]
        hosts.append(entry)
        written.append(label)

    with open(path, 'w') as f:
        json.dump(raw, f, indent=2)
        f.write("\n")

    return written


def decode_token(token):
    """Decode an editor-link token without verifying its signature."""
    compressed = base64.b64decode(unquote(token))
    raw = gzip.decompress(compressed)
    payload = json.loads(raw.decode('utf-8'))
    payload.pop("_signature", None)
    return payload


def get_editor_payloads(body):
    payloads = []
    for token in EDITOR_URL_PATTERN.findall(body):
        try:
            payloads.append(decode_token(token))
        except Exception as e:
            print(f"  WARNING: could not decode token: {e}", file=sys.stderr)
    return payloads


def strip_volatile(records):
    """Copy records dropping the ownership keys ('_dc', '_dc2'), for comparison purposes."""
    cleaned = []
    for rec in records:
        cleaned.append({k: v for k, v in rec.items() if k not in VOLATILE_KEYS})
    return cleaned


def sort_key(rec):
    return json.dumps(rec, sort_keys=True)


def records_equal(expected, actual):
    e = sorted((strip_volatile(expected)), key=sort_key)
    a = sorted((strip_volatile(actual)), key=sort_key)
    return e == a


def normalize_params(params):
    """
    The online editor stores params as {key: [value, ...]} (query-string-style,
    even for single-valued fields). apply_template()/resolve_variables() expect
    a plain {key: value} mapping, so collapse single-element lists.
    """
    normalized = {}
    for key, value in (params or {}).items():
        if isinstance(value, list):
            normalized[key] = value[0] if value else ""
        else:
            normalized[key] = value
    return normalized


def override_params(params):
    """
    The params an override entry for a link is stored and matched by: like
    normalize_params(), but a list of more than one element is kept in full
    (in the link's order), so links differing only after the first element
    (e.g. the editor's "group" selection) get different override keys.
    """
    keyed = {}
    for key, value in (params or {}).items():
        if isinstance(value, list) and len(value) > 1:
            keyed[key] = list(value)
        else:
            keyed[key] = normalize_params({key: value})[key]
    return keyed


def replay_payload(payload, compliance_mode=COMPLIANCE_LEGACY):
    """
    Re-run apply_template using the template/inputs embedded in the payload:
    "legacy" with the deprecated DomainConnect, "standard-strict" with
    domainconnectzone.v2.DomainConnect (issue #130).
    Returns (actual_result_tuple, error) - error is an exception if raised.
    The v2 result is turned into the recorded 3-tuple form: each change counts
    as a delete plus a create, and deleted records get '_delete': 1 like the
    recorded ones.
    """
    template = payload.get("template")
    if not template:
        return None, ValueError("payload has no 'template'")

    has_redir = any(r.get("type") in ("REDIR301", "REDIR302")
                     for r in template.get("records", []))
    redir = DEFAULT_REDIRECT_RECORDS if has_redir else None
    strict = compliance_mode == COMPLIANCE_STANDARD_STRICT
    try:
        if strict:
            dc = v2.DomainConnect(template=template, redir_template_records=redir)
            kwargs = {
                # The online editor applies templates regardless of flow;
                # replay syncBlock templates in the async flow so the default
                # "sync" mode does not refuse them (issue #65).  The legacy
                # API has no mode and no syncBlock check (#130).
                "mode": "async" if template.get("syncBlock") is True else "sync",
            }
        else:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                dc = DomainConnect(template=template, redir_template_records=redir)
            kwargs = {}
        actual = dc.apply_template(
            zone_records=json.loads(json.dumps(payload.get("zone_records", []))),
            domain=payload.get("domain", ""),
            host=payload.get("host", ""),
            params=normalize_params(payload.get("params", {})),
            group_ids=payload.get("group_ids") or None,
            ignore_signature=payload.get("ignore_signature", False),
            multi_aware=payload.get("multi_aware", False),
            **kwargs
        )
        if strict:
            actual = (
                list(actual.created) + [after for _, after in actual.changed],
                [dict(r, _delete=1) for r in
                 list(actual.deleted) + [before for before, _ in actual.changed]],
                list(actual.final),
            )
        return actual, None
    except Exception as e:
        return None, e


def compare_payload(payload, override=None, compliance_mode=COMPLIANCE_LEGACY):
    """
    Returns a dict describing the comparison outcome for one editor-test payload:
      {"status": "match"|"mismatch"|"error"|"ignored", "detail": ...}

    override, if given, is the entry from the overrides file matching this
    link's PR/providerId/serviceId/host/params. An "ignore" action
    short-circuits to status "ignored" without replaying the payload at all.
    An "override_expected" action substitutes its own dc_apply_result for the
    payload's before comparing. An "expect_error" action requires
    apply_template() to raise exactly the named exception class (matched by
    class name, subclasses do not count; the entry's "message" is not
    checked): status "expected_error" if it does, "error" if a different
    exception is raised, "mismatch" (with actual_result) if nothing is.

    "error" outcomes carry the raised exception's class name and message in
    "exception" / "exception_message".
    """
    action = override.get("action") if override is not None else None
    if action == "ignore":
        return {"status": "ignored", "detail": override.get("reason")}

    if action == "expect_error":
        return compare_expect_error(payload, override["exception"], compliance_mode)

    expected = payload.get("dc_apply_result")
    if override is not None and override.get("action") == "override_expected":
        expected = result_dict_to_tuple(override["dc_apply_result"])
    if not expected or len(expected) != 3:
        return {"status": "skipped", "detail": "no dc_apply_result in payload"}

    actual, error = replay_payload(payload, compliance_mode=compliance_mode)
    if error is not None:
        return error_outcome(error, f"{type(error).__name__}: {error}")

    expected_new, expected_deleted, expected_final = expected
    actual_new, actual_deleted, actual_final = actual

    mismatches = []
    for label, exp, act in (
        ("new_records", expected_new, actual_new),
        ("deleted_records", expected_deleted, actual_deleted),
        ("final_records", expected_final, actual_final),
    ):
        if not records_equal(exp, act):
            mismatches.append({
                "field": label,
                "expected": strip_volatile(exp),
                "actual": strip_volatile(act),
            })

    if mismatches:
        return {"status": "mismatch", "detail": mismatches, "actual_result": list(actual)}
    return {"status": "match", "detail": None}


def error_outcome(error, detail):
    return {
        "status": "error",
        "detail": detail,
        "exception": type(error).__name__,
        "exception_message": str(error),
    }


def compare_expect_error(payload, expected_exception, compliance_mode=COMPLIANCE_LEGACY):
    """Outcome for a link whose override expects apply_template() to raise."""
    actual, error = replay_payload(payload, compliance_mode=compliance_mode)
    if error is None:
        return {
            "status": "mismatch",
            "detail": [{
                "field": "exception",
                "expected": expected_exception,
                "actual": None,
                "message": f"expected {expected_exception}, "
                           f"but apply_template() raised nothing",
            }],
            "actual_result": list(actual),
        }
    actual_name = type(error).__name__
    if actual_name == expected_exception:
        return {"status": "expected_error", "detail": f"{actual_name}: {error}"}
    return error_outcome(error, f"expected {expected_exception}, got {actual_name}: {error}")


def template_id(template):
    return f"{template.get('providerId', '?')}.{template.get('serviceId', '?')}"


def check_pr(pr, overrides=None, compliance_mode=COMPLIANCE_LEGACY):
    """Return a report dict for one cached PR, or None if it has no usable test links.

    overrides must be the overrides of the given compliance_mode.
    """
    overrides = overrides or {}
    payloads = get_editor_payloads(pr["body"])
    if not payloads:
        return None

    results = []
    for payload in payloads:
        template = payload.get("template", {})
        saved_at = payload.get("saved_at")
        params = override_params(payload.get("params", {}))
        override = find_override(
            overrides, pr["number"],
            template.get("providerId", "?"), template.get("serviceId", "?"),
            payload.get("host", "") or "", params,
        )
        outcome = compare_payload(payload, override=override, compliance_mode=compliance_mode)
        results.append({
            "template_id": template_id(template) if template else None,
            "domain": payload.get("domain"),
            "host": payload.get("host"),
            "saved_at": saved_at,
            "template": template,
            "zone_records": payload.get("zone_records", []),
            "params": payload.get("params", {}),
            "group_ids": payload.get("group_ids", []),
            "ignore_signature": payload.get("ignore_signature", False),
            "multi_aware": payload.get("multi_aware", False),
            **outcome,
        })

    if not any(r["status"] in FAILING_STATUSES for r in results):
        overall = ("ok" if any(r["status"] in ("match", "expected_error") for r in results)
                   else "skipped")
    else:
        overall = "fail"

    return {
        "number": pr["number"],
        "compliance_mode": compliance_mode,
        "title": pr["title"],
        "merged_at": pr["merged_at"],
        "overall": overall,
        "results": results,
    }


def check_mode(prs_to_check, overrides, compliance_mode):
    """Check all given PRs in one compliance mode; returns the list of PR reports."""
    reports = []
    for pr in prs_to_check:
        report = check_pr(pr, overrides=overrides, compliance_mode=compliance_mode)
        if report is not None:
            reports.append(report)
    return reports


def print_mode_summary(compliance_mode, reports, total_prs):
    ok = [r for r in reports if r["overall"] == "ok"]
    failed = [r for r in reports if r["overall"] == "fail"]

    print(f"\n=== compliance_mode={compliance_mode} ===")
    print(f"Checked {len(reports)} PR(s) with test links "
          f"({total_prs - len(reports)} skipped, no test links found)")
    print(f"  OK:     {len(ok)}")
    print(f"  FAILED: {len(failed)}")

    for r in failed:
        print(f"\nFAIL [{compliance_mode}] PR #{r['number']}: {r['title']} ({r['merged_at']})")
        print(f"  https://github.com/{REPO}/pull/{r['number']}")
        for res in r["results"]:
            if res["status"] not in FAILING_STATUSES:
                continue
            print(f"  [{res['status']}] template={res['template_id']} "
                  f"domain={res['domain']} host={res['host']!r}")
            if res["status"] == "error":
                print(f"    {res['detail']}")
            else:
                for m in res["detail"]:
                    if "message" in m:
                        print(f"    {m['message']}")
                        continue
                    print(f"    field={m['field']}")
                    print(f"      expected: {json.dumps(m['expected'])}")
                    print(f"      actual:   {json.dumps(m['actual'])}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--limit", type=int, default=None,
                         help="Max number of NEW PRs to fetch from GitHub this run")
    parser.add_argument("--refresh", action="store_true",
                         help="Re-fetch all PRs from GitHub, ignoring the cache")
    parser.add_argument("--offline", action="store_true",
                         help="Check only the cached PRs and never contact GitHub. "
                              "Cannot be combined with --refresh or --limit.")
    parser.add_argument("--pr", type=int, default=None,
                         help="Only check a single PR number (must be cached or fetchable)")
    parser.add_argument("--compliance-mode", choices=COMPLIANCE_MODES, default=None,
                         help="Only run the pass for this compliance_mode "
                              "(default: run both, legacy then standard-strict)")
    parser.add_argument("--report", default=os.path.join(CACHE_DIR, "report.json"),
                         help="Path to write the JSON report")
    parser.add_argument("--full-report", action="store_true",
                         help="Include PRs/results that matched in the JSON report "
                              "(default: only PRs with a mismatch or error are written)")
    parser.add_argument("--overrides-legacy", default=DEFAULT_LEGACY_OVERRIDES_FILE,
                         help="Path to the overrides file of the legacy pass "
                              "(default: overrides.legacy.json next to this script)")
    parser.add_argument("--overrides-standard-strict", default=DEFAULT_STRICT_OVERRIDES_FILE,
                         help="Path to the overrides file of the standard-strict pass "
                              "(default: overrides.standard-strict.json next to this script)")
    parser.add_argument("--add-to-override-ignore", metavar="REASON", default=None,
                         help="For every currently-mismatching/erroring link in --pr, "
                              "add an 'ignore' entry to the overrides file of "
                              "--compliance-mode with this reason. "
                              "Requires --pr and --compliance-mode.")
    parser.add_argument("--add-to-override-result", metavar="REASON", default=None,
                         help="For every currently-mismatching link in --pr, add an "
                              "'override_expected' entry to the overrides file of "
                              "--compliance-mode with this reason, storing the library's "
                              "current actual output as the new expected result. "
                              "Requires --pr and --compliance-mode.")
    parser.add_argument("--add-to-override-error", metavar="REASON", default=None,
                         help="For every currently-erroring link in --pr, add an "
                              "'expect_error' entry to the overrides file of "
                              "--compliance-mode with this reason, storing the class name "
                              "and message of the exception the link raises now. "
                              "Requires --pr and --compliance-mode.")
    args = parser.parse_args()

    add_flags = {
        "ignore": args.add_to_override_ignore,
        "override_expected": args.add_to_override_result,
        "expect_error": args.add_to_override_error,
    }
    add_flags = {action: reason for action, reason in add_flags.items() if reason}
    flag_names = "--add-to-override-ignore/--add-to-override-result/--add-to-override-error"
    adding_override = bool(add_flags)
    if len(add_flags) > 1:
        print(f"{flag_names} are mutually exclusive", file=sys.stderr)
        return 1
    if adding_override and args.pr is None:
        print(f"{flag_names} require --pr", file=sys.stderr)
        return 1
    if adding_override and args.compliance_mode is None:
        print(f"{flag_names} require --compliance-mode", file=sys.stderr)
        return 1

    overrides_paths = {
        COMPLIANCE_LEGACY: args.overrides_legacy,
        COMPLIANCE_STANDARD_STRICT: args.overrides_standard_strict,
    }
    modes = [args.compliance_mode] if args.compliance_mode else list(COMPLIANCE_MODES)
    overrides = {mode: load_overrides(overrides_paths[mode]) for mode in modes}

    if args.offline and (args.refresh or args.limit is not None):
        print("--offline cannot be combined with --refresh or --limit", file=sys.stderr)
        return 1

    known = {} if args.refresh else load_cache()
    if args.refresh:
        rewrite_cache({})

    if args.offline:
        if not known:
            print(f"--offline: no cached PRs in {PR_CACHE_FILE}", file=sys.stderr)
            return 1
        if args.pr is not None and args.pr not in known:
            print(f"--offline: PR #{args.pr} is not in the cache", file=sys.stderr)
            return 1
        print(f"Offline: using {len(known)} cached PR(s)")
    elif args.pr is None or args.pr not in known or args.refresh:
        print("Fetching merged PRs from GitHub" +
              (f" (limit {args.limit})" if args.limit else "") + "...")
        fetched_new = []
        for pr in fetch_merged_prs(known.keys(), limit=args.limit, stop_at_pr=args.pr):
            append_cache(pr)
            known[pr["number"]] = pr
            fetched_new.append(pr["number"])
        print(f"  fetched {len(fetched_new)} new PR(s); cache now has {len(known)} PR(s)")

    if args.pr is not None:
        if args.pr not in known:
            print(f"PR #{args.pr} not found (not merged, or beyond fetch limit)", file=sys.stderr)
            return 1
        prs_to_check = [known[args.pr]]
    else:
        prs_to_check = list(known.values())

    reports_by_mode = {mode: check_mode(prs_to_check, overrides[mode], mode) for mode in modes}

    if adding_override:
        mode = args.compliance_mode
        path = overrides_paths[mode]
        (action, reason), = add_flags.items()
        pr_report = next((r for r in reports_by_mode[mode] if r["number"] == args.pr), None)
        if pr_report is None or not any(res["status"] in FAILING_STATUSES
                                         for res in pr_report["results"]):
            print(f"\nNo mismatching/erroring links found for PR #{args.pr} "
                  f"(compliance_mode={mode}); nothing added to overrides.")
        else:
            written = add_override_entries(path, args.pr, action, reason,
                                            pr_report["results"])
            print(f"\nAdded {len(written)} '{action}' override entry/entries for PR #{args.pr} "
                  f"(compliance_mode={mode}) to {path}: {', '.join(written)}")
            overrides[mode] = load_overrides(path)
            reports_by_mode[mode] = check_mode(prs_to_check, overrides[mode], mode)

    report_modes = {}
    any_failed = False
    for mode in modes:
        reports = reports_by_mode[mode]
        print_mode_summary(mode, reports, len(known))
        ok = [r for r in reports if r["overall"] == "ok"]
        failed = [r for r in reports if r["overall"] == "fail"]
        any_failed = any_failed or bool(failed)
        report_modes[mode] = {
            "checked": len(reports),
            "ok": len(ok),
            "failed": len(failed),
            "reports": reports if args.full_report else failed,
        }

    os.makedirs(os.path.dirname(os.path.abspath(args.report)), exist_ok=True)
    with open(args.report, 'w') as f:
        json.dump({"modes": report_modes}, f, indent=2)
    print(f"\nReport written to {args.report}"
          + ("" if args.full_report else " (failures only; pass --full-report for everything)"))

    return 1 if any_failed else 0


if __name__ == "__main__":
    sys.exit(main())
