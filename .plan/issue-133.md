# Issue #133: TXT data in templates is presentation format (draft-05 Section 6.2)

Part of plan #86. Branch `fix/issue-133-txt-presentation-format`, based on and targeting
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial`. Worktree `/home/vscode/wt-133`.

## Goal
Draft-05 Section 6.2 "Data": for TXT, `data` contains TXT-DATA (RFC 1035) in presentation
format; for a single `<character-string>` the leading and trailing `"` MAY be omitted even if
the value contains a space. Today the library uses template TXT `data` raw, quotes included,
in both APIs, so a template `"Hello World"` gives the text `"Hello World"` (with quotes), and
an identical existing record (rdata `"Hello World"`) is not recognised.

Related spec text:
- Section 3 `dc-prop-value = *( dc-prop-char / dc-rdata-escape )`, "DNS presentation format
  (RFC 9499)"; `dc-prop-char = %x20-7E`; `dc-rdata-escape = "\" ( 3DIGIT / %x21-7E )`.
  Section 8.3.2 "Name/Value Pairs": each parameter value MUST conform to `dc-prop-value`.
  So parameter values are presentation-format fragments too.
- Section 10.4 TXT conflict modes: Prefix = "any other TXT record on the same host whose value
  starts with txtConflictMatchingPrefix" ("value" not defined further).
- Section 6.2 Generic Record Type `data`: canonical presentation format (RFC 3597 or type
  specific).

