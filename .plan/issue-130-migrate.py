"""
Issue #130: mechanical migration of the strict augmentations to the v2 result
(created / deleted / changed), from today's test data only (never from what
the library returns).

Run from the repository root:
    PYTHONPATH=. python .plan/issue-130-migrate.py [--write] [--report FILE]

Derivation per run (and per sequence step):
  input zone  = augmentation zone_records, else the compliance zone (unowned);
                for a later sequence step the expected final zone of the
                previous success step (unknown if that step has no full zone)
  final zone  = augmentation records, else expect.zone (+ ownership, extra_records)
  - both normalised as the documented rules say: legacy _dc read as _dc2
    (#87), string fields lowercased except TXT/custom data (normalisation)
  - deleted = input minus final, created = final minus input (multisets;
    ownership fields compared only if the run has `ownership`)
  - pairing (#130, approved): 1. same id (none in the test data), 2. equal
    apart from "_" fields, 3. the only remaining deleted and added record of
    an owner name + type.
Today's new_count/delete_count are cross-checked (created+changed /
deleted+changed) and replaced.  skip_legacy cases keep their legacy count
checks: missing counts are written into the legacy override.
"""
import argparse
import collections
import copy
import glob
import json
import os
import sys

import yaml

sys.path.insert(0, os.path.join(os.getcwd(), "test"))
import compliance_utils as cu  # noqa: E402

ROOT = os.getcwd()
STRICT_DIR = os.path.join(ROOT, "test", "test_definitions", "standard-strict")
LEGACY_DIR = os.path.join(ROOT, "test", "test_definitions", "legacy")
CORE = {"A", "AAAA", "CNAME", "APEXCNAME", "MX", "NS", "SRV", "TXT", "SPFM", "REDIR301", "REDIR302"}
FLAGS = ("_delete", "_replace")


# --------------------------------------------------------------------------- YAML
class Flow(dict):
    pass


class Dumper(yaml.SafeDumper):
    pass


Dumper.add_representer(Flow, lambda d, x: d.represent_mapping(
    "tag:yaml.org,2002:map", x.items(), flow_style=True))
Dumper.add_representer(collections.OrderedDict, lambda d, x: d.represent_mapping(
    "tag:yaml.org,2002:map", x.items(), flow_style=False))


def _flowify(x):
    if isinstance(x, dict):
        if x and all(not isinstance(v, (dict, list)) or
                     (isinstance(v, list) and all(not isinstance(e, (dict, list)) for e in v))
                     for v in x.values()):
            return Flow(x)
        return collections.OrderedDict((k, _flowify(v)) for k, v in x.items())
    if isinstance(x, list):
        return [_flowify(e) for e in x]
    return x


def dump(obj):
    norm = lambda o: json.loads(json.dumps(o))
    for uni in (True, False):
        text = yaml.dump(_flowify(obj), Dumper=Dumper, sort_keys=False, allow_unicode=uni,
                         width=4096, default_flow_style=False)
        if norm(yaml.safe_load(text)) == norm(obj):
            return text
    raise ValueError("round-trip failed")


def emit(path, doc):
    header = []
    for line in open(path).read().split("\n"):
        if line.startswith("#") or (line == "" and header):
            header.append(line)
        else:
            break
    out = ["\n".join(header).rstrip("\n"), ""]
    out.append(yaml.safe_dump({k: v for k, v in doc.items() if k != "tests"}, sort_keys=False,
                              default_flow_style=False, width=4096,
                              allow_unicode=True).rstrip("\n"))
    out.append("tests:")
    for cid, entry in (doc.get("tests") or {}).items():
        if entry:
            text = dump({cid: entry}).rstrip("\n")
            out.append("\n".join("  " + l if l else l for l in text.split("\n")))
        else:
            out.append("  {}: {{}}".format(cid))
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------- derivation
def normalise(rec):
    """Documented input normalisation: _dc read as _dc2 (#87), lowercase."""
    rec = {k: copy.deepcopy(v) for k, v in rec.items() if k not in FLAGS}
    t = str(rec.get("type", "")).upper()
    rec["type"] = t
    if "_dc2" not in rec and isinstance(rec.get("_dc"), dict):
        rec["_dc2"] = [rec["_dc"]]
    rec.pop("_dc", None)
    if rec.get("_dc2") is None:
        rec.pop("_dc2", None)
    keep = {"type"} | ({"data"} if t == "TXT" or t not in CORE else set())
    return {k: (v.lower() if isinstance(v, str) and k not in keep and not k.startswith("_") else v)
            for k, v in rec.items()}


