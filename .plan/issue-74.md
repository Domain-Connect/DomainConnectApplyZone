# Issue #74: RRset TTL reconciliation (draft-05 §10.2 step 8.b.i, plan #86, D4)

## Goal
Decision D4 (#86/#74): a rendered record that joins an existing RRset (same
owner name and type) surviving the apply takes that RRset's TTL (lowest of the
existing TTLs if they already differ). Existing records are never changed, so
the return value keeps its shape. Rendered records forming an RRset on their own
get the lowest of their TTLs. Adopting the existing TTL beats the TTL policy
(D3, #72). Mode split per the #85 tests: standard-strict only; the legacy
counterparts (`custom_caa_no_conflict_delete`, `duplicate_dont_skip_txt_case_diff`,
`multi_reapply_txt_with_multi_instance`, `txt_matching_mode_none`,
`txt_matching_mode_prefix`) pin today's behaviour.

Known failures to remove: the 18 entries tagged 74 in `test/known_failures.py`.

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree from target (e7ee6ff), plan file, draft PR | in progress |
| 2 | Read D4, tests, code; collect design questions | |
| 3 | Failing tests for open edge cases (per RR type) | |
| 4 | Implement (end of process_records, standard-strict) | |
| 5 | Remove known failures; full suite | |
| 6 | Regression check (both passes) | |
| 7 | CLAUDE.md, docstrings; merge target; PR ready, CI, merge | |

## Open questions
(collected in step 2)

## Decisions
- D4 (user, #74 comment): see Goal.
