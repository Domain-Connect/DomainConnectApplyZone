# Issue #88: public key fragment data starting with "n" loses its first character

Part of plan #86. Branch `fix/issue-88-pubkey-fragment-n`, based on and targeting
`spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial`.

## Goal
draft-05 §6.4: the public key is the concatenation of the `d` values of all fragments,
ordered by `p`. Today `sigutil.get_publickey` runs `.strip('\n').strip('\\n').strip()` on
every fragment; `.strip('\\n')` strips the *characters* `\` and `n` from both ends, so a
fragment that starts or ends with `n` is truncated and the assembled key is wrong
(every signature then fails). Expected: each `d` value is taken as given (everything
after the first `d=`).

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR | done |
| 2 | Tests: remove #88 entries from `known_failures.py`; see them fail | done: all 6 fail before the fix (5 wrong key / `InvalidSignature`, 1 `MIIBxyz`) |
| 3 | Implement in `sigutil.get_publickey` | BLOCKED (see below) |
| 4 | `d05_sig_key_with_dot_rejected`: register under #83 if it starts to fail (issue text) | pending |
| 5 | Full test suite (pytest + unittest discover) | pending |
| 6 | Regression check (only if `apply_template`/`process_records`/`resolve_variables` change; not expected) | pending |
| 7 | CLAUDE.md update if documented behaviour changes | pending |
| 8 | PR ready, CI, merge (`--merge`) | pending |

## Decisions / notes
- Worktree is at `/home/vscode/wt-issue-88` (`/workspaces` is not writable).
- Scope: `get_publickey` fragment handling only. Character-string joining, duplicate /
  malformed indexes etc. are #83; qs decoding is #84.
- Known-failure entries handled here (present on the target branch at b988c9b):
  `d05_at_sig_default_mode_valid`, `d05_pubkey_fragment_data_starting_with_n`,
  `d05_pubkey_fragments_out_of_order`, `d05_pubkey_full_spec`, `d05_pubkey_two_fragments`,
  `d05_sig_valid`.
- Not handled here: `d05_at_sig_mode_sync_valid`, `d05_at_sig_mode_async_valid` (moved to #88
  only on the unmerged #65 branch; still registered under #65 on the target branch).

- Finding: the #85 test key's *first* fragment ends with `n` (`...YWxDn`); its second starts
  with `x`. So the cases registered under #88 fail because of the *trailing* `n` strip, not a
  leading one. `.strip('\\n')` strips `\` and `n` at both ends; the issue text mentions only the
  leading case.
- Trial run (not committed): with either fix option (a) or (b) below, all 6 #88 cases pass and
  `d05_sig_key_with_dot_rejected` starts to fail, as the issue predicts; it will be registered
  under #83 (the issue says so explicitly). No other test changes outcome.

## Open questions
See BLOCKED section.

## BLOCKED – decision needed

### Q1: Which compliance modes does the fix apply to?
**Context:** `get_publickey(domain)` (and `sigutil.verify_sig`, `DomainConnect.verify_sig`) have no
`compliance_mode` parameter; the `public_key` / `verify_signature` harnesses don't pass one. Plan #86
lists #88 with no dependency on #90. The #90 rule says changes to existing outcomes apply only
under `standard-strict`. The fix changes an outcome, but the old outcome is always a corrupted key
(signature check fails); keys without `n` at a fragment boundary are unaffected.

1. **Both modes, unconditional.** No API change. A caller whose key happens to have `n` at a fragment
   boundary starts verifying correctly; nobody else sees a difference.
2. **`standard-strict` only.** Needs a new `compliance_mode` parameter on `get_publickey` and
   `sigutil.verify_sig`, threaded from `DomainConnect.verify_sig` / `apply_template`
   (`self.compliance_mode`); harnesses must pass it; `legacy` keeps assembling the broken key.

**Recommendation:** option 1 (it's a pure bug fix; no working caller can depend on a broken key).

### Q2: What exactly happens to a fragment's `d` value?
Today: `segments[key].strip('\n').strip('\\n').strip()`, i.e. strip whitespace, and strip any `\`
and `n` characters at both ends.

- **(a) Take as given** (the issue's literal wording): `pembits += segments[key]`. Also drops the
  whitespace tolerance (e.g. trailing blank in a hand-made record would now break the key).
- **(b) Keep whitespace stripping only:** `segments[key].strip()`. Fixes the bug, keeps
  whitespace tolerance; a literal two-character `\n` escape at a fragment end (which the old code
  removed, probably its original intent) would now stay and break the key.
- **(c) Keep both tolerances, correctly:** strip whitespace, then remove complete literal `\n`
  sequences at the ends (only the two-char sequence, never a lone `n`). Valid base64 never contains
  `\` or whitespace, so this cannot alter real key data; no working caller loses anything.

All three pass every test in the suite. **Recommendation:** (c) – no outcome a working caller could
rely on changes; (b) if you prefer the simplest code; (a) if you want the issue's wording literally.
