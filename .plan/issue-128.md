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
