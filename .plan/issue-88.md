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
| 3 | Implement in `sigutil.get_publickey` | done: option (b), `.strip()` only |
| 4 | `d05_sig_key_with_dot_rejected`: register under #83 if it starts to fail (issue text) | done: it fails after the fix, now registered under #83 |
| 5 | Full test suite (pytest + unittest discover) | done: 556 passed, 286 xfailed; unittest OK (286 expected failures) |
| 6 | Regression check | done: 2704 PRs OK, 0 failed |
| 7 | CLAUDE.md update | done: sigutil entry describes fragment assembly |
| 8 | PR ready, CI, merge (`--merge`) | done: CI green (3.7–3.12), merged with a merge commit |

## Decisions / notes
- Worktree is at `/home/vscode/wt-issue-88` (`/workspaces` is not writable).
- Scope: `get_publickey` fragment handling only. Character-string joining, duplicate /
  malformed indexes etc. are #83; qs decoding is #84.
- Known-failure entries handled here (present on the target branch at b988c9b):
  `d05_at_sig_default_mode_valid`, `d05_pubkey_fragment_data_starting_with_n`,
  `d05_pubkey_fragments_out_of_order`, `d05_pubkey_full_spec`, `d05_pubkey_two_fragments`,
  `d05_sig_valid`.
- `d05_at_sig_mode_sync_valid`, `d05_at_sig_mode_async_valid`: handled after #65 merged (see below).

- Finding: the #85 test key's *first* fragment ends with `n` (`...YWxDn`); its second starts
  with `x`. So the cases registered under #88 fail because of the *trailing* `n` strip, not a
  leading one. `.strip('\\n')` strips `\` and `n` at both ends; the issue text mentions only the
  leading case.
- Trial run (not committed): with either fix option (a) or (b) below, all 6 #88 cases pass and
  `d05_sig_key_with_dot_rejected` starts to fail, as the issue predicts; it will be registered
  under #83 (the issue says so explicitly). No other test changes outcome.

## Open questions
none

## Resolved decisions (were: BLOCKED – decision needed)
- **Q1, compliance modes. The user chose option 1: both modes, always, with no API change.**
  The old result was always a corrupted key, so no working caller can depend on it.
- **Q2, fragment `d` value. The user chose option (b): strip whitespace only (`segments[key].strip()`).**
  A literal two-character `\n` at a fragment end is no longer removed.

## Integration branch update
#65 was merged (847648a) and moved `d05_at_sig_mode_sync_valid` / `d05_at_sig_mode_async_valid`
to #88. I merged the integration branch in (merge, not rebase) and resolved the conflict in
`known_failures.py` by dropping the whole #88 block, including those two. All 8 #88 cases failed
before the fix.

## Second integration branch update
#87 merged (ae26d96) while CI ran. I merged it in. The `known_failures.py` conflict came from
both PRs removing their own blocks, and I resolved it by keeping both removals. pytest: 573
passed, 272 xfailed. unittest discover: OK (272 expected failures).
