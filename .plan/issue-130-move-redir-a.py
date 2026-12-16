"""
Issue #130 round 4 (user decision B): move
d05_rrset_ttl_redir_rendered_with_template_a out of compliance/ into the
project-specific suites, with its ORIGINAL expectation (provider A 127.0.0.1
included, from compliance/apply/process_records_redir_tests.yaml at c4257c4),
like QA Q17.  Run from the repository root: PYTHONPATH=. python <this> --write
"""
import os
import subprocess
import sys

import yaml

import importlib.util
HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("mo", os.path.join(HERE, "issue-130-move-out.py"))
mo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mo)
cu, mig = mo.cu, mo.mig

CID = "d05_rrset_ttl_redir_rendered_with_template_a"
OLD_REL = "apply/process_records_redir_tests.yaml"
NEW_REL = "apply/rrset_ttl.yaml"
AUG = os.path.join(mig.STRICT_DIR, "apply.rrset_ttl.augmentation.yaml")
OVR = os.path.join(mig.LEGACY_DIR, "apply.rrset_ttl.override.yaml")


def drop_entry(path, cid):
    lines = open(path).read().split("\n")
    out, skip = [], False
    for l in lines:
        m = mo.mig and __import__("re").match(r"^  ([\w.-]+):", l)
        if m:
            skip = m.group(1) == cid
        elif skip and not l.startswith("    ") and l.strip():
            skip = False
        if not skip:
            out.append(l)
    open(path, "w").write("\n".join(out))


def main():
    old = yaml.safe_load(subprocess.check_output(
        ["git", "-c", "safe.directory=*", "show", "c4257c4:compliance/" + OLD_REL]))
    case = next(c for c in old["tests"] if c["id"] == CID)
    aug_suite = yaml.safe_load(open(AUG))
    aug = aug_suite["tests"][CID] or {}
    binding = aug.get("binding", aug_suite.get("binding"))
    ovr = (yaml.safe_load(open(OVR))["tests"] or {}).get(CID)
    why = "user decision B: tests the provider's redirect records"
    strict, legacy = [], []
    for suffix, track in cu.runs(case["kind"]):
        new = mo.convert(case, aug, binding, track, False, suffix, "apply")
        new["_comment"] = "Moved from compliance/{} (#130, {}).".format(OLD_REL, why)
        strict.append(new)
        c, a = (cu.apply_override(case, aug, ovr, track) if aug.get("skip_legacy")
                else (case, aug))
        lg = mo.convert(c, a, binding, track, True, suffix, "apply")
        lg["_comment"] = "Moved from compliance/{} (#130, {}).{}".format(
            OLD_REL, why, " " + ovr["reason"] if ovr and ovr.get("reason") else "")
        legacy.append(lg)
    print(len(strict), len(legacy))
    if "--write" not in sys.argv:
        return
    mo.remove_cases(os.path.join("compliance", NEW_REL), [CID])
    drop_entry(AUG, CID)
    if ovr is not None:
        drop_entry(OVR, CID)
    mo.append_cases(os.path.join(mig.STRICT_DIR, "process_records_tests.yaml"), strict)
    mo.append_cases(os.path.join(mig.LEGACY_DIR, "process_records_tests.yaml"), legacy)


if __name__ == "__main__":
    main()
