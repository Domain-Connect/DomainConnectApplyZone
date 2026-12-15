"""
Issue #130: put the resolver's results for the non-derivable runs
(/home/vscode/resolve-130/out/resolved.yaml, approved by the user) into the
strict augmentations, unchanged: created / deleted / changed per run (and
sequence step), plus `zone` where the compliance case gives no full
expected zone.  _dc2 is kept only where the run (step) has `ownership`;
`zone` never carries _dc2 (ownership comes from `ownership`).

Skipped here (handled separately): run 80 (user decision A), P2-42 (moved
out of compliance, C), P3-1 (old-format file, edited by hand).

Run from the repository root:
    PYTHONPATH=. python .plan/issue-130-integrate-resolved.py RESOLVED [--write]
"""
import argparse
import collections
import copy
import glob
import importlib.util
import json
import os
import sys

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("mig", os.path.join(HERE, "issue-130-migrate.py"))
mig = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mig)
cu = mig.cu

SKIP = {80, "P2-42", "P3-1"}
RUN = {"tracking": cu.TRACKING, "non-tracking": cu.NON_TRACKING}


def strip_dc(rec, private):
    return {k: v for k, v in rec.items() if private or not k.startswith("_")}


def as_library(rec, lib, domain):
    """A run whose augmentation gives library-model records (zone_records /
    records): the same record in that form (its exact text, e.g. a trailing
    dot), matched by the README comparison rules and TTL."""
    if lib is None:
        return rec
    key = (cu.normalise_rr({k: v for k, v in rec.items() if not k.startswith("_")}),
           rec.get("ttl"))
    for cand in lib:
        plain = {k: v for k, v in cand.items() if not k.startswith("_")}
        if (cu.normalise_rr(cu.to_compliance(plain, domain)), plain.get("ttl")) == key:
            out = copy.deepcopy(plain)
            break
    else:
        out = cu.to_library({k: v for k, v in rec.items() if not k.startswith("_")}, domain)
    out.update({k: v for k, v in rec.items() if k.startswith("_")})
    return out


def result(row, private, lib, domain):
    conv = lambda r: as_library(strip_dc(r, private), lib, domain)
    return {
        "created": [conv(r) for r in row["created"]],
        "deleted": [conv(r) for r in row["deleted"]],
        "changed": [{"before": conv(c["before"]), "after": conv(c["after"])}
                    for c in row["changed"]],
    }


def fill(target, row, expect, private, lib=None, domain=None):
    target.pop("new_count", None)
    target.pop("delete_count", None)
    target.update(result(row, private, lib, domain))
    if "zone" not in (expect or {}):
        target["zone"] = [strip_dc(r, False) for r in row["zone"]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("resolved")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    rows = [r for r in yaml.safe_load(open(args.resolved)) if r["n"] not in SKIP]
    comp = {rel: suite for rel, suite in cu.compliance_files()}
    by_case = collections.defaultdict(list)
    for r in rows:
        by_case[(r["file"], r["case"])].append(r)
    ovr_docs = {p: yaml.safe_load(open(p))
                for p in sorted(glob.glob(os.path.join(mig.LEGACY_DIR, "*.override.yaml")))}
    ovr_index = {(d["compliance"], cid): (p, cid) for p, d in ovr_docs.items()
                 for cid in (d.get("tests") or {})}
    touched_ovr = set()
    done = 0
    for path in sorted(glob.glob(os.path.join(mig.STRICT_DIR, "*.augmentation.yaml"))):
        doc = yaml.safe_load(open(path))
        rel = doc["compliance"]
        if rel not in comp or comp[rel]["suite_type"] not in ("apply", "apply_sequence"):
            continue
        seq = comp[rel]["suite_type"] == "apply_sequence"
        tests = doc.get("tests") or {}
        touched = False
        for case in comp[rel].get("tests") or []:
            case_rows = by_case.pop((rel, case["id"]), None)
            if not case_rows:
                continue
            old = tests.get(case["id"]) or {}
            entry = copy.deepcopy(old)
            both = case["kind"] == cu.BOTH
            if not seq:
                for row in case_rows:
                    run = RUN[row["run"]]
                    if both:
                        entry[run] = entry.get(run) or {}
                        target = entry[run]
                    else:
                        target = entry
                        if isinstance(entry.get(run), dict):
                            entry[run].pop("new_count", None)
                            entry[run].pop("delete_count", None)
                    eff = cu.effective_aug(entry, run == cu.TRACKING)
                    private = "ownership" in eff
                    lib = None
                    if "zone_records" in eff or "records" in eff:
                        lib = (eff.get("zone_records") or []) + (eff.get("records") or [])
                    fill(target, row, case.get("expect"), private, lib,
                         case["input"]["domain"])
                    done += 1
            else:
                n = len(case["input"]["steps"])
                runs = [RUN[name] for name, _ in
                        [("tracking", 1), ("non-tracking", 0)]] if both else \
                    [cu.TRACKING if case["kind"] == cu.TRACKING else cu.NON_TRACKING]
                has_sec = {run: "steps" in (entry.get(run) or {}) for run in runs}
                per_run = {}
                for run in runs:
                    base = (entry.get(run) or {}).get("steps") if has_sec[run] \
                        else entry.get("steps")
                    per_run[run] = [dict(s or {}) for s in (base or [{}] * n)]
                for row in case_rows:
                    run = RUN[row["run"]]
                    steps = per_run[run]
                    k = row["step"] - 1
                    private = "ownership" in steps[k]
                    eff = cu.effective_aug(entry, run == cu.TRACKING)
                    lib = None
                    if "zone_records" in eff or any("records" in s for s in steps):
                        lib = (eff.get("zone_records") or []) + \
                            [r for s in steps for r in (s.get("records") or [])]
                    fill(steps[k], row, case["input"]["steps"][k].get("expect"), private, lib,
                         case["input"]["domain"])
                    done += 1
                if not both:
                    run = runs[0]
                    holder = entry[run] if has_sec[run] else entry
                    holder["steps"] = per_run[run]
                elif not any(has_sec.values()) and \
                        json.dumps(per_run[cu.TRACKING]) == json.dumps(per_run[cu.NON_TRACKING]):
                    entry["steps"] = per_run[cu.TRACKING]
                else:
                    for run in runs:
                        entry[run] = entry.get(run) or {}
                        entry[run]["steps"] = per_run[run]
                    entry.pop("steps", None)
            if old.get("skip_legacy"):
                p, cid = ovr_index[(rel, case["id"])]
                if mig.preserve_legacy(case, old, entry, ovr_docs[p]["tests"][cid],
                                       comp[rel]["suite_type"]):
                    touched_ovr.add(p)
            tests[case["id"]] = entry
            touched = True
        if touched and args.write:
            _text = mig.emit(path, doc)  # read before truncating
            open(path, "w").write(_text)
    if args.write:
        for p in touched_ovr:
            _text = mig.emit(p, ovr_docs[p])  # read before truncating
            open(p, "w").write(_text)
    print("rows applied:", done, "of", len(rows))
    if by_case:
        print("NOT FOUND:", sorted(by_case))
        sys.exit(1)
    print("legacy overrides touched:", sorted(touched_ovr))


if __name__ == "__main__":
    main()