def content(rec, private):
    return json.dumps({k: v for k, v in rec.items() if private or not k.startswith("_")},
                      sort_keys=True)


def name_key(name):
    """Owner names compare as documented (#79): lowercased, non-ASCII labels
    as A-labels (bücher == xn--bcher-kva)."""
    import idna
    out = []
    for label in str(name).lower().split("."):
        if any(ord(c) > 127 for c in label):
            try:
                label = idna.alabel(label).decode("ascii")
            except (idna.IDNAError, UnicodeError, ValueError):
                pass
        out.append(label)
    return ".".join(out)


def owner_key(rec):
    """Type + DNS owner name (#73: SRV is _service._proto[.name]; the
    protocol may be stored with or without its underscore)."""
    name = name_key(rec.get("name", "")) or "@"
    if rec["type"] == "SRV" and rec.get("service") and rec.get("protocol"):
        prefix = "{}._{}".format(name_key(rec["service"]), name_key(rec["protocol"]).lstrip("_"))
        name = prefix if name == "@" else prefix + "." + name
    return (rec["type"], name)


# Runs whose ownership-only changes the data cannot show (tracking runs whose
# augmentation has no `ownership`, so the derivation compares without "_"
# fields): they get no created/deleted/changed here and go to the resolver
# with the other non-derivable runs (.plan/issue-130-nonderivable.md).
PENDING = set(l.strip() for l in open(os.path.join(os.path.dirname(__file__),
                                                   "issue-130-pending.txt"))
              if l.strip() and not l.startswith("#"))


def derive(inp, fin, private):
    left = list(inp)
    created = []
    for f in fin:
        for i, x in enumerate(left):
            if content(x, private) == content(f, private):
                del left[i]
                break
        else:
            created.append(f)
    deleted = left
    changed = []
    for b in list(deleted):          # 2. only the ownership differs
        for a in created:
            if owner_key(a) == owner_key(b) and content(a, False) == content(b, False):
                changed.append((b, a))
                deleted.remove(b)
                created.remove(a)
                break
    groups = collections.defaultdict(lambda: ([], []))
    for b in deleted:
        groups[owner_key(b)][0].append(b)
    for a in created:
        groups[owner_key(a)][1].append(a)
    for bs, as_ in groups.values():  # 3. the only remaining pair of a key
        if len(bs) == 1 and len(as_) == 1:
            changed.append((bs[0], as_[0]))
            deleted.remove(bs[0])
            created.remove(as_[0])
    return created, deleted, changed


def expected_final(a, expect, domain):
    if "records" in a:
        return [normalise(r) for r in a["records"]], True
    if "zone" not in expect:
        return None, False
    recs = cu.library_records(expect["zone"], domain, a.get("ownership"), a.get("extra_records"))
    return [normalise(r) for r in recs], False


def out_record(rec, domain, library, private):
    rec = {k: v for k, v in rec.items() if private or not k.startswith("_")}
    if library:
        return rec
    rr = cu.to_compliance(rec, domain)
    rr.update({k: v for k, v in rec.items() if k.startswith("_")})
    return rr


def result_entry(res, domain, library, private):
    created, deleted, changed = res
    return {
        "created": [out_record(r, domain, library, private) for r in created],
        "deleted": [out_record(r, domain, library, private) for r in deleted],
        "changed": [{"before": out_record(b, domain, library, private),
                     "after": out_record(a, domain, library, private)} for b, a in changed],
    }


