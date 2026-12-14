# Issue #126: move template and argument checks to domainconnectzone/checks.py

Branch `refactor/issue-126-checks-module`, base integration branch at 58ce4b0 (merge of #125).
Pure move: no logic changes, no renames; blocks cut by script, moved text byte-for-byte.

## Decisions (user, final)
- `checks.py`: template checks (`check_template_spec_version`, `check_sync_block`,
  `check_sync_pub_key_domain`, `check_sync_redirect_domain`, `check_template_crit`,
  `check_record_crit`, `_check_crit`, `CRIT_KEY`, `UNDERSTOOD_*`,
  `SUPPORTED_TEMPLATE_SPEC_VERSIONS`) and argument checks (`check_apply_mode`,
  `check_compliance_mode`, `check_ttl_policy`, `check_understood_extensions`,
  `check_domain_and_host`, `APPLY_MODE_*`, `APPLY_MODES`, `COMPLIANCE_*`, `DEFAULT_COMPLIANCE_MODE`).
- Not moved: group helpers (incl. `check_group_ids_match`), `check_conflict_with_self`,
  #81 syntax checks in DomainConnectTemplates.py.
- No re-export from DomainConnectImpl.

## Choices not covered by the decisions (least change)
- `check_ttl_policy` needs `_is_plain_int`, which `resolve_numeric_field` (Impl) and
  DomainConnectTemplates also use. Moved `_is_plain_int` to `validate.py` (same precedent as
  `_name_key`/`_same_name` in #124); Impl, checks and DomainConnectTemplates import it from there.
- `TTL_MAX`, `UINT16_MAX`: not needed by any moved check; they stay in Impl.
- spfutil / ownership use none of the moved names: unchanged.
- Callers updated: DomainConnectTemplates.py, tools/pr_regression_check/check_pr_regressions.py
  (compliance constants). No test imports any moved name: no test change.

## Steps
- [x] worktree, cache copied; baseline 58ce4b0: pytest 5327 + 271 subtests, unittest 5327 OK,
      tool tests 38; regression baseline = #124 head (same code): 2760/2760 both modes
- [x] split, imports, callers; tests same counts
- [x] regression check both modes: legacy 2760 OK, strict 2760 OK
- [x] CLAUDE.md
- [ ] PR, CI green