## Status
| # | Step | Status |
|---|------|--------|
| 1 | Analysis of the TXT data flow, template cache numbers | done |
| 2 | Open questions to the user (below) | done: all decided, recommendation each time |
| 3 | Tests first (compliance cases, augmentations, legacy overrides, known failures) | done: red as expected (103 failing runs, all TXT presentation cases, the 3 #133 cases and test_txtutil) |
| 4 | Implementation | done: `txtutil.parse_txt_data`, apply (both APIs) and validate_template |
| 5 | Full test suite, regression check (both passes), overrides | done (see Round 1) |
| 6 | CLAUDE.md, docs, PR | CLAUDE.md, README.adoc, compliance/README.md, CHANGELOG, Sphinx rst done; PR open |

## Analysis: how TXT data flows today

- **Template record data** (`_process_records`, DomainConnectImpl.py ~1415): `data` is passed
  through `resolve_variables(..., 'data')` and then copied unchanged into the new record by
  `process_txt_record` (`'data': template_record['data']`). No parsing of quotes or escapes.
  `validate_template` (#81) only checks that `data` is a string and the `%` syntax.
- **Variable substitution**: parameter values are inserted as is (#68/#69, never re-scanned).
  They are not checked against `dc-prop-value`; quotes, backslashes, spaces and non-ASCII all
  pass into `data`.
- **Zone-record model**: TXT `data` of input zone records is compared and returned as a plain
  Python string. The library itself never quotes, splits or unescapes it. In practice callers
  (and all tests) store the decoded text, joined, without quotes (e.g. `v=spf1 ... ~all`).
- **Identical-record comparison** (`ownership._compare_value`): TXT `data` compared as an
  exact string (case preserved, `_NORMALISE_CASE_PRESERVE`).
- **txtConflictMatchingPrefix** (`process_txt_record`): `zone_record['data'].startswith(prefix)`
  on the zone record's string.
- **SPF**: `spfutil.is_spf_record(data)`, `parse_spf_record(data)`, `build_spf_record` work on the
  string; SPF records built from SPFM are plain text (`v=spf1 ... ~all`), never quoted or split.
- **Compliance harness** (`test/compliance_utils.py`): `to_library` turns compliance TXT rdata
  into the library model by `"".join(txt_strings(rdata))` (decoded, joined text); `to_compliance`
  quotes the text with `quote_txt` (escapes `"`, `\`, controls as `\DDD`, splits every 255
  characters). README: TXT compared by the concatenation of its character-strings. So the
  harness already treats the library `data` as decoded joined text; template `data` is passed
  to the library unchanged.
- **Custom types** (`process_custom_record`): `data` substituted and passed through as is
  (opaque presentation string); `@`/empty rejected. Compared as exact string.
- **Known failures** (#133): `duplicate_skip_txt`, `duplicate_skip_txt_at_vs_empty`,
  `duplicate_dont_skip_txt_case_diff` (compliance/apply/identical_records.yaml). Their strict
  augmentations still list the old quoted rdata in `changed`/`created`
  (`'"\"Hello World\""'`); these must be updated with the fix. Their legacy overrides
  (`skip_legacy`) record today's legacy result.

### Numbers: tests in this repo
- compliance suite: 246 TXT `data` values (templates and records); 243 unquoted, 3 quoted
  (the three #133 cases), none with a backslash; 17 unquoted with a space; 1 empty
  (`param_empty_data_txt`, expects rdata `""`).
- project-specific YAML (`test/test_definitions`): 830 TXT `data` values, all unquoted, none
  with a backslash.

### Numbers: regression tool cache (tools/pr_regression_check/.cache/prs.jsonl)
3403 cached PRs, 6566 editor-test links (3 links do not decode), 3641 distinct templates.
- 3274 distinct TXT template records: **all unquoted**; 0 contain `"`; 0 contain `\`;
  0 with leading/trailing whitespace; 1121 unquoted with a space; 819 data is exactly one
  `%variable%`, 1947 more contain a variable; 1480 use `txtConflictMatchingMode: Prefix`
  (no prefix contains a quote); 8 plain TXT records with SPF content.
- Zone records: no link has any input zone record.
- Parameter values substituted into TXT data: 5313 values; 491 with a space; 219 longer than
  255 characters (DKIM keys); **7 values with `"` in 3 PRs**, 0 with `\`:
  - PR 834 (3 links): `dkim_value` = `"v=DKIM1; ... p=MIIB...0c" "V1PR...QAB"`, template data
    `%dkim_value%`: a full quoted two-string value.
  - PR 3567 (2 links): `dkimData` = `"v=DKIM1;k=rsa;p=VEVTVA=="`, template data `%dkimData%`.
  - PR 1014 (2 links): `dkimPublicKey` = `MIIB...LQ" "DuYi...AQAB`, template data
    `v=DKIM1; k=rsa; p=%dkimPublicKey%`: the parameter injects a `" "` string break into an
    unquoted template value.
- TXT records returned: 8159; 221 longer than 255 characters (all from parameters); 7 contain
  `"` (the 3 PRs above).
- So for real templates the change matters only through parameter values (3 PRs / 7 links);
  literal template data never uses quotes or escapes.

## Open questions (for the user)

### Q1. What does `data` of a TXT zone record hold in the library model?
Applies to input zone records and to every output record (created, deleted, changed, final).
- (a) Decoded text: the character-strings joined, no quotes, no escapes (what the tests and
  the compliance harness assume today, and what most callers store). The template data is
  parsed from presentation format to this text. String boundaries are lost
  (`"a" "b"` == `"ab"`, as in the compliance comparison rule). Splitting into strings of at
  most 255 octets for DNS is the caller's job.
- (b) Presentation format, in and out (canonical quoted strings). Every caller must change its
  zone input (`v=spf1 ~all` -> `"v=spf1 ~all"`) and output handling; SPF, Prefix and identical
  matching must parse it.
- (c) Decoded text in `data` plus an optional new field with the list of character-strings, to
  keep boundaries.
Recommendation: (a). Impact on v4.7.2 callers: zone input unchanged; output differs only when
the template data (after substitution) is in quoted form or has escapes. In the cache that is
PR 834 and PR 3567 (5 links): they now get `v=DKIM1; ...` instead of `"v=DKIM1; ..." "..."`.
A caller that has stored presentation format in `data` for existing records will no longer see
them as identical to a template record (it did by accident before, only for raw-identical
strings). (b) breaks every caller; (c) adds a field nobody needs today.

### Q2. Template data syntax: quoted form, unquoted form, escapes
Proposed reading (on the value after substitution, see Q3):
- Quoted form: the value starts with `"`. It must be one or more quoted character-strings
  separated by white space: `"a"`, `"a" "b"`. Inside quotes `\"`, `\\`, any `\X` (X
  printable) gives X, `\DDD` gives the octet DDD (0-255). Joined to one text.
- Unquoted form: the value does not start with `"`. It is one character-string, taken whole
  (spaces included, per Section 6.2).
Sub-questions:
- Q2.1 Escapes in the unquoted form (`a\"b`, `a\059b`): (a) decoded as in RFC 1035
  (`\X` -> X, `\DDD` -> octet); (b) taken literally (today). Recommendation: (a), the spec says
  presentation format and `dc-prop-value` includes `dc-rdata-escape`. Cache impact: none (no
  backslash anywhere).
- Q2.2 A bare `"` inside the unquoted form (`a"b`, or PR 1014's `p=AB" "CD`): (a) literal
  character (today's text); (b) error; (c) a string boundary (`p=AB` + `CD`, the parameter
  author's intent in PR 1014). Recommendation: (a) literal, no behaviour change for PR 1014
  (2 links); (c) is a guess beyond RFC 1035 and the spec.
- Q2.3 Malformed quoted form: unbalanced quote (`"abc`), text after a closing quote without
  space (`"a"b`), unquoted text between quoted strings (`"a" b`), a `\DDD` above 255, a
  trailing lone `\`. (a) error; (b) lenient fallback to the unquoted form (raw text).
  Recommendation: (a) error. Error class as in #79: a value written literally in the template
  (no variable) raises `InvalidTemplate`; a value that is malformed only after substitution
  raises `InvalidData`.
- Q2.4 `\DDD` octets above 127 and non-ASCII text: the model is a Python `str`. (a) the octets
  of the decoded string are UTF-8-decoded, invalid UTF-8 -> `InvalidData`; (b) each `\DDD` is
  one code point (Latin-1, as the harness's `txt_strings` does today). Recommendation: (a);
  non-ASCII characters written directly stay as they are.
- Q2.5 White space: leading/trailing white space outside quotes in the quoted form is ignored;
  in the unquoted form it is kept as is (today). Recommendation: as stated (cache: no data with
  leading/trailing white space).
- Q2.6 Empty: `""` and an empty value both give the empty text (`param_empty_data_txt`
  expects rdata `""`). Recommendation: as stated.
- Q2.7 `@` stays a literal `@` (earlier decision, QA Q13 "Keep literal").

### Q3. Is the data parsed before or after variable substitution?
- (a) After: the whole substituted value is parsed (Q2). Parameter values are
  presentation-format fragments, as Section 3 `dc-prop-value` says. A parameter may bring its
  own quotes (`"a" "b"`) or escapes. Works for PR 834 and PR 3567 (the stored DKIM key becomes
  the intended text). A parameter with an unbalanced quote in a quoted template value gives
  `InvalidData`.
- (b) Before: the literal template value is parsed; parameter values are inserted into the
  decoded text as raw text (a `"` or `\` in a parameter is literal). PR 834/3567 keep literal
  quotes in the TXT text (today's output), contrary to `dc-prop-value`.
- (c) After, but the template's own quoting decides the form: parameters inside a quoted
  template string are decoded as escapes only, structure comes from the template.
Recommendation: (a). It follows Section 3 and the real usage in the cache. Impact: 5 links in
2 PRs change output (in each API that gets the fix); PR 1014 depends on Q2.2.

### Q4. Values longer than 255 octets
- (a) No splitting or length check in the library: `data` is the joined text of any length;
  the caller splits it into strings of at most 255 octets (compliance README: rdata split into
  strings of at most 255). A quoted string longer than 255 octets in the template is accepted
  too.
- (b) Reject a quoted character-string longer than 255 octets (RFC 1035), keep (a) for the
  unquoted form.
- (c) Reject any text over 255 octets unless the template splits it.
Recommendation: (a). 221 returned TXT records in the cache are over 255 characters (DKIM keys
from parameters, unquoted form); (c) would break them all, (b) is a rule no real template hits
today but adds an error case.

### Q5. txtConflictMatchingPrefix: matched against what?
- (a) The decoded text of the existing zone record (`data` in the Q1 (a) model), as today.
- (b) The presentation form of the zone record (prefix would have to include the leading `"`).
Recommendation: (a). The prefix grammar is printable ASCII; all 1480 Prefix records in the
cache use prefixes such as `v=DKIM1`, `google-site-verification=`, which only make sense on
the text. No change in behaviour under Q1 (a).

### Q6. SPF: detection and merge on the joined text?
- (a) Yes: SPF detection (`v=spf1` / `v=spf1 `), the SPFM merge and the rebuild work on the
  decoded joined text of the zone record (as today); the rebuilt SPF record is returned as
  text (no quoting, no splitting). A plain TXT template record in quoted form
  (`"v=spf1 -all"`) is decoded first, so it is an SPF record for later SPFM merges and the
  #76 one-SPF-record checks.
- (b) Keep SPF on the raw value.
Recommendation: (a); consistent with Q1 (a) and the compliance comparison rule. No cache
impact (the 8 SPF TXT template records are unquoted).

### Q7. Does the change apply to the legacy (deprecated) API too?
- (a) Both APIs (legacy is not bug-preserving, standing rule). The 3 legacy overrides of the
  #133 cases are removed (`skip_legacy` dropped if nothing else differs); the legacy pass of
  the regression tool changes for the same 5 links (overrides.legacy.json entries).
- (b) v2 only; legacy keeps the raw data, its overrides stay with a "Legacy behaviour. Under
  draft-05 (#133) instead: ..." reason.
Recommendation: (a), per the standing rule; the user decides.

### Q8. validate_template: check the literal TXT data syntax?
- (a) Yes: `validate_template` / `create_template` / `update_template` reject literal
  (variable-free) TXT data that is malformed presentation format (Q2.3) with `InvalidTemplate`
  (#81 style, naming the record index and field). Data with a variable is checked at apply
  time only.
- (b) No, apply-time checks only.
Recommendation: (a); it is a template syntax MUST in the same sense as the other #81 checks.
Cache: no template would be rejected (no quotes, no backslashes).

### Q9. Custom (generic) record types
Section 6.2: generic `data` is the canonical presentation format (RFC 3597 or type specific).
- (a) Out of scope: keep passing the custom `data` through as an opaque presentation string
  (today), compared as an exact string.
- (b) Also parse/canonicalise custom data (e.g. a `TYPE16` / `\#` form of TXT, or CAA quoting).
Recommendation: (a); a separate issue if ever needed.

### Q10. New compliance cases (they add value to the compliance suite: protocol behaviour any
provider can check with plain DNS records)
Proposed, `apply` (kind `both`), file `compliance/apply/record_types.yaml` or a new
`txt_data.yaml`:
- `txt_data_quoted_single`: `"Hello World"` -> rdata `"Hello World"` (one string).
- `txt_data_unquoted_space`: `Hello World` -> one string `Hello World` (if not already
  covered).
- `txt_data_several_strings`: `"abc" "def"` -> text `abcdef`.
- `txt_data_escaped_quote_backslash`: `"say \"hi\" \\o/"` -> text `say "hi" \o/`.
- `txt_data_decimal_escape`: `"a\059b"` -> `a;b`.
- `txt_data_unquoted_escape` (per Q2.1).
- `txt_data_unbalanced_quote_error`: literal `"abc` -> error.
- `txt_data_param_quoted`: data `%v%`, `v` = `"x y"` -> `x y`; and `v` = `"a" "b"` -> `ab`
  (per Q3).
- `txt_data_param_unbalanced_error`: data `"%v%"` with `v` = `a"b` -> error (per Q3 (a)).
- `txt_data_quoted_identical_split`: zone has `"ab" "c"`, template `"abc"` -> identical, kept
  (compliance compares the concatenation).
- `txt_prefix_quoted_template`: Prefix conflict where the template data is quoted.
- `spf_merge_existing_split_strings`: an SPFM merges into an existing SPF record given as
  several strings.
- `validate_template`: literal TXT data unbalanced quote -> rejected; quoted several strings
  -> accepted; escapes -> accepted (per Q8).
Each gets an augmentation entry (exception class for errors; `created`/`deleted`/`changed`);
if legacy differs (Q7 (b)), `skip_legacy` plus an override. PR 1014's injected `" "` (Q2.2)
could be a project-specific case only if the user wants it recorded.

## Possible spec findings (not posted)
- Section 6.2 lets the quotes of a single character-string be omitted "even if space character
  is present", which RFC 1035 does not; it does not say whether escapes apply in that form, or
  what a bare `"` inside it means.
- Section 3 `dc-prop-value` says parameter values are presentation format, but not how they
  combine with the template's quoting (a parameter inside a quoted string, or a parameter that
  brings its own quotes).
- No word on character-strings longer than 255 octets (who splits).
- Section 10.4 Prefix: "value starts with" is not defined for multi-string TXT records
  (concatenation vs. first string vs. presentation form).

## Decisions (user, all as recommended)
- Q1 (a): TXT zone record `data` is decoded text (strings joined, no quotes, no escapes), on
  input and output, both APIs. Template data is parsed into this form; the caller splits into
  strings of at most 255 octets.
- Q2.1 (a): escapes in the unquoted form are decoded as in RFC 1035.
- Q2.2 (a): a bare `"` inside the unquoted form stays a literal character (PR 1014 unchanged).
- Q2.3 (a): malformed quoted data is an error: `InvalidTemplate` when written literally in the
  template, `InvalidData` when it comes from substitution (#79 pattern).
- Q2.4 (a): `\DDD` octets are decoded as UTF-8; `InvalidData` if that fails.
- Q2.5: white space outside the quotes is ignored in the quoted form, kept in the unquoted form.
- Q2.6: `""` and an empty value both give the empty text.
- Q2.7: `@` stays a literal `@`.
- Q3 (a): parse after substitution; parameters are presentation-format fragments.
- Q4 (a): no splitting and no length check.
- Q5 (a): `txtConflictMatchingPrefix` is matched against the decoded text.
- Q6 (a): SPF detection and the SPFM merge/rebuild work on the decoded joined text.
- Q7 (a): both APIs. Remove the three legacy overrides and the KNOWN_FAILURES entries, update
  the stale augmentations, record the 5 changed links (PRs 834, 3567) in both regression
  overrides as a user-confirmed intended change. Any other regression difference: stop.
- Q8 (a): validate_template / create_template / update_template reject malformed literal TXT
  data with `InvalidTemplate`.
- Q9 (a): custom types out of scope; their data stays opaque.
- Q10: the compliance set is approved as listed; each case gets an augmentation entry. The
  PR 1014 mid-value `" "` case is project-specific only.

## Round 1: implementation notes
- New module `domainconnectzone/txtutil.py`: `parse_txt_data(value)` (raises `InvalidData`).
- `_process_records` (both APIs): TXT `data` is checked literally first
  (`_check_literal_txt_data`, `InvalidTemplate`), then decoded after substitution
  (`InvalidData`). `validate_template` checks literal TXT data (`check_record_syntax`).
- Quoted form detection: the first non-white-space character is `"` (Q2.5: white space
  outside the quotes is ignored), so ` "a"` is the quoted form, `a "b"` the unquoted form.
- Escape errors (backslash at the end, `\D`/`\DD` without three digits, `\DDD` above 255)
  are errors in the unquoted form too (it decodes escapes, Q2.1).
- Legacy overrides of the three #133 cases could not simply be removed: legacy still differs
  for other reasons. `duplicate_skip_txt` and `duplicate_skip_txt_at_vs_empty`: legacy
  multi-aware never skips an identical record (#75), so the tracking run adds a second record;
  `duplicate_dont_skip_txt_case_diff`: legacy keeps the new record's own TTL (#74). The
  overrides now record that, with the matching reason. Likewise the new case
  `d05_txt_data_quoted_identical_split` has `skip_legacy` and a legacy override (#75, tracking).
- New compliance cases: `compliance/apply/txt_data.yaml` (13 cases, kind both) and 3
  `validate_template` cases in `record_values.yaml`; project-specific
  `txt_data_unquoted_param_with_quote_literal` (PR 1014) in strict and legacy
  `process_records_tests.yaml`; unit tests `test/test_txtutil.py`.
- Regression check: only the 5 expected links (PR 834: 3, PR 3567: 2) changed, in both passes;
  recorded with `--add-to-override-result` in both override files.