STATS = collections.Counter()
REPORT = {"mismatch": [], "nonderivable": [], "pending": [], "runs": {}}


def check_counts(cid, run, a, res):
    nc, dc = a.get("new_count"), a.get("delete_count")
    created, deleted, changed = res
    if nc is not None and nc != len(created) + len(changed) or \
            dc is not None and dc != len(deleted) + len(changed):
        REPORT["mismatch"].append((cid, run, nc, dc, len(created), len(deleted), len(changed)))
        return False
    STATS["counts_ok" if nc is not None or dc is not None else "no_counts"] += 1
    return True


def one(cid, run, zone, a, expect, domain):
    """(entry or None, final zone or None)."""
    if expect.get("outcome", "success") == "error" or "exception" in a:
        return None, zone
    fin, library = expected_final(a, expect, domain)
    test = "test_{}{}".format(cid, {"tracking": "__tracking", "non-tracking": "__non_tracking"}[run])
    if "#" not in cid and (test in PENDING or "test_" + cid in PENDING):
        REPORT["pending"].append((cid, run))
        return None, fin
    if fin is None or zone is None:
        REPORT["nonderivable"].append((cid, run))
        return None, None
    private = "ownership" in a
    res = derive(zone, fin, private)
    if not check_counts(cid, run, a, res):
        return None, fin
    library = library or "zone_records" in a
    REPORT["runs"][(cid, run)] = res
    return result_entry(res, domain, library, private), fin


def migrate_entry(case, entry, suite_type):
    """Return the migrated augmentation entry (a new dict)."""
    entry = copy.deepcopy(entry or {})
    inp = case["input"]
    domain = inp["domain"]
    runs = cu.runs(case["kind"])
    both = case["kind"] == cu.BOTH
    derived = {}
    for suffix, track in runs:
        run = cu.TRACKING if track else cu.NON_TRACKING
        a = cu.effective_aug(entry, track)
        zone = [normalise(r) for r in (a["zone_records"] if "zone_records" in a
                                       else cu.zone_to_library(inp.get("zone"), domain))]
        if suite_type == "apply":
            res, _ = one(case["id"], run, zone, a, case.get("expect") or {}, domain)
            derived[run] = res
        else:
            steps = a.get("steps") or [{}] * len(inp["steps"])
            out = []
            for n, (step, sa) in enumerate(zip(inp["steps"], steps)):
                sa = sa or {}
                res, zone = one("{}#{}".format(case["id"], n + 1), run, zone, sa,
                                step.get("expect") or {}, domain)
                out.append(res)
            derived[run] = out

    def strip_counts(d):
        d.pop("new_count", None)
        d.pop("delete_count", None)

    if suite_type == "apply":
        for run, res in derived.items():
            if res is None:
                continue
            if both:
                if entry.get(run) is None:
                    entry[run] = {}
                target = entry[run]
            else:
                target = entry
                if isinstance(entry.get(run), dict):
                    strip_counts(entry[run])
            strip_counts(target)
            target.update(res)
        if all(derived.values()):
            strip_counts(entry)
        return entry

    # sequences
    def apply_steps(steps, res_list):
        steps = [dict(s or {}) for s in steps]
        for s, res in zip(steps, res_list):
            if res is not None:
                strip_counts(s)
                s.update(res)
        return steps

    n_steps = len(inp["steps"])
    sections_have_steps = {run: "steps" in (entry.get(run) or {}) for run in derived}
    if not both:
        run = next(iter(derived))
        holder = entry.get(run) if sections_have_steps[run] else entry
        holder["steps"] = apply_steps(holder.get("steps") or [{}] * n_steps, derived[run])
        return entry
    if all(sections_have_steps.values()):
        for run in derived:
            entry[run]["steps"] = apply_steps(entry[run]["steps"], derived[run])
        return entry
    base = entry.get("steps") or [{}] * n_steps
    per_run = {run: apply_steps((entry.get(run) or {}).get("steps") or base, derived[run])
               for run in derived}
    if not any(sections_have_steps.values()) and \
            json.dumps(per_run[cu.TRACKING]) == json.dumps(per_run[cu.NON_TRACKING]):
        entry["steps"] = per_run[cu.TRACKING]
        return entry
    for run in derived:
        if entry.get(run) is None:
            entry[run] = {}
        entry[run]["steps"] = per_run[run]
    entry.pop("steps", None)
    return entry


