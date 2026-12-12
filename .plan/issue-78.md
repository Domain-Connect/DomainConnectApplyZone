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

draft-05 behaviour goes under `compliance_mode="standard-strict"` only (orchestrator prompt);
`legacy` keeps today's behaviour and the `test/test_definitions/legacy/` cases keep passing.

Design for reuse by #77 (SPF provenance): a standalone RFC 7208 term parser/validator and a
term-level merge helper, both independent of zone-record handling, so #77 can recompute the
merged record from per-instance terms stored in `_dc2`.

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR | done: PR #100 |
| 2 | Open questions answered (see BLOCKED) | blocked |
| 3 | Tests: remove #78 entries from `known_failures.py`, see them fail; add parser unit tests (failing) | todo |
| 4 | Implement parser + merge helper, wire into `process_spfm_record` (strict only) | todo |
| 5 | Full test suite (pytest + unittest discover) | todo |
| 6 | Regression check (`tools/pr_regression_check/`, legacy mode) | todo |
| 7 | CLAUDE.md update (SPFM conflict/merge rules) | todo |
| 8 | Merge target if moved (#75 in flight), PR ready, CI, merge (`--merge`) | todo |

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
- Modes: strict only (orchestrator prompt) — confirmation asked in Q1.

## BLOCKED – decision needed

### Q1. Compliance modes
The prompt says draft-05 behaviour goes under `standard-strict` only. Two parts of #78 are plain
bugs rather than new draft-05 rules: the substring check (`include:a.example` dropped when
`include:a.example.net` exists) and case-sensitive `v=spf1` detection (`V=SPF1` gives a second
SPF record). For #88 you chose to fix a bug in both modes.
- (a) Everything strict only; legacy stays byte-for-byte as today. Consistent with the prompt.
- (b) Validation and "unmergeable raises" strict only; the substring and case fixes in both modes.
  Changes legacy outputs (regression check might show differences).
**Recommendation: (a).**

### Q2. How strictly is SPF syntax parsed?
- (a) Full RFC 7208 §12 ABNF: mechanism names (case-insensitive), qualifiers, `ip4` (qnum 0–255,
  cidr 0–32), `ip6` (RFC 4291 via `ipaddress`, cidr 0–128), dual-cidr on `a`/`mx`, `domain-spec`
  as `macro-string domain-end` where `domain-end` is `"." toplabel ["."]` or a macro-expand
  (so `include:foo` without a dot is invalid), macro-string with letters `slodiphcrtv`,
  transformers and delimiters, `%%`/`%_`/`%-`; modifiers
  `redirect=`/`exp=`/`unknown-modifier` (`name "=" macro-string`).
- (b) Lighter check: known mechanism/modifier name + non-empty argument + valid macro syntax;
  no IP/CIDR range or `domain-end` checks.
Note: RFC 7208 restricts `c`, `r`, `t` macro letters to `exp=` text. I would accept them only
in `exp=` under (a).
**Recommendation: (a).** The draft says "MUST validate the syntax"; the #85 tests already use
dotted domains.

### Q3. Which terms are allowed in `spfRules`?
Version and `all` are rejected (issue). Open:
- `redirect=` in `spfRules`: merging it next to an `all` makes it ineffective, and an existing
  record with `redirect=` is defined as unmergeable. Options: reject (`InvalidData`) / accept.
- `exp=` in `spfRules`: RFC 7208 §6 allows at most one `exp=` per record. Options: reject always /
  accept, raising `InvalidData` only if the merged record would contain two different `exp=`.
- unknown modifiers (`foo=bar`): valid RFC 7208 syntax. Options: accept / reject.
**Recommendation:** reject `redirect=`; accept `exp=` with the duplicate check; accept unknown
modifiers (but never `v=...`, which syntactically looks like an unknown modifier).

### Q4. What counts as an unmergeable existing SPF record (→ `InvalidData`)?
Decided: contains `redirect=`, or contains a term that is not valid RFC 7208 syntax. Open:
- (i) no `all` term (e.g. `v=spf1 mx`). The issue body lists it as an example; the decision
  comment does not. Merging is technically possible (insert after the version).
- (ii) more than one SPF record at the host (RFC 7208 §4.5: permerror). Today the first is used.
- (iii) `all` not as the last mechanism (`v=spf1 -all mx`; terms after `all` are never evaluated).
- (iv) two `exp=` already present.
**Recommendation:** (i) mergeable; (ii) unmergeable; (iii) mergeable (new terms go before `all`
anyway, since they are inserted after the version); (iv) unmergeable (it is invalid per §6).

### Q5. Term equality for de-duplication
- (a) Exact string comparison of the term text.
- (b) Normalised: mechanism/modifier name case-insensitive, `+` qualifier equal to no qualifier,
  domain part case-insensitive outside macros (macro letters stay case-sensitive, since an
  uppercase letter means URL-encoding). Qualifier differences (`-include:x` vs `include:x`) are
  different terms either way.
**Recommendation: (b).**

### Q6. Output form of a merged record
- (a) Rebuild: `v=spf1` + new terms (in `spfRules` order, minus ones already present or repeated)
  + existing terms in original order and original text, joined by single spaces. `V=SPF1` and
  multiple spaces are normalised. This is the model #77 needs (recompute from terms).
- (b) Minimal edit: keep the existing string as is and insert the new terms after the version
  token.
If every term is already present: no new record, nothing deleted (as today and as
`spfm_rule_already_present` expects). A new record (no existing SPF) stays
`v=spf1 <terms> ~all`, terms de-duplicated. TTL handling unchanged.
**Recommendation: (a).**

### Q7. Validation point
`spfRules` validated after variable substitution (a `%var%` can expand to one or more terms;
before substitution it is not valid syntax). Recognising an existing SPF record: TXT data equal
to `v=spf1` or starting with `v=spf1 ` case-insensitively (RFC 7208 §4.5).
**Recommendation:** as described; please confirm.

### Q8. The two `%%` cases (`d05_spfm_macro_merge`, `d05_spfrules_invalid_6`)
They cannot pass before #69. Options:
- (a) Re-register them under #69 in `known_failures.py` (#69's PR removes them); cover macro
  parsing in this PR with direct unit tests of the parser.
- (b) Leave them under #78 with the existing comment; this issue is then not "complete" until #69.
**Recommendation: (a).**

### Q9. Parser unit tests
Besides the YAML cases, add a plain unittest module (e.g. `test/test_spf.py`) testing the parser
and merge helper directly (valid/invalid terms, macros, normalised equality). Also update the
CLAUDE.md test-layout table. OK?
**Recommendation:** yes.
