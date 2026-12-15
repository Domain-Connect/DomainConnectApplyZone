"""
Issue #130 (user decisions C and "one template definition per case"): move
compliance cases out of compliance/ into the strict project-specific suite
(old format), with their augmentation (incl. the resolver's results) and
their legacy override (into the legacy old-format suite).

- apply_sequence cases whose steps define the same template id (providerId +
  serviceId, case-insensitive; inline or vendored) with different content
  -> standard-strict/process_records_sequence_tests.yaml (suite_type
  process_records_sequence), one case per run (<id>__tracking /
  <id>__non_tracking for a case of kind "both").
- d05_rrset_ttl_redir_rendered_joins_existing (apply) ->
  standard-strict/process_records_tests.yaml.

Every step becomes a process_records call with the arguments the compliance
harness passed (call_library); an apply_template step uses the records of
its template (same ids, unique_id, multiInstance).  Expected values are
converted, not changed: records = the expected zone (library form, with the
ownership entries if the run had `ownership`), created / deleted / changed
in library form, contains / spf_terms with relative names.

Run from the repository root:
    PYTHONPATH=. python .plan/issue-130-move-out.py [--write]
"""
import argparse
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

ROOT = os.getcwd()
COMP = os.path.join(ROOT, "compliance")
SEQ_OUT = os.path.join(mig.STRICT_DIR, "process_records_sequence_tests.yaml")
SEQ_LEGACY = os.path.join(mig.LEGACY_DIR, "process_records_sequence_tests.yaml")
APPLY_OUT = os.path.join(mig.STRICT_DIR, "process_records_tests.yaml")
APPLY_LEGACY = os.path.join(mig.LEGACY_DIR, "process_records_tests.yaml")
MOVE_APPLY = {("apply/process_records_redir_tests.yaml",
               "d05_rrset_ttl_redir_rendered_joins_existing")}


def template_id(t):
    return (t["providerId"].lower(), t["serviceId"].lower())


def violations(case):
    """[(step a, step b, (pid, sid), differing fields)]."""
    seen, out = {}, []
    for n, st in enumerate(case["input"]["steps"], 1):
        t = cu.case_template(st)
        k = template_id(t)
        if k in seen:
            m, t0 = seen[k]
            if t != t0:
                out.append((m, n, k, sorted(x for x in set(t) | set(t0)
                                            if t.get(x) != t0.get(x))))
        else:
            seen[k] = (n, t)
    return out


def lib(rr, domain, private):
    """A compliance-format (or library) expected record in library form."""
    rec = cu.expected_record(domain)(rr)
    return {k: v for k, v in rec.items() if private or not k.startswith("_")}


def expect_of(sa, expect, domain, legacy):
    """Old-format step / case expect from an augmentation step and the
    compliance expect (success or error)."""
    out = {}
    if expect.get("outcome") == "error":
        if "exception" not in sa:
            raise ValueError("error step without exception")
        out["exception"] = sa["exception"]
        if sa.get("zone_unchanged"):
            out["zone_unchanged"] = True
        return out
    private = "ownership" in sa
    zone = expect.get("zone", sa.get("zone"))
    if "records" in sa:
        out["records"] = [{k: v for k, v in r.items() if private or not k.startswith("_")}
                          for r in sa["records"]]
    elif zone is not None:
        out["records"] = cu.library_records(zone, domain, sa.get("ownership"),
                                            sa.get("extra_records"))
        if not private:
            out["records"] = cu.strip_private(out["records"])
    if not legacy:
        for key in ("created", "deleted"):
            if key in sa:
                out[key] = [lib(r, domain, private) for r in sa[key]]
        if "changed" in sa:
            out["changed"] = [{"before": lib(c["before"], domain, private),
                               "after": lib(c["after"], domain, private)}
                              for c in sa["changed"]]
    for key in ("new_count", "delete_count"):
        if key in sa:
            out[key] = sa[key]
    if expect.get("contains"):
        out["contains"] = [cu.to_library(rr, domain) for rr in expect["contains"]]
    if expect.get("spf_terms"):
        out["spf_terms"] = {cu.owner_relative(f, domain): t
                            for f, t in expect["spf_terms"].items()}
    out["compare_ownership"] = private
    return out


