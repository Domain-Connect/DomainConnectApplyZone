# Issue #73: CNAME exclusivity against custom types, SPFM and SRV owner names (draft-05 §10.4)

Part of plan #86. Branch `fix/issue-73-cname-exclusivity`, from and targeting
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial` (be7d0d5).
Coordinate with #75 (identical records), #78/#77 (SPFM), #74 (RRset TTL),
#79 (IDN, owner-name comparison: one name-key helper for #79 to swap).

## Goal
§10.4: "A CNAME record conflicts with any other record on the same host,
including another CNAME, and any existing records conflict with a CNAME."
Today `_delete_map['CNAME']` misses custom types, SRV (by full owner name)
and NS-via-map (NS is deleted by `_delete_ns_above`); custom records, SPFM
and SRV never delete an existing CNAME. Known failures (5, #73):
`d05_cname_over_existing_caa`, `d05_cname_over_existing_srv`,
`d05_existing_cname_under_caa`, `d05_existing_cname_under_spfm`,
`d05_existing_cname_under_srv`. `d05_cname_over_existing_ns` passes already
(regression guard, user decision in #73: NS included).

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR | done |
| 2 | Read issue, spec, code; baseline; corpus impact; collect design questions | in progress |
| 3 | Design decisions from the user | todo |
| 4 | Tests (YAML strict, every RR type incl. custom; legacy if split) failing first | todo |
| 5 | Implementation (owner-name helper, per-type conflict marking) | todo |
| 6 | Remove #73 known failures; full test run | todo |
| 7 | Regression tool (both passes), corpus impact | todo |
| 8 | CLAUDE.md conflict rules, docs | todo |
| 9 | Finish: merge target, PR ready, CI, merge | todo |

## Baseline (be7d0d5)
pytest: 1467 passed, 49 xfailed.

## Findings

## Open questions

## Decisions
- (#73 comment) A CNAME conflicts with any other record at the same owner
  name, including NS. The "non-NS" exception in CLAUDE.md goes away.
