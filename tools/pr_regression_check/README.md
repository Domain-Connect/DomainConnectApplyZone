# PR regression check

Replays the "Online Editor test results" links recorded in merged
[Domain-Connect/Templates](https://github.com/Domain-Connect/Templates) pull
requests through this repo's `apply_template()`, and flags any pull request
whose recorded result no longer matches what the library produces today.

## When to run this

Run it after any change to `apply_template`, `process_records`, or
`resolve_variables` in `DomainConnectImpl.py`, before considering the change
done:

```bash
.venv/bin/python tools/pr_regression_check/check_pr_regressions.py
```

Every link is replayed twice (issue #130): a `legacy` pass with the
deprecated `DomainConnect` and a `standard-strict` pass with
`domainconnectzone.v2.DomainConnect` (see [Compliance modes](#compliance-modes)). The exit code is non-zero if either
pass fails.

A new failure means the change altered externally-observed behavior for a
real, previously-tested template. Treat it like an unexpectedly failing
unit test — stop and ask the user whether it's an intended behavior change
(record it in that mode's overrides file, see below) or a regression to fix.

## Usage

```bash
# Check everything cached so far (first run fetches from GitHub)
.venv/bin/python tools/pr_regression_check/check_pr_regressions.py

# Fetch up to N additional not-yet-cached merged PRs, then check everything cached
.venv/bin/python tools/pr_regression_check/check_pr_regressions.py --limit 500

# Check only the cached PRs, without contacting GitHub
.venv/bin/python tools/pr_regression_check/check_pr_regressions.py --offline

# Check one specific PR (fetches it if not already cached)
.venv/bin/python tools/pr_regression_check/check_pr_regressions.py --pr 1842

# Ignore the cache and re-fetch everything from GitHub
.venv/bin/python tools/pr_regression_check/check_pr_regressions.py --refresh

# Run only one compliance-mode pass (default: both, legacy then standard-strict)
.venv/bin/python tools/pr_regression_check/check_pr_regressions.py --compliance-mode standard-strict

# Include PRs/results that matched in the JSON report too (default: errors only)
.venv/bin/python tools/pr_regression_check/check_pr_regressions.py --full-report

# Use different overrides files (defaults: overrides.legacy.json for the legacy pass,
# overrides.standard-strict.json for the standard-strict pass, next to this script)
.venv/bin/python tools/pr_regression_check/check_pr_regressions.py --overrides-legacy /path/to/overrides.legacy.json \
    --overrides-standard-strict /path/to/overrides.standard-strict.json
```

Requires the `gh` CLI, authenticated with access to
`Domain-Connect/Templates` (public repo, so any authenticated token works).

Where GitHub is not reachable, e.g. in a sandbox, run the tool once on a
machine that has access, copy `.cache/prs.jsonl` to the same path and use
`--offline`. It checks only what is in the cache, so newer PRs are missing
until the file is copied again. `--offline` cannot be combined with
`--refresh` or `--limit`, and fails if the cache is empty.

PRs are fetched newest-first and cached in `.cache/prs.jsonl` (gitignored),
one JSON object per line, so repeated runs only fetch PRs not already seen.
A JSON report is written to `.cache/report.json`, with one section per
compliance mode that ran:

```json
{
  "modes": {
    "legacy":          {"checked": 2704, "ok": 2704, "failed": 0, "reports": []},
    "standard-strict": {"checked": 2704, "ok": 2704, "failed": 0, "reports": []}
  }
}
```

A link's status is one of `match`, `mismatch`, `error`, `expected_error`
(see `expect_error` under [Overrides](#overrides)), `ignored` or `skipped`;
a PR fails if any of its links is `mismatch` or `error`.

By default `reports` only includes PRs that mismatched or errored; pass
`--full-report` to include every checked PR, matches included. Each PR
report carries its pass (`compliance_mode`). Each result includes the full
`apply_template()` inputs (`template`, `zone_records`, `params`,
`group_ids`, `ignore_signature`, `multi_aware`) so a failure can be
reproduced directly without going back to the PR body.

## How it works

Each editor-test link encodes a gzip+base64 token (same format the
Templates repo's own `check_pr_description.py` decodes) containing:

- `template` — the exact template dict that was tested
- `zone_records`, `domain`, `host`, `group_ids`, `params` — the
  `apply_template()` inputs used
- `ignore_signature`, `multi_aware` — `apply_template()` flags
- `dc_apply_result` — the `(new_records, deleted_records, final_records)`
  tuple `apply_template()` returned at test time (the tool converts this to
  a named `{new_records, deleted_records, final_records}` dict internally
  and whenever it writes one out, so nothing depends on tuple position)

Templates with `syncBlock: true` are replayed with `mode="async"`: the
online editor applies templates regardless of flow, while `apply_template()`
refuses them in its default `mode="sync"` (issue #65). All other templates
are replayed with the default `mode="sync"`.

The tool decodes the token (without attempting signature verification —
the HMAC key is a private secret of the Templates repo's CI, and we trust
the GitHub PR body as the source of truth here), re-runs `apply_template()`
with the token's own embedded template and inputs, and diffs the result
against the stored `dc_apply_result`. Using the token's embedded template
(rather than the template file as it stands in the Templates repo today)
isolates "did this library's behavior change" from "did the template change
after the test was recorded".

The comparison ignores each record's ownership metadata, the entire `_dc`
and `_dc2` keys: `id` is a fresh random UUID on every `multi_aware` run and
will never match a stored result, `standard-strict` writes `_dc2` (#87)
where the recorded result has `_dc`, and the metadata's shape may
legitimately evolve independently of `apply_template()` correctness. Only
DNS data and which records are new/deleted/final are compared.

## Compliance modes

The pass names are those of the former `compliance_mode` values (#90, never
released). The `legacy` pass replays with the deprecated
`DomainConnect` (pre-draft-05 behaviour, no `mode` argument, no `syncBlock`
check) and the `standard-strict` pass with `domainconnectzone.v2.DomainConnect` (draft-05; its
`ApplyResult` is compared as the 3-tuple, each change counting as a delete plus
a create, with `_delete: 1` on the deleted records). The tool runs both
passes, legacy first; `--compliance-mode legacy|standard-strict`
runs only one. The console prints one summary block per mode, and every
`FAIL` line names its mode, e.g. `FAIL [standard-strict] PR #1842: ...`.

The recorded results come from the online editor, which has legacy
behaviour. Draft-05 fixes that change outcomes only under
`standard-strict` (e.g. identical records kept, #75) are therefore expected
to make the strict pass differ from the recording. Such intended
differences are recorded in the strict pass's own overrides file,
`overrides.standard-strict.json`, never in `overrides.legacy.json`; each mode
reads only its own file. Like any other new failure, ask the user before
recording one.

### REDIR301/REDIR302 caveat

Templates using `REDIR301`/`REDIR302` require the caller to supply
`redirect_records` — placeholder records standing in for the DNS
provider's own redirect infrastructure. The editor token doesn't carry
these (they aren't template test state), so the tool supplies a fixed
`127.0.0.1` / `::1` pair, confirmed against a real PR's recorded result to
match what the online editor itself uses as its default fixture.

## Tests

Unit tests for the tool (override actions and writing override entries,
on synthetic templates; no GitHub access) live next to it in
`test_check_pr_regressions.py` and are collected by the repo's `pytest` run:

```bash
.venv/bin/python -m pytest tools/pr_regression_check/
```

## PRs without test links

A merged PR with no decodable "Online Editor test results" link is skipped
(not flagged as a failure) but is still cached, so it isn't re-fetched from
GitHub on the next run.

## Overrides

Some flagged discrepancies are known and not worth re-litigating on every
run — e.g. a bug in the online editor's own test tool rather than a real
library regression, or an expected result you know is stale for reasons
unrelated to `apply_template()`. These go in `overrides.legacy.json` (legacy pass)
or `overrides.standard-strict.json` (standard-strict pass), sitting next to
the script and committed to git (pass `--overrides-legacy` /
`--overrides-standard-strict` to use a different path). Both files have the
same format.

Each pass reads only its own file. An entry that corrects a wrong
recording (e.g. an online-editor bug, like PR #840) is valid in both modes,
so it must go into **both** files; an intended draft-05 difference goes
only into `overrides.standard-strict.json`.

The file is keyed `<pr_number> -> <providerId> -> <serviceId> -> <host> -> [entries]`.
PR number stays the top-level key because different PRs can carry different
versions of "the same" template (by providerId/serviceId) with legitimately
different expected outcomes; providerId/serviceId/host is how a human
identifies a link within a PR. A host can hold several entries when
multiple links in the same PR share a host but differ in params (e.g. a
different `domain`), so each entry also carries the `params` it applies to
— a link only matches an entry when PR number, providerId, serviceId, host,
*and* params all match.

The editor records every param as a list (`{"domain": ["example.com"]}`).
In an entry's `params`, a one-element list is written as its single value
(`"domain": "example.com"`) and an empty list as `""`. A list with more than one
element, in practice the editor's `group` selection, is kept in full and in the link's
order (`"group": ["spf", "dmarc"]`). An entry therefore matches only the link with
exactly that list. Links that differ only after the first element, or only in
order, each need their own entry. (For the replay itself, `apply_template()` still
gets only the first element of each list. The selected groups reach it through the
token's `group_ids`.)

```json
{
  "840": {
    "spinlab.studio": {
      "casino": {
        "sub": [
          {
            "params": {"domain": "example.com", "host": "sub"},
            "action": "ignore",
            "reason": "Why this is being ignored, ideally with a link to context."
          }
        ]
      }
    }
  },
  "1234": {
    "some.provider": {
      "some-service": {
        "@": [
          {
            "params": {"domain": "example.com", "host": ""},
            "action": "override_expected",
            "reason": "The recorded result predates fix #NN; this is the corrected expectation.",
            "dc_apply_result": {
              "new_records": [],
              "deleted_records": [],
              "final_records": []
            }
          }
        ]
      }
    }
  },
  "5678": {
    "some.provider": {
      "email": {
        "@": [
          {
            "params": {"domain": "example.com", "host": ""},
            "action": "expect_error",
            "reason": "Intended draft-05 rejection (#78): spfRules must not contain an all term.",
            "exception": "InvalidData",
            "message": "Invalid SPF term '~all': spfRules must not contain an \"all\" term"
          }
        ]
      }
    }
  }
}
```

- `"ignore"` skips the link entirely (status `ignored` in the report); the
  payload is not even replayed.
- `"override_expected"` replaces the token's stored `dc_apply_result` with
  the one given here before comparing against the library's actual output
  — use this when you know what the correct expected result should be,
  rather than just wanting to silence the check.
- `"expect_error"` expects `apply_template()` to raise the exception named
  in `exception`, matched by class name only (e.g. `"InvalidData"`, not
  `"domainconnectzone.DomainConnectImpl.InvalidData"`); subclasses do not
  count. Use it when a draft-05 change intentionally rejects a recorded
  link. The link needs no recorded `dc_apply_result`. Outcomes:
  - exactly that exception raised: status `expected_error`, counted as OK;
  - nothing raised: status `mismatch` ("expected InvalidData, but
    apply_template() raised nothing"), with the actual result kept, so
    `--add-to-override-result` can replace the entry if the rejection is
    lifted later;
  - a different exception raised: status `error` ("expected InvalidData,
    got MissingParameter: ...").

  `message` records the exception message for the reader; it is
  informational and never checked, so wording changes don't break the
  check.

Unknown `action` values, an `override_expected` entry missing
`dc_apply_result`, or an `expect_error` entry without a non-empty string
`exception` fail loudly at startup rather than being silently ignored.

### Adding overrides from the CLI

Rather than hand-editing the overrides files, you can add entries directly
for a specific PR's currently-failing link(s):

```bash
# Add an "ignore" entry (with reason) for every mismatching/erroring link in PR #840,
# legacy pass (writes overrides.legacy.json)
.venv/bin/python tools/pr_regression_check/check_pr_regressions.py --pr 840 \
    --compliance-mode legacy \
    --add-to-override-ignore "Editor tool bug, not a library regression: see PR discussion"

# Add an "override_expected" entry, accepting the library's current output
# as the new expected result, for every currently-mismatching link in PR #1234,
# standard-strict pass (writes overrides.standard-strict.json)
.venv/bin/python tools/pr_regression_check/check_pr_regressions.py --pr 1234 \
    --compliance-mode standard-strict \
    --add-to-override-result "Intended draft-05 change (#75): identical records are kept"

# Add an "expect_error" entry, recording the exception each currently-erroring
# link in PR #1289 raises (class name and message) as the expected outcome,
# standard-strict pass (writes overrides.standard-strict.json)
.venv/bin/python tools/pr_regression_check/check_pr_regressions.py --pr 1289 \
    --compliance-mode standard-strict \
    --add-to-override-error "Intended draft-05 rejection (#78): invalid spfRules"
```

All three flags require `--pr` and `--compliance-mode` and are mutually
exclusive; they write only to that mode's overrides file and only ever
touch links belonging to that PR. Only links currently reporting `mismatch`
or `error` are considered; links that already match (or already raise their
expected exception) are left untouched.
`--add-to-override-ignore` writes an entry for both. `--add-to-override-result`
skips `error` links (there is no actual result to store), and
`--add-to-override-error` skips `mismatch` links (there is no exception to
store), each with a warning. `--add-to-override-error` writes one entry per
`error` link, taking `exception` and `message` from what that link raises
now, so check the PR's errors before running it. Existing entries elsewhere in the file are preserved;
re-running for the same providerId/serviceId/host/params overwrites just
that entry.