def call_args(binding, template, inp_step, sa_inputs, track, plain):
    """process_records arguments as call_library passes them."""
    inputs = sa_inputs or {}
    for k in ("qs", "sig", "key", "dns", "mode"):
        if k in plain:
            raise ValueError("unsupported input {}".format(k))
    if binding == "apply_template":
        prov = inputs.get("provider_id", template["providerId"])
        serv = inputs.get("service_id", template["serviceId"])
    else:
        prov = inputs.get("provider_id", template.get("providerId") if track else None)
        serv = inputs.get("service_id", template.get("serviceId") if track else None)
    out = {"template_records": copy.deepcopy(template["records"]),
           "host": "" if inp_step.get("host") is None else inp_step["host"]}
    if inp_step.get("params"):
        out["params"] = inp_step["params"]
    if inp_step.get("group_ids"):
        out["group_ids"] = inp_step["group_ids"]
    out["multi_aware"] = track
    if template.get("multiInstance"):
        out["multi_instance"] = True
    if binding == "apply_template" and not track:
        prov = serv = None
    for k, v in (("provider_id", prov), ("service_id", serv),
                 ("unique_id", inputs.get("unique_id")),
                 ("redirect_records", inputs.get("redirect_records"))):
        if v is not None:
            out[k] = v
    if binding == "apply_template" and inputs.get("redirect_records") is None \
            and any(r["type"].upper() in ("REDIR301", "REDIR302") for r in template["records"]):
        out["redirect_records"] = cu.REDIR_TEMPLATE_RECORDS
    return out


def convert(case, aug, binding, track, legacy, suffix, suite_type):
    a = cu.effective_aug(aug, track)
    inp = case["input"]
    domain = inp["domain"]
    zone = copy.deepcopy(a["zone_records"]) if "zone_records" in a \
        else cu.zone_to_library(inp.get("zone"), domain)
    out = {"id": case["id"] + suffix, "description": case.get("description", case["id"])}
    if suite_type == "apply":
        args = call_args(a.get("binding", binding), cu.case_template(inp), inp,
                         a.get("inputs"), track, inp)
        out["input"] = dict([("zone_records", zone)] + list(args.items()) +
                            [("domain", domain)])
        out["expect"] = expect_of(a, case.get("expect") or {"outcome": "success"},
                                  domain, legacy)
        if out["expect"].get("compare_ownership") is True:
            del out["expect"]["compare_ownership"]   # the old format's default
        return out
    steps = []
    step_augs = a.get("steps") or [{}] * len(inp["steps"])
    for st, sa in zip(inp["steps"], step_augs):
        sa = sa or {}
        step = call_args(sa.get("binding", binding), cu.case_template(st), st,
                         sa.get("inputs"), track, st)
        e = expect_of(sa, st.get("expect") or {"outcome": "success"}, domain, legacy)
        if not e.get("compare_ownership"):
            e.pop("compare_ownership", None)
        if e:
            step["expect"] = e
        steps.append(step)
    out["input"] = {"domain": domain, "zone_records": zone, "steps": steps}
    return out


