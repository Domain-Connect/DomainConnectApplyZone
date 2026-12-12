# Issue #78: `spfRules` validation and term-level SPF merge

Part of plan #86. Branch `fix/issue-78-spfrules-parser`, based on and targeting
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial` (at e65be52).
Worktree: `/home/vscode/wt-issue-78`.

## Goal
draft-05 §6.2 "SPF Rules": `spfRules` MUST contain only RFC 7208 §5 mechanism and modifier
terms, without `v=spf1` and without the terminating `all`; the DNS Provider MUST validate the
syntax before merging. §9.4: an existing TXT record that makes merging impossible is handled
like a conflict. Decision in #78 (see #86): a non-mergeable existing SPF record raises
`InvalidData`. Macros (`%{i}`, `%%`, `%_`, `%-`, RFC 7208 §7) must be accepted (D2 note in #78).

Today (`process_spfm_record`): no validation; "already present" is decided with `str.find`
(substring); existing SPF is detected with case-sensitive `startswith('v=spf1 ')`; records with
`redirect=` or invalid terms are merged blindly.

Validation and "unmergeable raises" go under `compliance_mode="standard-strict"` only. The substring
fix and case-insensitive `v=spf1` detection apply in both modes (Q1). The legacy YAML cases must pass.

Design for reuse by #77 (SPF provenance): a standalone RFC 7208 term parser/validator and a
term-level merge helper, both independent of zone-record handling, so #77 can recompute the
merged record from per-instance terms stored in `_dc2`.

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR | done: PR #100 |
| 2 | Open questions answered | done: Q1–Q9 decided (see Decisions), Q4 (iii) confirmed |
| 3 | Tests: remove #78 entries from `known_failures.py`, see them fail; add parser unit tests (failing) | done: interface stubs + `test/test_spf.py`; new strict and legacy YAML cases; the 2 `%%` cases moved to #69; all new and unregistered cases fail as expected before the fix |
| 4 | Implement parser + merge helper, wire into `process_spfm_record` | done: helpers in `DomainConnectImpl.py`; `process_spfm_record(..., strict)` |
| 5 | Full test suite (pytest + unittest discover) | done: pytest 649 passed, 263 xfailed; unittest OK (263 expected failures) |
| 6 | Regression check (`tools/pr_regression_check/`, legacy mode) | done: 2725 PRs OK, 0 failed (before and after merging #75) |
| 7 | CLAUDE.md update (SPFM conflict/merge rules) | done: SPFM rule + `test_spf.py` row |
| 8 | Merge target if moved (#75 in flight), PR ready, CI, merge (`--merge`) | target merged (#75, 92e7059); tests green (699 passed, 238 xfailed); blocked on empty spfRules before `gh pr ready` |

## Findings
- #85 cases for #78: `d05_spfrules_invalid_1..6`, `d05_spfm_term_not_substring`,
  `d05_spfm_existing_redirect_raises`, `d05_spfm_existing_invalid_term_raises`,
  `d05_spfm_uppercase_version_recognised`, `d05_spfm_macro_merge`.
- `d05_spfm_macro_merge` and `d05_spfrules_invalid_6` use `%%` in `spfRules`. Without #69
  (not merged) `resolve_variables` raises `MissingParameter: No value for parameter ''` for
  both, so they cannot pass in this PR regardless of the parser.
- Existing strict SPFM cases (`spfm_merge_new`, `spfm_merge_existing`, `spfm_rule_already_present`,
  ... in `standard-strict/process_records_tests.yaml`) were already rewritten by #85 to use valid
  terms (`include:foo.example`); they must keep passing.

## Decisions
- Exception type for invalid `spfRules` and for a non-mergeable existing record: `InvalidData`
  (issue + decision comment in #78).
- **Q1 (b):** validation and "an unmergeable record raises" apply under standard-strict only.
  The substring fix and the case-insensitive `v=spf1` detection apply in BOTH modes.
  The user's general rule: legacy is NOT a bug-preserving mode; plain bug fixes go into both
  modes. Add or adjust legacy YAML cases to match.
  - **Legacy fix, user decision (overrides my earlier "contiguous token sequence" reading):**
    term by term in legacy too. Each `spfRules` term is checked on its own against the
    existing record's terms, and only the missing ones are added. Validation,
    "unmergeable raises" and Q10 stay strict-only. Still open, see Q11: whether Q5
    (normalised comparison) and Q6 (rebuilt record) carry over to legacy.
- **Q2 (b), lighter check:** known mechanism/modifier name, non-empty argument where one is
  required, valid macro syntax. No IP, CIDR or domain-end checks.
- **Q3:** reject `redirect=` in `spfRules`. Accept `exp=`, but raise `InvalidData` if the merged
  record has two different `exp=`. Accept unknown modifiers (`name=macro-string`), but never `v=...`.
- **Q4:** an existing SPF record is unmergeable (`InvalidData`) if it has `redirect=`, an invalid
  term, more than one SPF record at the host (ii), or two `exp=` already (iv). (i) no `all` term:
  mergeable.
  (iii) `all` not the last mechanism: mergeable, built as Q6(a) implies. Example: `v=spf1 a -all mx`
  + `include:x.example` gives `v=spf1 include:x.example a -all mx`. A test covers it.
  **Confirmed by the user** (coordinator message).
- **Q5 (b):** terms compare normalised: names case-insensitive, `+` the same as no qualifier,
  domain case-insensitive outside macros, macro letters case-sensitive.
- **Q6 (a):** rebuild as `v=spf1` + new terms (in `spfRules` order, without duplicates or terms
  already present) + existing terms in their original order and text, joined by single spaces.
  If every term is present: no new record, nothing deleted. The output must be deterministic,
  because #75's identical-record check compares the merged SPF with the existing record.
- **Q7:** validate after variable substitution. A record is SPF if its data is exactly `v=spf1` or
  starts with `v=spf1 `, compared case-insensitively.
- **Q8 (a):** move `d05_spfm_macro_merge` and `d05_spfrules_invalid_6` to #69 in
  `known_failures.py`; cover macros with direct parser unit tests.
- **Q9:** add `test/test_spf.py` (parser and merge unit tests) and update the CLAUDE.md test-layout table.
- Coordination: #75 is active in parallel and adds an identical-record check for SPFM. Merge the
  target branch in when #75 lands; ask if a conflict is not mechanical.

- #75 merge: conflict in `process_spfm_record` (not mechanical in text, mechanical in intent): kept
  the #78 rewrite and applied #75's rule there. In standard-strict, when every rule is already
  present, the existing record is returned unchanged (original data and TTL) instead of None, so
  #75 handles it as an identical record and, multi-aware, adds the new owner. A `_replace`d SPF
  record still returns None (that is the #76 territory).

- **Q10 (a):** an empty `spfRules` (empty or only whitespace after substitution) raises
  `InvalidData` under standard-strict. Done: `parse_spf_rules` raises; YAML cases
  `d05_spfrules_empty_raises`, `d05_spfrules_whitespace_only_raises`,
  `d05_spfrules_empty_after_substitution_raises`.
- Target moved: #101 (9545b62) changed the regression tool. It now runs a legacy pass and a
  standard-strict pass by default, and both must be green. The overrides files are
  `overrides.legacy.json` and `overrides.standard-strict.json`. Merged in cleanly; run with no
  mode flag. A new failure in either pass means BLOCKED; never add overrides myself.

## Open questions
see BLOCKED

