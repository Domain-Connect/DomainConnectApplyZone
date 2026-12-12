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
| 2 | Tests: remove #88 entries from `known_failures.py`; see them fail | pending |
| 3 | Implement in `sigutil.get_publickey` | pending |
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

## Open questions
- (see below once raised)
