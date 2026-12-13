# Issue #66: groupId parameter matching no template record must raise an error

Part of plan #86. Branch `fix/issue-66-groupid-no-match`, based on and targeting
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial`.

## Goal
§10.3: "If the "groupId" parameter is supplied but no record in the template carries a
"groupId" that matches any of the specified identifiers (i.e., the active record set consists
solely of ungrouped records or is empty), the DNS Provider MUST return an error and MUST NOT
make any changes to the zone." Today `process_records` silently applies only the ungrouped
records (or nothing).

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR | done (PR #103) |
| 2 | Decisions: exception type, multi-groupId semantics | done (Q1: B; Q2: A provisional) |
| 3 | Shared "active record" helper (reusable by #67, #82): interface + failing unit tests | done: `InvalidGroupId`, `is_active_record`, `get_active_records`, `check_group_ids_match` stubs; `GroupIdTests` in test_DomainConnect.py |
| 4 | Remove #66 entries from `test/known_failures.py`; add per-RR-type cases; see them fail | done: 29 failures, all the new or de-listed #66 tests (NotImplementedError / exception not raised) |
| 5 | Implement the no-match check in `process_records` (standard-strict only) | done |
| 6 | Full test suite (pytest + unittest discover) | done: pytest 714 passed, 202 xfailed; unittest OK (202 expected failures) |
| 7 | Regression check `tools/pr_regression_check/` (legacy + standard-strict) | BLOCKED: legacy 2725/2725 ok; standard-strict 3 PRs fail (see below) |
| 8 | CLAUDE.md update | open |
| 9 | PR ready, CI, merge (`--merge`) | open |

## Existing tests (from #85, known failures for #66)
- `d05_group_no_match_raises`, `d05_group_no_grouped_records_raises` (draft05_process_records_tests)
- `d05_at_group_no_match_raises` (draft05_apply_template_tests)
- `d05_seq_group_no_match_zone_unchanged` (draft05_process_records_sequence_tests)
- `group_apply_none_matching` (standard-strict/process_records_tests; legacy counterpart expects no-op)
- `redir301_with_groupid_filtered_out` (standard-strict/process_records_redir_tests; legacy counterpart expects no-op)
- All expect `exception: InvalidData`. `d05_group_partial_match_applies` (already passing) expects
  a partial match to apply.

## Decisions / notes
- Worktree is at `/home/vscode/wt-issue-66` (`/workspaces` is not writable).
- **Compliance modes: standard-strict only** (user rule / plan #86: "a groupId that matches no
  record is an error instead of a no-op" is a deliberate draft-05 change). Legacy keeps the
  no-op; the `legacy/` cases `group_apply_none_matching` and `redir301_with_groupid_filtered_out`
  keep passing.
- "No changes to the zone": `process_records` works on a normalised copy of `zone_records`, so
  raising before any record is processed leaves the caller's list untouched.
- Scope: `process_records` / `apply_template` only. `get_records_variables` and groups is #82;
  `groupId` in `_dc2` entries and multi-aware re-apply is #67.

## Decisions (user)
- **Q1 exception type: B.** New `InvalidGroupId`, subclass of `InvalidData`, exported in the
  `domainconnectzone` namespace next to the other exceptions. Raised under standard-strict only.
  Direct tests assert `InvalidGroupId` and that it is an `InvalidData`. The #85 YAML cases keep
  expecting `InvalidData`. Documented in CLAUDE.md (Exceptions section and where relevant).
- **Q2 several groupIds: A, confirmed by the user.** Raise only when none of the given ids
  matches a record's `groupId`; unknown extra ids are ignored (§10.3 wording).

## BLOCKED – decision needed

### Q3: standard-strict regression pass fails on 3 PRs (all `InvalidGroupId`)
Legacy pass: 2725 checked, 0 failed. Standard-strict pass: 2725 checked, 3 failed. Two causes:

**Cause 1 – recorded test used a groupId that matches no record (intended §10.3 change).**
The Online Editor run passed `groupId=1000`. The templates either have no grouped records
(`verify`, `subdomain`) or only the groups `main`/`www` or `dkim`/`dmarc`/`spf`. The recorded
result is "ungrouped records applied" (or nothing at all). Under draft-05 this is exactly the
error #66 introduces.
- https://github.com/Domain-Connect/Templates/pull/3573 (socketcloud.co.il verify, website,
  subdomain; group_ids `['1000']`)
- https://github.com/Domain-Connect/Templates/pull/3433 (socketcloud.co.il website, subdomain,
  mail; group_ids `['1000']`)

**Cause 2 – empty groupId parameter (`group_ids == ['']`).**
The Online Editor run sent an empty `groupId` (param `group: ['']`); the templates have no
grouped records. Legacy treats `['']` as "a group was given" too (it is truthy, so grouped
records would be filtered out), but there were none here, so everything applied.
- https://github.com/Domain-Connect/Templates/pull/2496 (prodmail.io mail, mail-ses,
  mail-ses-full; group_ids `['']`)

Options:
- **A. Both causes are intended.** You add entries for the 3 PRs to
  `overrides.standard-strict.json` (I may not add overrides). Code unchanged.
- **B. Cause 1 intended (override for #3573, #3433); empty-string ids are "not supplied".**
  `check_group_ids_match` (and, for consistency, `is_active_record`) ignore empty-string ids:
  `['']` behaves like no groupId parameter, in both modes or standard-strict only (sub-choice:
  changing filtering in legacy would be a behaviour change for `['', 'g1']`-style input; the
  check itself is strict-only anyway). PR #2496 then passes without an override.
- **C. Treat Cause 2 as caller-side.** The empty value is a query-string artefact the DNS
  provider should strip before calling the library; the regression tool (tools agent) could
  map `['']` to `None`. Override or tool change, not a library change.

Recommendation: **B, ignoring empty-string ids in the check only (standard-strict)**, leaving
legacy filtering untouched: §10.3 is about a groupId that is "supplied", and an empty value is
best read as not supplied. Cause 1 needs an override from you either way.

## Open questions
- Q3 above.
