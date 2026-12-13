# Issue #84: `qs2dict` decoding (D7)

Part of plan #86. Branch `fix/issue-84-qs2dict-decoding`, based on and targeting
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial` (at e104c54).
Worktree: `/home/vscode/wt-issue-84` (`/workspaces` is not writable).

## Goal
Decision D7 (issue #84 comment, plan #86):
- `qs2dict` percent-decodes names and values per RFC 3986 (draft-05 §8.3.2, §9.2.1).
  `+` stays a literal plus (`a=x+y` -> `x+y`; a space is `%20`). Split on the first `=` only.
- `qsfilter` works on the raw string: no decoding, no re-encoding (§8.3.4 step 6), and also
  splits on the first `=` only (today `a=b=c` raises `ValueError` in both functions).
- Document the contract in docstrings and README (and CLAUDE.md).

Today: `qs2dict('a=1&b=x%2By')` -> `{'a': '1', 'b': 'x%2By'}`; `qs2dict('a=b=c')` -> `ValueError`.

## Scope
- In: `domainconnectzone/qsutil.py`, its tests, README / docstrings / CLAUDE.md for qsutil.
- Out: `verify_sig` accepting `sig` raw / percent-decoded / form-decoded, key-label checks,
  public-key fragments: #83 (its YAML cases `d05_sig_percent_encoded`, `d05_sig_form_decoded`
  stay registered under #83). `qs2dict`/`qsfilter` are not called anywhere in the library
  (only re-exported in `__init__.py`), so `apply_template` / `process_records` /
  `resolve_variables` are untouched and the regression tool is not required (will run anyway
  as a sanity check before finishing).

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR | done: draft PR #107 |
| 2 | Tests: remove the 8 #84 entries from `known_failures.py`; see them fail | done: all 8 fail (4 `ValueError` on `=` in value, 4 values/names not decoded) |
| 3 | Design questions to the user | done: all recommendations accepted |
| 4 | Additional tests for the decided edge cases (malformed `%`, filter-name matching) | done: 10 new YAML cases, `expect.invalid` in the harness; all new cases except `d05_qs_filter_malformed_value_kept_raw` fail before the fix |
| 5 | Implement in `qsutil.py` | done: strict `_percent_decode` helper; pytest 856 passed, 184 xfailed; unittest OK |
| 6 | Docstrings, README, CLAUDE.md | done: qsutil module/function docstrings, `verify_sig` `qs` param docstring, README query-string section + changed-behaviour note (double decoding), CLAUDE.md qsutil entry |
| 7 | Full test suite (pytest + unittest discover), regression check sanity run | done: pytest 856 passed, 184 xfailed; unittest OK (184 expected failures); regression check 2725 PRs OK in both passes, 0 failed |
| 8 | PR ready, CI, merge (`--merge`) | done: PR #107, CI green (3.7–3.12), merged with a merge commit |

## Decisions / notes
- Duplicate names: last value wins. Already fixed by the existing test
  `test_query_string_with_duplicate_keys` and the YAML suite header; not a question.
- Segments without `=`: `qs2dict` drops them, `qsfilter` keeps them (existing tests); unchanged.
- Known-failure entries handled here: `d05_qs_filter_equals_in_filtered_value`,
  `d05_qs_filter_equals_in_value`, `d05_qs_parse_equals_in_value`,
  `d05_qs_parse_filtered_equals_in_value`, `d05_qs_parse_name_decoded`,
  `d05_qs_parse_percent_decoded`, `d05_qs_parse_percent_space`, `d05_qs_parse_utf8`.

## Resolved decisions (were: BLOCKED – decision needed)
The user accepted all recommendations:
- **Q1 (a): both modes, no API change.** `qsutil` gets no `compliance_mode`. README notes the
  double-decoding risk for callers that already `unquote` the result.
- **Q2 (c): strict.** A `%` not followed by two hex digits raises, and so does invalid UTF-8;
  both raise `InvalidData`.
- **Q3 (a): both filters compare the decoded name.** `qsfilter` still outputs kept segments raw.
- **Q4 (a):** #84 documents `qs2dict`/`qsfilter` and that `verify_sig`'s `qs` must be the raw
  `qsfilter` output; #83 documents the three `sig` forms.
- Duplicate names keep the last value; a segment without `=` is dropped by `qs2dict` and kept
  by `qsfilter` (existing tests).

Derived from the above (no new decision):
- `qs2dict` decodes every name and value, including values of filtered parameters, so a
  malformed escape anywhere in the input raises (D7: "percent-decodes names and values").
- `qsfilter` decodes names only (for the comparison), so a malformed name raises `InvalidData`,
  while values are never decoded and a malformed value is passed through raw.
- The `query_string` YAML suite gets `expect.invalid: true` ("the query string is rejected";
  Python: `InvalidData`), following `verify_signature`'s `valid: false`.

## Integration branch update
#77 merged (f694af8) while I worked. I merged the integration branch in (merge, no rebase); no
conflicts. After the merge: pytest 877 passed, 178 xfailed; unittest OK (178 expected failures);
regression check 2725 PRs OK in both passes, 0 failed.

## Notes for #83
- `verify_sig`'s `qs` contract is documented (docstring + README): raw received query string
  minus `sig`/`key`, i.e. `qsfilter(qs, ['sig', 'key'])`. #83 documents the three `sig` forms.
- `qsfilter` matches names after percent-decoding, so `si%67=...` is removed as `sig`; it
  raises `InvalidData` on a malformed escape in a *name* only. #83 should not percent-decode
  the `qs` it receives.
- If #83 accepts a percent-encoded `sig`, it can reuse the strict decoder
  `qsutil._percent_decode` (raises `InvalidData`; '+' stays '+'); mapping that to
  `InvalidSignature` is #83's call.
- `qs2dict` decodes the values of filtered parameters too, so a `sig` value with a malformed
  escape makes `qs2dict(qs, ['sig', 'key'])` raise `InvalidData`. A base64 `sig` (raw or
  `%2B`/`%2F`/`%3D`-encoded) is always well-formed.
