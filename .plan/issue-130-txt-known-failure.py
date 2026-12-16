"""
Issue #130 round 4 (user decision A): duplicate_skip_txt,
duplicate_skip_txt_at_vs_empty and duplicate_dont_skip_txt_case_diff keep the
QA-corrected expectation (template TXT data is presentation format) and are
known failures until #133.  Their legacy runs get skip_legacy plus a legacy
override that records today's legacy result (final zone and counts per run).
Run from the repository root: PYTHONPATH=. python <this> [--write]
"""
import copy
import importlib.util
import os
import sys

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("qs", os.path.join(HERE, "issue-130-qa-split.py"))
qs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qs)
cu, mig = qs.cu, qs.mig

IDS = ["duplicate_skip_txt", "duplicate_skip_txt_at_vs_empty", "duplicate_dont_skip_txt_case_diff"]
REL = "apply/identical_records.yaml"
OVR = os.path.join(mig.LEGACY_DIR, "apply.identical_records.override.yaml")
AUG = os.path.join(mig.STRICT_DIR, "apply.identical_records.augmentation.yaml")
REASON = "Known failure until #133: template TXT data is used raw (quotes included)."


def legacy_result(case, aug, binding, track):
    inp = case["input"]
    a = cu.effective_aug(aug, track)
    zone = copy.deepcopy(a["zone_records"]) if "zone_records" in a \
        else cu.zone_to_library(inp.get("zone"), inp["domain"])
    plain = {k: v for k, v in inp.items() if k not in ("template", "zone", "domain", "host",
                                                      "params", "group_ids")}
    new, deleted, final = cu.call_library(binding, cu.case_template(inp), zone, inp["domain"],
                                          inp.get("host"), inp.get("params"),
                                          inp.get("group_ids"), track, cu.LEGACY,
                                          a.get("inputs"), plain)
    return (cu.zone_to_compliance(cu.strip_private(final), inp["domain"]),
            len(new), len(deleted))


def main():
    cases = {c["id"]: c for c in yaml.safe_load(open(os.path.join("compliance", REL)))["tests"]}
    aug_suite = yaml.safe_load(open(AUG))
    blocks = {}
    for cid in IDS:
        aug = aug_suite["tests"][cid]
        binding = aug.get("binding", aug_suite.get("binding"))
        lines = ["  {}:".format(cid), "    reason: '{}'".format(REASON)]
        for suffix, track in cu.runs(cases[cid]["kind"]):
            zone, n, d = legacy_result(cases[cid], aug, binding, track)
            lines.append("    {}:".format("tracking" if track else "non-tracking"))
            lines.append("      expect:")
            lines.append("        zone:")
            for rr in zone:
                lines.append("        - " + yaml.safe_dump(rr, default_flow_style=True,
                                                         width=4096, allow_unicode=True,
                                                         sort_keys=False).strip())
            lines.append("      augmentation: {{new_count: {}, delete_count: {}}}".format(n, d))
        blocks[cid] = lines
        if not aug.get("skip_legacy"):
            raise ValueError(cid + " has no skip_legacy")
    print("\n".join(l for b in blocks.values() for l in b))
    if "--write" not in sys.argv:
        return
    entries = qs.entry_blocks(OVR)
    text = open(OVR).read().split("\n")
    head = text[:text.index("tests:") + 1]
    out = list(head)
    for cid, block in entries.items():
        out.extend(blocks.get(cid, block))
    open(OVR, "w").write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
