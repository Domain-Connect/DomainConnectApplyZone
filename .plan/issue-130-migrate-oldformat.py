"""
Issue #130: the project-specific strict cases in the old format
(test/test_definitions/standard-strict/*_tests.yaml, suite types
process_records / apply_template): expect.new_count / delete_count are replaced
by expect.created / deleted / changed, derived mechanically from
input.zone_records and expect.records with the same rules as
issue-130-migrate.py (library-model records, ownership compared).

Text-level edit (the files carry comments).  Run from the repository root:
    PYTHONPATH=. python .plan/issue-130-migrate-oldformat.py [--write]
"""
import importlib.util
import json
import os
import re
import sys

import yaml

spec = importlib.util.spec_from_file_location(
    "mig", os.path.join(os.path.dirname(__file__), "issue-130-migrate.py"))
mig = importlib.util.module_from_spec(spec)
sys.argv, argv = sys.argv[:1], sys.argv
spec.loader.exec_module(mig)
sys.argv = argv

STRICT_DIR = os.path.join("test", "test_definitions", "standard-strict")


def flow(rec):
    return json.dumps(rec, ensure_ascii=False)


def block(res, indent):
    created, deleted, changed = res
    pad = " " * indent
    out = []
    for key, recs in (("created", created), ("deleted", deleted)):
        if not recs:
            out.append("{}{}: []".format(pad, key))
            continue
        out.append("{}{}:".format(pad, key))
        out += ["{}  - {}".format(pad, yaml.safe_dump(r, default_flow_style=True, width=4096,
                                                      allow_unicode=True, sort_keys=False).strip())
                for r in recs]
    if not changed:
        out.append("{}changed: []".format(pad))
    else:
        out.append("{}changed:".format(pad))
        for b, a in changed:
            for i, (k, r) in enumerate((("before", b), ("after", a))):
                lead = "  - " if i == 0 else "    "
                out.append("{}{}{}: {}".format(pad, lead, k, yaml.safe_dump(
                    r, default_flow_style=True, width=4096, allow_unicode=True,
                    sort_keys=False).strip()))
    return out


def main():
    write = "--write" in sys.argv
    stats = {"migrated": 0, "skipped": []}
    for name in sorted(os.listdir(STRICT_DIR)):
        if not name.endswith("_tests.yaml"):
            continue
        path = os.path.join(STRICT_DIR, name)
        text = open(path).read()
        suite = yaml.safe_load(text)
        if suite.get("suite_type") not in ("process_records", "apply_template"):
            continue
        lines = text.split("\n")
        for case in suite.get("tests") or []:
            exp = case.get("expect") or {}
            if "new_count" not in exp and "delete_count" not in exp:
                continue
            if exp.get("records") is None or "exception" in exp:
                stats["skipped"].append(case["id"])
                continue
            inp = [mig.normalise(r) for r in case["input"].get("zone_records") or []]
            fin = [mig.normalise(r) for r in exp["records"]]
            res = mig.derive(inp, fin, True)
            c, d, ch = res
            if exp.get("new_count") not in (None, len(c) + len(ch)) or \
                    exp.get("delete_count") not in (None, len(d) + len(ch)):
                print("MISMATCH", case["id"], exp.get("new_count"), exp.get("delete_count"),
                      len(c), len(d), len(ch))
                stats["skipped"].append(case["id"])
                continue
            start = next(i for i, l in enumerate(lines)
                         if re.match(r"\s*- id:\s*{}\s*$".format(re.escape(case["id"])), l))
            idx = [i for i in range(start + 1, len(lines))
                   if re.match(r"\s+(new_count|delete_count):", lines[i])]
            nxt = next((i for i in range(start + 1, len(lines))
                        if re.match(r"\s*- id:", lines[i])), len(lines))
            idx = [i for i in idx if i < nxt]
            indent = len(lines[idx[0]]) - len(lines[idx[0]].lstrip())
            new = block(res, indent)
            lines = lines[:idx[0]] + new + [l for i, l in enumerate(lines[idx[0]:], idx[0])
                                            if i not in idx]
            stats["migrated"] += 1
        if write:
            open(path, "w").write("\n".join(lines))
    print(stats)


if __name__ == "__main__":
    main()