def counts_of(a, suite_type, n_steps):
    if suite_type == "apply":
        return (a.get("new_count"), a.get("delete_count"))
    steps = a.get("steps") or [{}] * n_steps
    return tuple(((s or {}).get("new_count"), (s or {}).get("delete_count")) for s in steps)


def preserve_legacy(case, old_entry, new_entry, ovr, suite_type):
    """For skip_legacy: keep the counts the legacy run checked before."""
    changed = False
    n_steps = len(case["input"].get("steps") or [])
    for suffix, track in cu.runs(case["kind"]):
        run = cu.TRACKING if track else cu.NON_TRACKING
        a_old = cu.effective_aug(cu.apply_override(case, old_entry, ovr, track)[1], track)
        a_new = cu.effective_aug(cu.apply_override(case, new_entry, ovr, track)[1], track)
        before, after = counts_of(a_old, suite_type, n_steps), counts_of(a_new, suite_type, n_steps)
        if before == after:
            continue
        target = ovr
        if case["kind"] == cu.BOTH:
            ovr.setdefault(run, {})
            target = ovr[run]
        aug = target.setdefault("augmentation", {})
        if suite_type == "apply":
            if a_old.get("new_count") is not None:
                aug["new_count"] = a_old["new_count"]
            if a_old.get("delete_count") is not None:
                aug["delete_count"] = a_old["delete_count"]
        else:
            aug["steps"] = copy.deepcopy(a_old.get("steps"))
        changed = True
    return changed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--report")
    args = ap.parse_args()
    comp = {rel: suite for rel, suite in cu.compliance_files()}
    ovr_docs = {}
    for path in sorted(glob.glob(os.path.join(LEGACY_DIR, "*.override.yaml"))):
        ovr_docs[path] = yaml.safe_load(open(path))
    ovr_index = {(d["compliance"], cid): (p, cid) for p, d in ovr_docs.items()
                 for cid in (d.get("tests") or {})}
    touched_ovr = set()
    for path in sorted(glob.glob(os.path.join(STRICT_DIR, "*.augmentation.yaml"))):
        doc = yaml.safe_load(open(path))
        suite = comp[doc["compliance"]]
        if suite["suite_type"] not in ("apply", "apply_sequence"):
            continue
        tests = doc.get("tests") or {}
        for case in suite.get("tests") or []:
            old = tests.get(case["id"]) or {}
            new = migrate_entry(case, old, suite["suite_type"])
            if old.get("skip_legacy"):
                p, cid = ovr_index[(doc["compliance"], case["id"])]
                if preserve_legacy(case, old, new, ovr_docs[p]["tests"][cid], suite["suite_type"]):
                    touched_ovr.add(p)
            tests[case["id"]] = new
        if args.write:
            _text = emit(path, doc)  # read before truncating
            open(path, "w").write(_text)
    if args.write:
        for p in touched_ovr:
            _text = emit(p, ovr_docs[p])  # read before truncating
            open(p, "w").write(_text)
    print(STATS, "mismatch:", len(REPORT["mismatch"]), "nonderivable:", len(REPORT["nonderivable"]), "pending:", len(REPORT["pending"]),
          "legacy overrides touched:", sorted(os.path.basename(p) for p in touched_ovr))
    for m in REPORT["mismatch"]:
        print("MISMATCH", m)
    if args.report:
        runs = {"{}|{}".format(*k): [len(x) for x in v] for k, v in REPORT["runs"].items()}
        json.dump({"runs": runs, "nonderivable": REPORT["nonderivable"],
                   "pending": REPORT["pending"],
                   "mismatch": REPORT["mismatch"]}, open(args.report, "w"), indent=1)


if __name__ == "__main__":
    main()
