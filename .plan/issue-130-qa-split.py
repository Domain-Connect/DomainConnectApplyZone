"""
Issue #130, round 4: bring in the QA-reviewed and split compliance suite
(/home/vscode/qa-review/compliance) and re-split the augmentation and legacy
override files to mirror its layout.

- Every augmentation / override entry is copied as text, unchanged; an entry
  gets an own `binding:` line only when its binding differs from the binding
  of its new augmentation file (the most common one of its entries).
- New file names: test_definitions/standard-strict/<dir>.<base>.augmentation.yaml
  and test_definitions/legacy/<dir>.<base>.override.yaml for
  compliance/<dir>/<base>.yaml (<dir> disambiguates e.g. record_types.yaml in
  apply/ and validate_template/).
- Deleted cases (QA out/deleted.yaml): entries dropped.
- Moved cases (QA out/moved-to-project-specific.yaml): apply cases converted
  to the old format (strict process_records_tests.yaml plus a legacy twin
  per run), validate_template / public_key cases appended as they are to the
  strict project-specific suites.

Run from the repository root, BEFORE compliance/ is replaced:
    PYTHONPATH=. python .plan/issue-130-qa-split.py [--write]
"""
import argparse
import collections
import glob
import importlib.util
import os
import re
import shutil
import sys

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("mo", os.path.join(HERE, "issue-130-move-out.py"))
mo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mo)
cu, mig = mo.cu, mo.mig

QA = "/home/vscode/qa-review"
ROOT = os.getcwd()
COMP = os.path.join(ROOT, "compliance")
STRICT, LEGACY = mig.STRICT_DIR, mig.LEGACY_DIR

AUG_HEADER = """# Strict augmentation (issue #121) of ../../../compliance/{rel}.
# One entry per compliance case id; only what the compliance case cannot say
# (exception class, counts, ownership, library-only inputs, ...).
# Format: test/README.md, section "Running the compliance suite in this library".
"""
OVR_HEADER = """# Legacy overrides (deprecated legacy API, issues #121, #130) of
# ../../../compliance/{rel}.
# One entry per compliance case whose augmentation has skip_legacy: true; it
# overrides only the fields that differ from the strict case.
# Format: test/README.md, section "Running the compliance suite in this library".
"""
ENTRY_RE = re.compile(r"^  ([A-Za-z0-9_.\-]+):(?: (.*))?$")


def entry_blocks(path):
    """{id: [lines]} of the tests: mapping of an augmentation/override file."""
    lines = open(path).read().rstrip("\n").split("\n")
    i = lines.index("tests:")
    out, cur = collections.OrderedDict(), None
    for line in lines[i + 1:]:
        m = ENTRY_RE.match(line)
        if m:
            cur = m.group(1)
            out[cur] = [line]
        elif cur is None:
            if line.strip():
                raise ValueError("{}: text before first entry: {!r}".format(path, line))
        else:
            out[cur].append(line)
    for cid, block in out.items():
        while block and not block[-1].strip():
            block.pop()
    return out


def with_binding(block, binding):
    first = block[0]
    m = ENTRY_RE.match(first)
    cid, rest = m.group(1), m.group(2)
    if rest is None:
        return [first, "    binding: {}".format(binding)] + block[1:]
    if rest == "{}":
        return ["  {}:".format(cid), "    binding: {}".format(binding)]
    if rest.startswith("{"):
        return ["  {}: {{binding: {}, {}".format(cid, binding, rest[1:])] + block[1:]
    raise ValueError("cannot add binding to {}: {!r}".format(cid, first))


def new_name(rel, kind):
    d, base = rel.split("/")
    return "{}.{}.{}.yaml".format(d, base[:-len(".yaml")], kind)


def qa_cases(path):
    return [c["id"] for c in yaml.safe_load(open(path)).get("tests") or []]


