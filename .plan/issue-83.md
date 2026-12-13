# Issue #83: public key retrieval / signature verification (draft-05 §6.4, §8.3.4)

Part of plan #86. Branch `fix/issue-83-signature`, target
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial`.

## Goal
Make `sigutil.get_publickey` and `DomainConnect.verify_sig` follow §6.4 / §8.3.4
and decision D7:
1. Concatenate all character-strings of each TXT record.
2. Malformed `p=` (and other parse errors) fail verification instead of crashing.
3. Fragment consistency: distinct `p` indices; `a`/`t` equal across fragments.
4. Validate `key` as a single `dc-key-label`.
5. `sig` accepted raw (percent-encoded), percent-decoded or form-decoded (D7);
   `qs` stays raw. Document both in CLAUDE.md and README.adoc.

Known failures to remove from `test/known_failures.py` (all #83):
d05_pubkey_duplicate_index, d05_pubkey_each_fragment_split_over_strings,
d05_pubkey_fragment_split_over_strings, d05_pubkey_malformed_index,
d05_sig_form_decoded, d05_sig_key_with_dot_rejected,
d05_sig_key_record_split_over_strings, d05_sig_malformed_key_record,
d05_sig_percent_encoded.

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR | done |
| 2 | Read issue, D7, tests, spec; collect design questions | done |
| 3 | Design decisions from the user | done |
| 4 | Tests: existing #85 tests cover items 1–5; add tests for decided details (YAML + test_sigutil.py) | done (fail as expected) |
| 5 | `get_publickey`: join strings, strict `p`, duplicate `p`, parse errors -> None | done |
| 6 | `sig` normalisation (D7) | done (`sigutil._normalize_sig`, lazy import of `qsutil._percent_decode` to avoid an import cycle) |
| 7 | `key` label validation | done; BLOCKED on existing test, see below |
| 8 | Remove #83 known failures; full test run | todo |
| 9 | Regression check (only if apply_template/process_records/resolve_variables touched) | todo |
| 10 | Docs: CLAUDE.md, README.adoc (three `sig` forms, raw `qs`, key label) | todo |
| 11 | Finish: ready, CI, merge | todo |

## Notes
- Item 3 `a`/`t`: only `a=RS256` / `t=x509` (or absent) are accepted today, so
  mismatching values already yield no key (d05_pubkey_mismatching_* pass). No
  change planned beyond what the questions below decide.
- Another agent works on #67 in `DomainConnectImpl.py`. Any change there is
  limited to `DomainConnect.verify_sig` (a few lines), if Q3 puts the key check
  there.

## Decisions (user, via coordinator)
- Q1 A: no compliance mode; everything applies in both modes.
- Q2 A: key valid if LDH label (letters, digits, hyphens, 1–63 octets, no
  hyphen at either end, `xn--` included) or underscore label (`_` followed by
  letters, digits or hyphens, up to 63 octets). Everything else rejected. The
  literal "a-label" wording is noted as a spec finding.
- Q3 A: `InvalidSignature` from `DomainConnect.verify_sig` before the DNS
  query, via new `sigutil.is_valid_key_label(key)`. Minimal change in
  DomainConnectImpl.py (#67 active there).
- Q4a A: malformed escape in `sig` -> `InvalidSignature`.
- Q4b A: base64 decoding strict (`validate=True`).
- Q5 A: no key when `p` is not plain ASCII digits, `p` duplicated, or a record
  is not valid UTF-8. Records without `p`/`d` and unknown keys still ignored.
- Regression check not required if apply_template/process_records/
  resolve_variables stay untouched.

## BLOCKED – decision needed

### Q6. Existing test uses a key that the decided rule (Q2 A) rejects
With the implementation in place, the nine #83 known failures now pass
(reported as unexpected successes until removed), and all new tests pass.
One existing test fails: `test/test_DomainConnect.py::DomainConnectTests::
test_DomainConnectClass_verify_sig` calls
`dc.verify_sig(query_string, signature, "_not_existing_key")` and expects
"Unable to get public key for template/key from _not_existing_key...".
Under Q2 A an underscore label is `_` followed by letters, digits or hyphens
only, so `_not_existing_key` (inner underscores) is now rejected up front with
`InvalidSignature("Invalid key: '_not_existing_key'")`. The exception type is
the same; only the message differs.

Options:
- A (recommended): keep the rule, change the fixture key to
  `_not-existing-key` (a valid label that is not published), so the test keeps
  checking the "key not found" path. Optionally add an assertion that
  `_not_existing_key` is rejected as an invalid key.
- B: relax the rule to allow `_` inside underscore labels (e.g. `_` followed
  by letters, digits, hyphens or underscores). That departs from the spec's
  `dc-underscore-label` grammar; real keys with inner underscores (e.g.
  `_dck_1`) would keep working.
- C: relax it in both label kinds (any `[A-Za-z0-9_-]` label up to 63
  octets, no dot).

Consequence of A: callers that use keys with inner underscores (not valid per
the spec grammar) get `InvalidSignature`; since there is no compliance mode
(Q1 A), this applies in legacy mode too.
