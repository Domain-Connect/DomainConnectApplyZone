# Issue #124: split SPF handling and _dc2 ownership out of DomainConnectImpl.py

Branch `refactor/issue-124-split-impl`, base `spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial` (b5a28d7).
Pure move: no logic changes, no renames; moved code kept byte-for-byte (blocks cut by script).

## Decisions (user, final)
1. SPF handling -> `domainconnectzone/spfutil.py`.
2. `_dc2` ownership block (incl. identical-record sharing, `_normalise_record`, compare-skip sets) -> `domainconnectzone/ownership.py`.
3. Exceptions -> `domainconnectzone/exceptions.py`; Impl and the package keep exporting them.
4. No re-export of moved names from Impl (Impl imports only what it uses itself).

## Choices not covered by the decisions (least change)
- `_name_key` and `_same_name` (thin wrappers of `validate.domain_name_key`) are needed by
  both spfutil (`process_spfm_record`, `_spf_recompute`) and the remaining Impl code.
  Moved to `validate.py` next to `domain_name_key`, imported explicitly by Impl and spfutil
  (star import skips underscore names). No behaviour change.
- `SPFM_DEFAULT_TTL` moved to spfutil (SPF-specific); Impl imports it for `process_records`.
- Compliance-mode constants stay in Impl: no moved code uses them (SPF code takes `strict`).
  So `exceptions.py` holds only the exception classes.
- `collections` import dropped from Impl (only used by `SpfTerm`, now in spfutil).
- SPFM collection code inside `process_records` stays in Impl (moving it would restructure
  `process_records`).
- Exception classes now have `__module__ == 'domainconnectzone.exceptions'`
  (was `domainconnectzone.DomainConnectImpl`). Class identity and names unchanged; the
  regression tool matches exceptions by `__name__` only.

## Steps
- [x] worktree, regression cache copied, baseline: pytest 5327 passed + 271 subtests; unittest 5327 OK;
      regression check legacy 2760 OK / strict 2760 OK
- [x] split (script), imports, caller updates (test_spf.py, DomainConnectTemplates.py)
- [x] tests: same counts
- [x] regression check both modes: legacy 2760 OK, strict 2760 OK
- [x] CLAUDE.md (module structure, helper locations)
- [x] PR #125 opened, CI green (3.7-3.12)
