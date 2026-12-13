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
| 8 | Merge target if moved, PR ready, CI, merge (`--merge`) | target merged (#75, #101, #69, #104); 9 `expect_error` InvalidData overrides recorded for the 5 approved PRs; both regression passes green (2725/2725 each); pytest 829 passed (incl. tools), 198 xfailed; PR ready, CI, merge |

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
    "unmergeable raises" and Q10 stay strict-only.
  - **Q11 (user decision):** (a2) legacy compares terms with `spf_term_key` for terms that parse
    and with an exact string match for terms that don't; (b2) a legacy merge outputs the Q6
    rebuild; (c1) repeated `spfRules` terms are added once, and new legacy records are built from
    the de-duplicated terms with single spaces. Legacy and strict share one merge path
    (`merge_spf_terms(..., strict=False)`). The only differences are validation,
    unmergeable-raises and Q10.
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

- #69 (PR #102) will remove `d05_spfm_macro_merge` from `known_failures.py`. Merge the target branch
  in when it lands; the conflict there is expected and mechanical.

- **Q12 (user decision):** record the 5 Templates PRs (1289, 1278, 3093, 1086, 3050) in
  `overrides.standard-strict.json` as expected `InvalidData`, using `--pr N --compliance-mode
  standard-strict --add-to-override-result "<reason>"`. Cause A reason: "`spfRules` contains an `all`
  term, rejected by draft-05 §6.2 (#78)". Cause B reason: "a malformed parameter value gives an
  invalid SPF term (#78)". If the tool can't express an expected exception: BLOCKED. Only these 5
  are approved.
- Q11 implemented (commit "SPFM: term-level merge and rebuild in legacy mode too"): pytest 717
  passed, 238 xfailed; unittest OK. Regression after Q11: legacy 2725/2725 OK; standard-strict
  2720 OK, 5 failed. These are the same 5 PRs and causes as Q12, so Q11 adds no new failure.

- **Q13 (user decision): (a) as a separate tools PR.** A separate agent is adding an
  `expect_error` override action and a flag that writes it to `tools/pr_regression_check/`
  (branch `tools/regcheck-expect-error`). #78 does not change the tool and writes no overrides
  until that PR is merged. The coordinator will then give the exact command for recording the
  5 approved entries.

- **Least-restrictive rule (user decision, added to #78):** draft-05 §6.2 SPFM text: "In case
  several sources specify the same rule with a different policy DNS Provider SHOULD apply the
  least restrictive one as a result. 'soft failure' SHOULD be preferred over 'hard failure',
  'neutral' SHOULD be preferred over 'soft failure'." Today `spf_term_key` includes the qualifier,
  so `-include:x` and `~include:x` both end up in the merged record.
- **Q14 (user decision, all recommendations accepted):** "same rule" means the same term apart
  from the qualifier, compared with the Q5 normalisation.
  - (a) Order: `+`/none > `?` > `~` > `-`.
  - (b) It applies across all sources: terms within one `spfRules`, and a template term against a
    term already in the existing record. Duplicates already inside the existing record are left
    alone unless a new term is involved.
  - (c) An existing rule keeps its position, and a winning new term replaces only its text. A rule
    found only among the new terms goes where it first appears among them. On a tie (same
    qualifier after normalisation) the earlier term stays (existing before new). When the existing
    record holds the rule more than once, the first occurrence is the one compared and replaced.
  - (d) Modifiers are excluded: `exp=` keeps the Q3 rule, unknown modifiers are de-duplicated.
    `all` is left out of the rule. Terms that do not parse (legacy) are exact-match only.
  - (e) Both modes.
  - Implemented with TDD (b4d305f): unit tests in `test_spf.py`, 4 strict and 2 legacy YAML cases.
    `test_other_qualifier_added` was superseded by Q14 and renamed `test_other_qualifier_same_rule`.
    pytest 738 passed, 238 xfailed; unittest OK. Regression: legacy 2725/2725 OK; standard-strict
    2720 OK, 5 failed: the same 5 approved PRs (1289, 1278, 1086, 3093, 3050), so nothing new.
  - Open spec questions (the user will raise them; do NOT change behaviour because of them):
    (1) is the least-restrictive rule sane, given that it can reduce security (`+` wins, an
    existing `-` gets loosened)? (2) should `all` be allowed in `spfRules` after all?

- #104 merged (ce04e4c): recorded with `--add-to-override-error`, giving exactly 9 `expect_error` entries
  (`InvalidData`) in `overrides.standard-strict.json`: 1289 ('' and www), 1278 ('' and mail),
  3093 (''), 1086 ('' and mail), 3050 ('' and demo). Nothing else was written.
- #69 merged (18e4d3a): `known_failures.py` conflict resolved mechanically (#68/#69 blocks removed
  as in the target; the #78 block stays removed). `d05_spfm_macro_merge` and
  `d05_spfrules_invalid_6` pass now.

## Open questions
none for #78. Open spec questions (user): see Q14 notes (least-restrictive rule vs security;
`all` in `spfRules`).

