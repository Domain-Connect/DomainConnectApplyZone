# Issue #128: docs and release 4.8.0 for the draft-05 sync (#91)

Branch `docs/issue-128-release-4.8.0`, base integration branch at 0fb4bba (#126 merged).
Docs, docstrings (text only), `setup.py` version and a new CHANGELOG.md. No behaviour change.

## Steps
- [x] worktree, read issue, CLAUDE.md, history since origin/master
- [x] Sphinx baseline (scratch venv, Sphinx 7.4.7): 1 warning (`_static` missing);
      `automodule domainconnectzone :members:` renders nothing (no `__all__`, all members
      are imported from submodules)
- [x] README.adoc
- [x] Sphinx: `py:module` instead of the empty automodule, InvalidGroupId,
      get_records_variables, checks/spfutil sections, release 4.8.0, `html_static_path = []`
      (the missing `_static` was the only warning)
- [x] docstrings: DomainConnectTemplates class, qs2dict/qsfilter, verify_sig, get_publickey,
      exception classes, `#:` comments on checks constants, contradictions below
- [x] setup.py 4.8.0, CHANGELOG.md
- [x] pytest 5327 passed + 271 subtests; `sphinx-build -W` clean
- [x] PR #129, CI green (all test jobs pass; build/deploy skipped). Not merged.

## Docstring / code contradictions found (fixed as text, following the code)
1. `check_group_ids_match` docstring: "Only the check ignores them; is_active_record
   filtering is unchanged." Since #67, standard-strict filtering also drops '' ids
   (`_effective_group_ids`). Legacy filtering keeps ''.
2. `apply_template` / `process_records` `unique_id` docstrings say the instance id is kept
   on a group re-apply under "standard-strict"; since the #67 follow-up (#112) legacy keeps
   it too.
3. `DomainConnect(apply_redir=...)` is stored (`self._apply_redir`) but never used.
   Documented as having no effect.

## Notes
- Public names of 4.7.2 `DomainConnectImpl` are all still importable from it; only private
  names (`_CORE_TYPES`, `_NORMALISE_CASE_PRESERVE`, `_is_int_field`, `_INT_FIELD_RE`) are gone.
  The helpers that live in `checks`/`spfutil`/`ownership` were added during the draft-05 work.

## Round 2 (user decisions, 2026-12-15): 5.0.0, default standard-strict
Orchestrator commit 32e63a5 (drop `apply_redir`) pulled.

- [x] TDD: 7 new tests in `ComplianceModeTests` (`test_default_constant_is_standard_strict`,
      `test_constructor_default_is_standard_strict`, `test_process_records_default_*`,
      `test_get_records_variables_default_is_standard_strict`,
      `test_get_variable_names_default_is_standard_strict`,
      `test_is_active_record_default_is_standard_strict`); all 7 failed before the change.
- [x] `DEFAULT_COMPLIANCE_MODE = COMPLIANCE_STANDARD_STRICT` in `checks.py`. No signature
      hard-codes "legacy" (all use the constant: `DomainConnect`, `process_records`,
      `get_records_variables`, `is_active_record`, `get_active_records`,
      `DomainConnectTemplates.get_variable_names`).
- Full suite after the switch: 3 failed, 5331 passed. STOPPED, expectations not changed.

### Tests that relied on the old legacy default (user decides)
All three are in `test/test_DomainConnect.py`, class `GroupIdTests`, and are about the
`''` group id, which is the one point where `is_active_record`/`get_active_records`
differ by mode (strict: `''` = not supplied, #67; legacy: `''` is an id).

1. `test_is_active_record_empty_id_legacy` (line ~1073): loops over `({}, {'compliance_mode':
   'legacy'})` and expects `is_active_record(grouped, [''])` False. The `{}` case asserts
   "legacy is also the default mode" (comment says so).
   Recommendation: drop the `{}` case (keep only the explicit legacy run) and fix the
   comment; the default is pinned by the new `test_is_active_record_default_is_standard_strict`.
2. `test_get_active_records_empty_id` (line ~1093): `get_active_records(records, [''])`
   without mode expected `[ungrouped]` (legacy). The next line already tests legacy explicitly.
   Recommendation: change the expectation of the no-mode line to all records (the strict
   result, the new default), so the line keeps pinning the default.
3. `test_is_active_record_empty_string_unchanged` (line ~1174): `is_active_record(grouped, [''])`
   without mode expected False ("[''] is truthy ... as before"), a pre-#67 legacy test.
   Recommendation: pass `compliance_mode='legacy'` explicitly (it documents the legacy
   behaviour; strict is covered by `test_is_active_record_empty_id_strict`).

### PR regression check (cache copied from /workspaces, 2789 PRs)
- legacy: 2789/2789 OK.
- standard-strict: 2788/2789; 1 failure: Templates PR #4018 "Add kooko.pro.mail template"
  (merged 2026-12-15, new in the cache), hosts '' and 'mail'. Only the TTL differs: the new SPF
  record gets 3600 (the TXT RRset TTL at the host, #74 RRset rule) instead of the recorded 6000.
  It fails the same way at 32e63a5 (before the default switch), so it is not caused by this
  change; it is the same kind of difference as the 90 #74 links already approved in
  `overrides.standard-strict.json`.
  Recommendation: record it with `--pr 4018 --compliance-mode standard-strict
  --add-to-override-result` (reason as for #74). Needs the user's approval.
- Tool unit tests: 38 passed.

### Not done yet (waiting for the decisions above)
Version 5.0.0 (setup.py, conf.py, CHANGELOG.md), README/CHANGELOG/docstrings/Sphinx/CLAUDE.md
wording for the new default, PR title/description.
