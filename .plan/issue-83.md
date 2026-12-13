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
| 3 | Design decisions from the user (see BLOCKED) | waiting |
| 4 | Tests: existing #85 tests cover items 1–5; add tests for decided details | todo |
| 5 | `get_publickey`: join strings, strict `p`, duplicate `p`, parse errors -> None | todo |
| 6 | `sig` normalisation (D7) | todo |
| 7 | `key` label validation | todo |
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

## Decisions
(none yet)

## BLOCKED – decision needed

### Q1. compliance_mode for #83?
`sigutil` has no `compliance_mode`; the issue does not say whether the changes
are strict-only.
- A (recommended): no mode. All five items are bug fixes or accept more valid
  input (sig forms). Only the key-label check and duplicate-`p` rejection can
  reject something that verified before, and both are spec MUSTs with security
  relevance (a dotted key moves the lookup to another name).
- B: key-label check and duplicate-`p` rejection only under `standard-strict`.
  Needs a mode parameter threaded into `verify_sig`/`get_publickey`.

### Q2. Key-label rule
`dc-key-label = a-label / dc-underscore-label`. Read literally, RFC 5890
"A-label" is only an `xn--` IDN label, which would reject plain keys such as
`key1`.
- A (recommended): accept an LDH label (letters, digits, hyphen, 1–63 octets,
  no leading/trailing hyphen; includes `xn--` labels) or `_` 1*(ALPHA/DIGIT/"-")
  up to 63 octets. Reject anything else (dots, empty, other characters).
- B: literal reading: only `xn--` A-labels or underscore labels.
- C: only reject dots (minimal).

### Q3. Exception and place of the key check
The test d05_sig_key_with_dot_rejected expects `InvalidSignature`.
- A (recommended): `InvalidSignature`, checked in `DomainConnect.verify_sig`
  before the DNS query (minimal change in DomainConnectImpl.py), via a helper
  `sigutil.is_valid_key_label(key)`.
- B: `InvalidData` (would require changing the #85 test).

### Q4. `sig` normalisation details (D7)
Plan: in `sigutil.verify_sig`, if `sig` contains `%`, strict percent-decode it
(`qsutil._percent_decode`); then turn spaces into `+`; then base64-decode.
- Q4a. A malformed escape (e.g. `%2G`) in `sig`:
  - A (recommended): `InvalidSignature` (verification fails, as with any bad
    sig; `sigutil.verify_sig` returns False).
  - B: `InvalidData` propagates from the decoder.
- Q4b. Base64 decoding is lenient today (`b64decode` silently drops characters
  outside the alphabet). Use `b64decode(..., validate=True)` so a sig that does
  not match `dc-sig` after normalisation fails?
  - A (recommended): yes, strict.
  - B: keep lenient.

### Q5. Records that are not valid `dc-pubkey-record`s
§8.3.4 says "parse each as a dc-pubkey-record ... reject if any step fails".
Today a record without `p` or `d` is silently ignored, unknown keys are ignored,
and `d` is not checked against base64.
- A (recommended, issue scope): fail (no key) on non-digit `p` (`1*DIGIT`,
  ASCII only, so `+1`, `-1`, ` 1` also fail), duplicate `p`, non-UTF-8 bytes;
  keep ignoring records without `p`/`d` and unknown keys.
- B: full strictness: any record at the name that does not parse as a
  `dc-pubkey-record` (missing `p`/`d`, unknown key, bad `d`) -> no key.
