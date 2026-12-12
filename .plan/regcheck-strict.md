# PR regression check: add a `compliance_mode="standard-strict"` pass

Part of plan #86 (no own issue). Branch `tools/regcheck-standard-strict`, based on and
targeting `spec/sync-to-draft-ietf-dconn-domainconnect-05-editorial`.

## Goal
`tools/pr_regression_check/check_pr_regressions.py` replays the online-editor test links
recorded in merged Domain-Connect/Templates PRs through `apply_template()` with the default
`compliance_mode="legacy"`. It should also run a `compliance_mode="standard-strict"` pass so
that draft-05 changes (#87 `_dc2`, later #75, #78, #74, ...) are exercised against real
templates.

The recorded expected results come from the online editor (legacy behaviour), so a strict pass
will show intended differences. How to treat them is the user's decision.

## Scope
Only `tools/pr_regression_check/` (code, README, overrides) and docs that mention the tool
(CLAUDE.md). No library code (another agent works on #75 in `DomainConnectImpl.py`).

## Steps
| # | Step | Status |
|---|------|--------|
| 1 | Worktree, plan file, draft PR | done: PR #101 (draft) |
| 2 | Experiment: local strict pass, count and group differences by cause | done, see Experiment |
| 3 | BLOCKED: design decisions (treatment of differences, default/flag, output, exit code) | waiting for user |
| 4 | Implement per decisions | open |
| 5 | README / CLAUDE.md | open |
| 6 | PR ready, CI, merge (`--merge`) | open |

## Open questions
- How strict differences are treated (compare DNS data only / ignore `_dc`/`_dc2` / info-only /
  per-mode overrides / ...).
- Strict pass by default or behind a flag.
- Output format (console + report.json).
- Whether a strict failure fails the run (exit code).

## Decisions
(none yet)

## Notes
- Worktree: `/home/vscode/wt-regcheck-strict` (`/workspaces` not writable). Cache copied from
  `/workspaces/DomainConnectApplyZone/tools/pr_regression_check/.cache/`.

## Experiment (target branch at e65be52, i.e. #87, #71, #88, #65, #64, #90 merged)
Local, uncommitted: `DomainConnect` monkeypatched to `compliance_mode="standard-strict"`,
everything else unchanged (same cache, same `overrides.json`, `_dc` still the only ignored key).

- Cache: 3382 merged Templates PRs, 2704 with decodable test links, 6500 links. All 6500
  links are `multi_aware: true`.
- Legacy pass (today): 2704 PRs OK, 0 failed, 6500 links match.
- Strict pass, as is: **2704 PRs fail; 6494 links mismatch, 6 match.**
- Grouped by cause:
  - **6494 / 6494: only the `_dc2` key.** Strict output writes `_dc2` (#87) and the tool only
    ignores `_dc`. With `_dc2` also ignored, every link matches: no difference in DNS data, nor in
    `new_records` / `deleted_records` / `final_records` membership.
  - Comparing `_dc2` with the recorded `_dc` as a one-entry list, ignoring `id`: 6499 links
    equal. The 1 other is PR #840, whose recorded result is wrong (editor bug, APEXCNAME host) and
    is corrected in `overrides.json` by an `override_expected` entry. That entry stores records
    without any `_dc`, so it has nothing to compare `_dc2` against.
  - The 6 that matched as is have records with no `_dc`/`_dc2` in any of the three lists.
- So today the only strict/legacy difference is metadata. Differences in DNS data are expected
  from #75 (identical records kept, i.e. fewer delete+re-add pairs; likely many of the 6500
  links, since every link is multi-aware), #78 (SPF merge / `InvalidData`), #74 (TTL adoption),
  #66, #70.
- Runtime: a full pass over the cache takes about 1 s, so a second pass costs nothing noticeable.

## BLOCKED – decision needed

### Q1. How are the recorded (legacy) results compared in the strict pass?
Two parts: (a) what to do with ownership metadata, (b) how to handle intended DNS-data
differences that #75/#78/#74 will introduce.

(a) Metadata:
- **A1. Ignore `_dc` and `_dc2` (compare DNS data only).** One-line change (`VOLATILE_KEYS`).
  Strict pass matches 6500/6500 today. Same coverage as the legacy pass, which already ignores
  `_dc` fully. Ownership bugs in `_dc2` are not detected by this tool (they are covered by YAML
  tests).
- **A2. Normalised ownership comparison:** read a recorded `_dc` as a one-entry `_dc2` list and
  compare entries without `id`. Matches 6499/6500 today; the PR #840 override has no `_dc`, so it
  needs a rule ("no recorded metadata = don't compare") or a regenerated override. Detects
  ownership regressions on real templates. But #67 adds `groupId` and #77 the SPF contribution to
  entries, which recorded `_dc` never has, so it needs a field whitelist or more special cases.
  More code; it would have to evolve with every `_dc2` change.

(b) Intended differences from later strict-only fixes:
- **B1. Strict pass is information only:** reported (console + report), never fails the run.
  No maintenance. But a real strict regression is easy to overlook, so a strict-only fix (#75)
  gets little protection from the tool.
- **B2. Separate overrides per mode:** a second file `overrides.standard-strict.json`, same
  format as `overrides.json`, used only by the strict pass; the legacy pass keeps using
  `overrides.json`. `--add-to-override-*` gets a mode selector. The strict pass fails like the
  legacy one. Each strict-only fix reviews its diffs and records them (the PR diff shows them).
  Clean and strict. But #75 may change hundreds or thousands of links (all are multi-aware), so
  the file could grow big with `override_expected` entries whose content is generated.
- **B3. Mode level inside `overrides.json`:** like B2, but one file with an optional
  `compliance_mode` per entry (default: both modes). Same consequences as B2; one file, but the
  format and loader change.

**Recommendation: A1 + B2.** A1 makes the strict pass green today with a trivial change and keeps
both passes comparable. B2 makes a strict regression fail the run, like a legacy one, and keeps
the two modes' exceptions apart. If #75 turns out to touch too many links, that PR can propose a
smarter rule then (e.g. a known-difference classifier) instead of us guessing it now.

### Q2. Does the strict pass run by default?
- **(a) Both passes by default**, with `--compliance-mode legacy|standard-strict` to run only one.
  Everyone who runs the tool after a library change (CLAUDE.md, #86 definition of done) sees
  both modes. Cost about 1 s.
- **(b) Legacy by default, strict behind a flag** (`--strict` or `--compliance-mode`). Output stays
  as it is today; strict regressions are seen only if someone asks for them.

**Recommendation: (a).**

### Q3. Output format
- Console: one `Checked ... / OK / FAILED` block per mode, headed by the mode; each `FAIL` line
  carries the mode. (Same in all options.)
- Report:
  - **(a)** one `report.json` with a top-level `modes` object, `{"legacy": {checked, ok, failed,
    reports}, "standard-strict": {...}}`. Structure change for anyone reading `report.json` (only
    humans/agents today).
  - **(b)** separate files: `report.json` (legacy, unchanged) and `report.standard-strict.json`.
    No structure change.
  - **(c)** one `report.json`, unchanged top level, plus a `compliance_mode` field in each
    PR report, and per-mode counts.

**Recommendation: (a)**, one place to look, and each section keeps today's shape.

### Q4. Exit code
- **(a)** Non-zero if any pass fails.
- **(b)** Non-zero only if the legacy pass fails (strict informational), which goes with B1.

**Recommendation: (a)** (follows from B2).

### Q5. Override CLI with two modes
With B2/B3, `--add-to-override-ignore/--add-to-override-result` must know which mode's overrides
to write. Options: require `--compliance-mode` together with them (error otherwise), or default to
legacy. **Recommendation:** require it when both passes run, so nobody writes to the wrong file by
accident.
