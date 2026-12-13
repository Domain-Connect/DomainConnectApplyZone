# Issue #80: syncPubKeyDomain / syncRedirectDomain validation (draft-05 §3, §6.1)

Part of plan #86. Branch `fix/issue-80-sync-domains`, based on and targeting
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial` (e2367bc). #81
(template validation MUSTs) builds on it; #79 (IDN) coordinates (shared IDN helper).

## Goal
`DomainConnectTemplates.validate_template` must accept every value allowed by

```
dc-pubkey-domain = *( dc-underscore-label "." ) domain-name   ; syncPubKeyDomain
dc-host-list     = domain-name *( *SP "," *SP domain-name )   ; syncRedirectDomain
```

where `domain-name` is an RFC 5890 IDN (A-labels, U-labels, NR-LDH labels), and
reject values outside it. Known failures to remove (all #80):
`d05_vt_pubkey_domain_underscore_label`, `d05_vt_pubkey_domain_alabel_tld`,
`d05_vt_redirect_domain_ulabel`.

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR (#116) | done |
| 2 | Read issues, spec, tests, #63/#83 plans; corpus scan; collect design questions | done |
| 3 | Design decisions from the user | done |
| 4 | Tests: 54 YAML `d05_vt_*` cases (draft05_validate_template_tests.yaml), 9 YAML `d05_at_pubkey_domain_*` cases (draft05_apply_template_tests.yaml), `SyncPubKeyDomainTests` (test_DomainConnect.py), 2 new + 2 updated tests in test_DomainConnectTemplates.py; failing before impl. as expected | done |
| 5 | `validate.py`: `is_valid_underscore_label`, `is_valid_domain_name`, `is_valid_pubkey_domain`, `is_valid_host_list` (`UNDERSCORE_LABEL_RE` shared with sigutil); `DomainConnectImpl.py`: `check_sync_pub_key_domain`, `check_sync_redirect_domain`, apply pre-flight; `validate_template` uses them; `idna>=3.0` in setup.py, requirements.txt, requirements-test.txt | done |
| 6 | Removed 3 #80 known failures; pytest 1469 passed / 59 xfailed; unittest discover 1528 OK (59 expected failures) | done |
| 7 | Corpus: 0 of 3641 template versions rejected; regression tool legacy 2725/2725, standard-strict 2725/2725 OK | done |
| 8 | CLAUDE.md, README.adoc | done |
| 9 | Finish: target 6b58040 merged, PR #116 ready, CI green (3.7-3.12), merged (--merge) | done |

## Findings
- Current check: `_validate_domain_name` with
  `^((?!-)[A-Za-z0-9-]{1,63}(?<!-)\.)+[A-Za-z]{2,63}$`, raises `InvalidData`.
  `syncRedirectDomain` is split on `,`, each part `strip()`ped (any whitespace),
  empty parts skipped (so `""`, `"a,,b"`, `"a,"` pass). A non-string value crashes
  (`TypeError`). No total-length check. `ab--c.com` and `xn--zz.com` (invalid
  A-label) are accepted.
- `validate_template` has no `compliance_mode`.
- The library itself only uses `syncPubKeyDomain` at apply time
  (`{key}.{syncPubKeyDomain}` DNS lookup); `syncRedirectDomain` is not used.
- `idna` 3.x is installed in the venv (pulled in by `requests`), but is not a
  declared dependency (`setup.py` install_requires has only `ipy`).
- #83 added `sigutil._UNDERSCORE_LABEL` (`_[A-Za-z0-9-]{1,62}`), the
  dc-underscore-label rule; reusable here.
- Corpus (regression cache, 3403 PRs, 3641 distinct template versions, 3638 with
  syncPubKeyDomain, 3240 with syncRedirectDomain; 3795 distinct names): all pass
  the current check AND strict `idna.encode` (IDNA2008). No underscore, no
  `xn--`, no non-ASCII, no uppercase, no trailing dot, no outer whitespace, no
  empty list element, no single-label or numeric-TLD name; max length 62; 7
  values have spaces around commas. So none of the options below changes the
  outcome of any real template.

## Implementation notes
- Apply-time check position: inside the existing signature block of
  `apply_template`, after `hostRequired`, immediately before `verify_sig`, and
  only if `not ignore_signature`. `verify_sig` itself is unchanged (direct callers
  are not affected). A falsy syncPubKeyDomain (`""`, `0`, `[]`) still means "no
  signature required" at apply time (unchanged); `validate_template` rejects it.
- `idna.encode` is not used for whole names: per-label `idna.alabel` /
  `idna.ulabel`, so ASCII uppercase stays accepted and our own length rules apply.
- For #79: reuse `validate._domain_name_alabels` / `is_valid_domain_name` (D6).
- For #81: `check_sync_*` already raise `InvalidTemplate`.

## Decisions (user, via coordinator, 2026-12-13)
- Q1 (a): IDNA2008 via `idna`, strict, no UTS46 mapping. Q1.1 last label not
  all digits; Q1.2 at least two labels; Q1.3 trailing dot rejected; Q1.4 labels
  1-63 octets and name <= 253 octets, both in A-label form; Q1.5 underscore labels
  only at the start of syncPubKeyDomain (#83 rule, counted in the 253), none in
  syncRedirectDomain.
- Q2 (a): strict ABNF: only SP around commas, no leading/trailing whitespace, no
  empty element (`""`, `"a,,b"`, `"a,"` invalid). Spec finding on `""` recorded by
  the orchestrator.
- Q3 (a): no compliance mode.
- Q4 (b): `InvalidTemplate` (also for non-string values). Update
  `test_invalid_domain_names` and `test_forbidden_domain_in_syncRedirectDomain`.
- Q5 (b): the apply_template pre-flight validates syncPubKeyDomain whenever it
  verifies a signature (`InvalidTemplate`, both modes); not with
  `ignore_signature=True` or when no signature is verified. Position: immediately
  before signature verification (order: mode, templateSpecVersion, crit,
  syncBlock, hostRequired, syncPubKeyDomain, signature).
- Q6 (a): helpers in `validate.py`; `idna` in install_requires and requirements.

## Questions asked (answered above)
**Q1. `domain-name` grammar (both fields; the part after the underscore labels for syncPubKeyDomain).**
- (a) Per label: NR-LDH/A-label/U-label validated with the `idna` package
  (IDNA2008, strict, no UTS46 mapping). ASCII labels: LDH, 1-63 octets, no hyphen
  at either end, no `--` in positions 3-4 unless a valid `xn--` A-label (decoded
  and checked). U-labels: IDNA2008 valid, so uppercase non-ASCII (`Bücher`) is
  rejected; ASCII uppercase stays accepted (as today). **Recommended** (matches
  D6 "validated per IDNA2008").
- (b) As (a) but with UTS46 mapping (accepts `Bücher.de`, `ＥＸＡＭＰＬＥ.com`).
- (c) No `idna`: ASCII LDH regex extended to allow `xn--` TLDs, any non-ASCII
  label accepted if it has no dot/space/control chars. Simpler, no dependency,
  but invalid U-labels/A-labels pass.
Sub-questions (recommendation first):
  - Q1.1 TLD: (i) last label must not be all digits (rejects `1.2.3.4`)
    **recommended**; (ii) any valid label; (iii) keep today's alphabetic
    2-63 TLD (rejects `xn--p1ai`, so not possible as is).
  - Q1.2 Number of labels: (i) at least two **recommended** (as today; a
    single-label name like `localhost` is not useful for a public key domain or a
    redirect host); (ii) one is enough (literal RFC 5890).
  - Q1.3 Trailing dot (`example.com.`): (i) rejected **recommended** (as today);
    (ii) accepted.
  - Q1.4 Lengths: labels 1-63 octets in A-label form (as today) and total
    <= 253 octets in A-label form, without trailing dot (new) **recommended**.
  - Q1.5 Underscore labels in syncPubKeyDomain: only leading
    (`_a._b.example.com` ok, `a._b.example.com` rejected), each
    `"_" 1*(ALPHA/DIGIT/"-")`, max 63 octets (same rule as #83's key label).
    Counted in the 253 total. **Recommended.** Underscores are rejected in
    syncRedirectDomain.

**Q2. dc-host-list separators (syncRedirectDomain).**
- (a) Strict ABNF: only spaces (0x20) around commas; no leading/trailing
  whitespace on the value; no empty element (`""`, `"a,,b"`, `"a,"` rejected).
  **Recommended** (no real template affected).
- (b) Lenient as today: any whitespace stripped, empty elements skipped; only
  the per-name rule changes.
- (c) Strict on empties, lenient on whitespace (any whitespace around commas).

**Q3. Compliance mode.** `validate_template` has no `compliance_mode`.
- (a) No mode: the fix applies everywhere (accepting valid values is a bug fix;
  the tightening parts change no real template). **Recommended.**
- (b) Add `compliance_mode` to `validate_template` / `DomainConnectTemplates`
  and keep today's rule under legacy (new API, contradicts "legacy is not
  bug-preserving").
- (c) Widening in both modes, tightening (Q1/Q2 rejections that pass today) only
  in standard-strict (needs (b)'s API).

**Q4. Error type.**
- (a) Keep `InvalidData` (as today; existing tests expect it; the harness
  accepts both). Non-string value -> `InvalidData` instead of `TypeError`.
  **Recommended.**
- (b) `InvalidTemplate` (consistent with other template syntax errors; #81 may
  standardise). Breaks `test_invalid_domain_names` /
  `test_forbidden_domain_in_syncRedirectDomain` expectations.

**Q5. apply_template.**
- (a) No apply-time check (validate_template only; scope of #80).
  **Recommended.** A U-label syncPubKeyDomain is passed to dnspython as is
  (dnspython IDNA-encodes it).
- (b) `apply_template` pre-flight also validates `syncPubKeyDomain` when a
  signature is verified (`InvalidTemplate`), both modes.

**Q6. Where the code lives / dependency.**
- (a) Shared helpers in `validate.py` (`is_valid_domain_name(name)`,
  `is_valid_pubkey_domain(name)`, `split_host_list(value)`), reusable by #79 and
  #81; the underscore-label regex shared with `sigutil` (#83). Add `idna` to
  `install_requires` in setup.py and to requirements (D6 needs it for #79
  anyway). **Recommended** (with Q1 (a)/(b)).
- (b) Private helpers inside `DomainConnectTemplates.py`; #79 builds its own.