def qa_blocks(path):
    """{id: text} of the cases of a QA output file, without '# Source:'."""
    lines = open(path).read().rstrip("\n").split("\n")
    starts = [i for i, l in enumerate(lines) if l.startswith("  - id: ")]
    out = {}
    for k, i in enumerate(starts):
        begin = i
        while begin > 0 and lines[begin - 1].startswith("  #"):
            begin -= 1
        end = starts[k + 1] if k + 1 < len(starts) else len(lines)
        while end > i + 1 and (lines[end - 1].startswith("  #") or not lines[end - 1].strip()):
            end -= 1
        text = [l for l in lines[begin:end] if not l.startswith("  # Source:")]
        out[lines[i][len("  - id: "):].strip()] = "\n".join(text)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()

    deleted = set(qa_cases(os.path.join(QA, "out", "deleted.yaml")))
    moved_blocks = qa_blocks(os.path.join(QA, "out", "moved-to-project-specific.yaml"))
    moved = set(moved_blocks)
    print("deleted", sorted(deleted))
    print("moved", sorted(moved))

    # old entries: id -> (old rel, text block, effective binding)
    aug_entries, ovr_entries = {}, {}
    for path, suite in cu.augmentation_files().items():
        blocks = entry_blocks(path)
        if set(blocks) != set(suite.get("tests") or {}):
            raise ValueError("entry split mismatch in " + path)
        for cid, block in blocks.items():
            entry = suite["tests"][cid] or {}
            if cid in aug_entries:
                raise ValueError("duplicate augmentation id " + cid)
            aug_entries[cid] = (suite["compliance"], block,
                                entry.get("binding", suite.get("binding")), entry)
    old_ovr_paths = list(cu.override_files())
    for path, suite in cu.override_files().items():
        blocks = entry_blocks(path)
        if set(blocks) != set(suite.get("tests") or {}):
            raise ValueError("entry split mismatch in " + path)
        for cid, block in blocks.items():
            ovr_entries[cid] = (suite["compliance"], block, suite["tests"][cid])

    # moved apply cases -> old format (strict + legacy twin per run)
    strict_apply, legacy_apply = [], []
    comp_cases = {}
    for rel, suite in cu.compliance_files():
        for case in suite.get("tests") or []:
            comp_cases[case["id"]] = (rel, suite["suite_type"], case)
    for cid in sorted(moved):
        rel, st, case = comp_cases[cid]
        if st != "apply":
            continue
        _, _, binding, aug = aug_entries[cid]
        ovr = ovr_entries.get(cid, (None, None, None))[2]
        why = "QA Q12, single-label / numeric-TLD domain names" if "domain_param" in cid \
            else "QA Q17, depends on the provider's redirect records"
        for suffix, track in cu.runs(case["kind"]):
            new = mo.convert(case, aug, binding, track, False, suffix, st)
            new["_comment"] = "Moved from compliance/{} (#130, {}).".format(rel, why)
            strict_apply.append(new)
            c, a = (cu.apply_override(case, aug, ovr, track) if aug.get("skip_legacy")
                    else (case, aug))
            lg = mo.convert(c, a, binding, track, True, suffix, st)
            lg["_comment"] = "Moved from compliance/{} (#130, {}).{}".format(
                rel, why, " " + ovr["reason"] if ovr and ovr.get("reason") else "")
            legacy_apply.append(lg)
    print("strict apply", len(strict_apply), "legacy apply", len(legacy_apply))

    # new augmentation / override files from the QA layout
    new_files = {}
    seen = set()
    for path in sorted(glob.glob(os.path.join(QA, "compliance", "*", "*.yaml"))):
        rel = os.path.relpath(path, os.path.join(QA, "compliance"))
        ids = qa_cases(path)
        missing = [i for i in ids if i not in aug_entries]
        if missing:
            raise ValueError("no augmentation for {} in {}".format(missing, rel))
        seen.update(ids)
        bindings = collections.Counter(aug_entries[i][2] for i in ids)
        file_binding = bindings.most_common(1)[0][0]
        out = [AUG_HEADER.format(rel=rel), "version: '1.0'", "suite_type: augmentation",
               "compliance: " + rel]
        if file_binding:
            out.append("binding: " + file_binding)
        out.append("tests:")
        for i in ids:
            block = aug_entries[i][1]
            if aug_entries[i][2] != file_binding and "binding" not in aug_entries[i][3]:
                block = with_binding(block, aug_entries[i][2])
            out.extend(block)
        new_files[os.path.join(STRICT, new_name(rel, "augmentation"))] = "\n".join(out) + "\n"
        oids = [i for i in ids if i in ovr_entries]
        if oids:
            out = [OVR_HEADER.format(rel=rel), "version: '1.0'", "suite_type: legacy_override",
                   "compliance: " + rel, "tests:"]
            for i in oids:
                out.extend(ovr_entries[i][1])
            new_files[os.path.join(LEGACY, new_name(rel, "override"))] = "\n".join(out) + "\n"
    left = set(aug_entries) - seen
    if left != deleted | moved:
        raise ValueError("unaccounted ids: {}".format(sorted(left ^ (deleted | moved))))
    left_ovr = set(ovr_entries) - seen
    print("override entries dropped:", sorted(left_ovr))
    for p in sorted(new_files):
        print(" ", os.path.relpath(p, ROOT))

    if not args.write:
        return
    for path in list(cu.augmentation_files()) + old_ovr_paths:
        os.remove(path)
    for p, text in new_files.items():
        open(p, "w").write(text)
    mo.append_cases(os.path.join(STRICT, "process_records_tests.yaml"), strict_apply)
    mo.append_cases(os.path.join(LEGACY, "process_records_tests.yaml"), legacy_apply)
    # validate_template / public_key cases, as they are
    for suite_type, fname in (("validate_template", "draft05_validate_template_tests.yaml"),
                              ("public_key", "draft05_public_key_tests.yaml")):
        ids = [i for i in sorted(moved) if comp_cases[i][1] == suite_type]
        if not ids:
            continue
        path = os.path.join(STRICT, fname)
        if os.path.exists(path):
            text = open(path).read().rstrip("\n") + "\n"
        else:
            text = ("version: \"1.0\"\nsuite_type: {}\n"
                    "description: \"Public key assembly (project-specific)\"\n\n"
                    "# Cases moved out of compliance/ (#130, QA): behaviour the spec does not\n"
                    "# determine; this library's choice.\n\ntests:\n").format(suite_type)
        for i in ids:
            text += "\n  # Moved from compliance/{} (#130, QA).\n".format(comp_cases[i][0])
            text += moved_blocks[i] + "\n"
        doc = yaml.safe_load(text)
        if len({c["id"] for c in doc["tests"]}) != len(doc["tests"]):
            raise ValueError("duplicate ids in " + path)
        open(path, "w").write(text)
    shutil.rmtree(COMP)
    shutil.copytree(os.path.join(QA, "compliance"), COMP)


if __name__ == "__main__":
    main()
