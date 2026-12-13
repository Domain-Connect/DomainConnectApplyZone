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
| 3 | Design questions to the user (see BLOCKED) | waiting |
| 4 | Additional tests for the decided edge cases (malformed `%`, filter-name matching, ...) | open |
| 5 | Implement in `qsutil.py` | open |
| 6 | Docstrings, README, CLAUDE.md | open |
| 7 | Full test suite (pytest + unittest discover), regression check sanity run | open |
| 8 | PR ready, CI, merge (`--merge`) | open |

## Decisions / notes
- Duplicate names: last value wins. Already fixed by the existing test
  `test_query_string_with_duplicate_keys` and the YAML suite header; not a question.
- Segments without `=`: `qs2dict` drops them, `qsfilter` keeps them (existing tests); unchanged.
- Known-failure entries handled here: `d05_qs_filter_equals_in_filtered_value`,
  `d05_qs_filter_equals_in_value`, `d05_qs_parse_equals_in_value`,
  `d05_qs_parse_filtered_equals_in_value`, `d05_qs_parse_name_decoded`,
  `d05_qs_parse_percent_decoded`, `d05_qs_parse_percent_space`, `d05_qs_parse_utf8`.

## BLOCKED – decision needed

### Q1. Compliance mode
`qsutil` has no `compliance_mode` today and the issue does not say whether #84 needs one.
- (a) Both modes, no API change (recommended). Undecoded values ending up in the zone and
  the `ValueError` on `=` are bugs; §8.3.2 is a MUST. Risk: a caller that already runs
  `unquote` on `qs2dict`'s result would now decode twice (`%2525` -> `%`); worth a changelog note.
- (b) Add `compliance_mode="legacy"` to `qs2dict` (default legacy, as #90): legacy keeps raw
  values but gets the `=` split fix; `standard-strict` decodes. Fully compatible, but the
  YAML harness would have to pass the mode, and the library default would keep the bug.

### Q2. Malformed percent-encoding
`urllib.parse.unquote` (default) leaves invalid escapes as is (`%zz` -> `%zz`, `a%` -> `a%`)
and replaces invalid UTF-8 with U+FFFD (`%E0` -> `�`), i.e. silently changes the value,
which §9.2.1 ("MUST reflect the exact original input value") argues against.
- (a) Lenient everywhere: plain `unquote` (`%zz` kept, bad UTF-8 -> U+FFFD). No new exceptions.
- (b) Lenient for `%` not followed by two hex digits (kept literally), but invalid UTF-8 raises.
- (c) Strict: both a malformed escape and invalid UTF-8 raise (recommended): no value is ever
  altered silently. Callers of `qs2dict` get a new exception.
For (b)/(c): which exception? Options: `InvalidData` (recommended; already the library's
"bad input data" exception, callers of `apply_template` already handle it), or `ValueError`
(stdlib-like, but unlike the rest of the library).

### Q3. Which name do the filters match?
`qs2dict(qs, filter_items)` and `qsfilter(qs, filter_items)` compare names against `filter_items`.
With decoding, an encoded name such as `si%67=...` (= `sig`) can occur.
- (a) Both compare the **decoded** name (recommended): `qsfilter` still emits the kept segments
  byte-for-byte raw, it only decodes the name for the comparison. Both functions then always
  agree on what is `sig`/`key`.
- (b) `qs2dict` compares the decoded name, `qsfilter` the raw name ("no decoding at all").
  `si%67=x` would be removed from the params but stay in the signing input.
- (c) Both compare the raw name.

### Q4. Scope of the documentation
D7 also asks to document the `verify_sig` contract (`qs` raw; `sig` raw, percent-decoded or
form-decoded). Accepting the three `sig` forms is #83's code change (its tests are registered
under #83).
- (a) #84 documents `qs2dict`/`qsfilter` and states in the `verify_sig` docstring/README that
  `qs` must be the raw `qsfilter` output; the `sig` forms are documented by #83 together with
  its implementation (recommended).
- (b) #84 documents the full D7 contract now, including `sig` forms that do not work yet.