def tags_comment(case, why):
    return why


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    augs = cu.augmentation_files()
    ovrs = cu.override_files()
    moved = []       # (rel, case id, kind, reason)
    strict_seq, legacy_seq, strict_apply, legacy_apply = [], [], [], []
    comp_changes = {}
    for rel, suite in cu.compliance_files():
        st = suite["suite_type"]
        if st not in ("apply", "apply_sequence"):
            continue
        keep = []
        for case in suite.get("tests") or []:
            if st == "apply_sequence":
                v = violations(case)
                reason = "; ".join("steps {} and {} define {}.{} differently ({})".format(
                    m, n, k[0], k[1], ", ".join(f)) for m, n, k, f in v)
            else:
                v = (rel, case["id"]) in MOVE_APPLY
                reason = ("tests this library's RRset-TTL rule for the provider's "
                          "redirect records, which the compliance README excludes")
            if not v:
                keep.append(case)
                continue
            apath = next(p for p, d in augs.items() if d["compliance"] == rel)
            aug = (augs[apath]["tests"] or {}).pop(case["id"]) or {}
            binding = aug.get("binding", augs[apath].get("binding"))
            opath = next((p for p, d in ovrs.items() if d["compliance"] == rel
                          and case["id"] in (d.get("tests") or {})), None)
            ovr = ovrs[opath]["tests"].pop(case["id"]) if opath else None
            moved.append((rel, case["id"], case["kind"], reason, bool(ovr)))
            for suffix, track in cu.runs(case["kind"]):
                new = convert(case, aug, binding, track, False, suffix, st)
                new["_comment"] = "Moved from compliance/{} (#130): {}.".format(rel, reason)
                (strict_seq if st == "apply_sequence" else strict_apply).append(new)
                if aug.get("skip_legacy"):
                    c, a = cu.apply_override(case, aug, ovr, track)
                    lg = convert(c, a, binding, track, True, suffix, st)
                    lg["_comment"] = "Moved from compliance/{} (#130). {}".format(
                        rel, ovr.get("reason", ""))
                    (legacy_seq if st == "apply_sequence" else legacy_apply).append(lg)
        if len(keep) != len(suite.get("tests") or []):
            comp_changes[rel] = [c["id"] for c in suite["tests"] if c not in keep]
    print(json.dumps([m[:4] for m in moved], indent=1))
    print("strict seq", len(strict_seq), "legacy seq", len(legacy_seq),
          "strict apply", len(strict_apply), "legacy apply", len(legacy_apply))
    if not args.write:
        return
    # compliance files: remove the cases (text surgery keeps comments/format)
    for rel, ids in comp_changes.items():
        remove_cases(os.path.join(COMP, rel), ids)
    for p, d in augs.items():
        _text = mig.emit(p, d)  # read before truncating
        open(p, "w").write(_text)
    for p, d in ovrs.items():
        _text = mig.emit(p, d)  # read before truncating
        open(p, "w").write(_text)
    append_cases(SEQ_OUT, strict_seq, new_header=SEQ_HEADER)
    append_cases(SEQ_LEGACY, legacy_seq)
    append_cases(APPLY_OUT, strict_apply)
    append_cases(APPLY_LEGACY, legacy_apply)
    json.dump([list(m) for m in moved], open(os.path.join(HERE, "issue-130-moved.json"), "w"),
              indent=1)


SEQ_HEADER = '''version: "1.0"
suite_type: process_records_sequence
description: "Multi-step process_records scenarios (standard-strict, project-specific)"

# =============================================================================
# Project-specific sequences (#130): cases moved out of compliance/ because a
# template changes its definition between steps (the compliance suite does
# not cover templates that change to a different version), and similar
# library-specific sequences.  Format: see test_process_records_sequence.py.
# =============================================================================

tests:
'''


def remove_cases(path, ids):
    """Remove the cases *ids* (and the comment lines directly above each)
    from a compliance file, keeping everything else as it is."""
    lines = open(path).read().split("\n")
    starts = [i for i, l in enumerate(lines) if l.startswith("  - id: ")]
    drop = set()
    for k, i in enumerate(starts):
        cid = lines[i][len("  - id: "):].strip()
        if cid not in ids:
            continue
        end = starts[k + 1] if k + 1 < len(starts) else len(lines)
        # the next case's leading comments belong to the next case
        while end > i + 1 and (lines[end - 1].startswith("  #") or lines[end - 1] == ""):
            end -= 1
        # the case's own comment lines; a section banner ("# ----") stays
        begin = i
        while begin > 0 and lines[begin - 1].startswith("  #") and \
                not lines[begin - 1].startswith("  # ---"):
            begin -= 1
        drop.update(range(begin, end))
        # one blank separator line
        if end < len(lines) and lines[end] == "":
            drop.add(end)
    out = [l for i, l in enumerate(lines) if i not in drop]
    text = "\n".join(out)
    doc = yaml.safe_load(text)
    left = {c["id"] for c in doc.get("tests") or []}
    if left & set(ids):
        raise ValueError("not removed from {}: {}".format(path, left & set(ids)))
    open(path, "w").write(text)


def dump_case(case):
    case = dict(case)
    comment = case.pop("_comment", None)
    text = mig.dump([case]).rstrip("\n")
    body = "\n".join("  " + l if l else l for l in text.split("\n"))
    head = ""
    if comment:
        import textwrap
        head = "\n".join("  # " + l for l in textwrap.wrap(comment, 76)) + "\n"
    return head + body + "\n"


def append_cases(path, cases, new_header=None):
    if not cases:
        return
    if not os.path.exists(path):
        text = new_header
    else:
        text = open(path).read().rstrip("\n") + "\n"
    text += "\n" + "\n".join(dump_case(c) for c in cases)
    doc = yaml.safe_load(text)
    ids = [c["id"] for c in doc["tests"]]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate ids in {}".format(path))
    open(path, "w").write(text)


if __name__ == "__main__":
    main()
