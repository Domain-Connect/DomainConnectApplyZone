# coding=utf-8
"""
One-off extraction of the implementation-agnostic compliance suite (#121).

Not kept: deleted before the final merge, lives in git history only.

Usage (from the repository root):
    .venv/bin/python tools/extract_compliance_121.py PROXY_PYTHON PROXY_BACKEND_DIR PROXY_DRIVER [--write]

PROXY_* run the DomainConnectProxy dns_transformer (domainconnect config with
a local override, see .plan/issue-121.md) in a separate interpreter; its
output must equal test/compliance_utils.to_compliance for every record.

Without --write only the report is printed.
"""
import collections
import copy
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "test"))
sys.path.insert(0, ROOT)

import compliance_utils as cu  # noqa: E402
from harness_utils import STRICT, LEGACY, EXCEPTION_MAP, TEMPLATE_DIR  # noqa: E402

DEF = os.path.join(ROOT, "test", "test_definitions")
STRICT_DIR = os.path.join(DEF, "standard-strict")
LEGACY_DIR = os.path.join(DEF, "legacy")
COMP = os.path.join(ROOT, "compliance")

PLACEHOLDER_PROVIDER = "provider.example"
PLACEHOLDER_SERVICE = "test"
PLACEHOLDER_PROVIDER_NAME = "Provider Example"   # Q12
PLACEHOLDER_SERVICE_NAME = "Test"

EXPORT_TYPES = {
    "process_records": "apply",
    "apply_template": "apply",
    "process_records_sequence": "apply_sequence",
    "validate_template": "validate_template",
    "verify_signature": "verify_signature",
    "public_key": "public_key",
}

REPORT = collections.defaultdict(list)


# ---------------------------------------------------------------------------
# Reading source files (cases + their preceding comment blocks)
# ---------------------------------------------------------------------------
class SourceFile(object):
    def __init__(self, path):
        self.path = path
        self.name = os.path.basename(path)
        with open(path) as f:
            self.text = f.read()
        self.suite = yaml.safe_load(self.text)
        self.lines = self.text.split("\n")
        self._blocks()

    def _blocks(self):
        starts = [i for i, l in enumerate(self.lines) if re.match(r"^  - id:", l)]
        assert len(starts) == len(self.suite["tests"]), self.path
        self.block_start, self.comments = [], []
        for s in starts:
            j = s
            while j > 0 and (self.lines[j - 1].strip() == "" or self.lines[j - 1].lstrip().startswith("#")):
                j -= 1
            # skip leading blank lines
            while j < s and self.lines[j].strip() == "":
                j += 1
            self.block_start.append(j)
            self.comments.append([l for l in self.lines[j:s]])
        self.head_end = self.block_start[0] if starts else len(self.lines)
        section = None
        k = 0
        for i, l in enumerate(self.lines):
            m = re.match(r"^\s*#\s*(#[0-9]+\b.*)$", l)
            if m:
                section = m.group(1).strip()
            if k < len(starts) and i == starts[k]:
                SECTION.setdefault(self.suite["tests"][k]["id"], section)
                k += 1

    def write_without(self, drop_ids, out_path):
        """Write the file with the cases in *drop_ids* removed (text level)."""
        ids = [c["id"] for c in self.suite["tests"]]
        keep = [i for i, cid in enumerate(ids) if cid not in drop_ids]
        if not keep:
            if os.path.exists(out_path):
                os.remove(out_path)
            return False
        bounds = self.block_start + [len(self.lines)]
        out = self.lines[:self.head_end]
        for i in keep:
            block = self.lines[bounds[i]:bounds[i + 1]]
            while block and block[-1].strip() == "":
                block = block[:-1]
            out.extend(block + [""])
        text = "\n".join(out).rstrip("\n") + "\n"
        with open(out_path, "w") as f:
            f.write(text)
        assert [c["id"] for c in yaml.safe_load(text)["tests"]] == [ids[i] for i in keep]
        return True


SECTION = {}   # case id -> title of the "# #NN ..." section it is in


def load_sources(directory):
    return [SourceFile(p) for p in sorted(glob.glob(os.path.join(directory, "*.yaml")))]


# ---------------------------------------------------------------------------
# Proxy conversion (batch) and cross-check
# ---------------------------------------------------------------------------
class Proxy(object):
    def __init__(self, python, backend, driver):
        self.cmd = (python, backend, driver)
        self.jobs = []

    def add(self, records, domain):
        self.jobs.append({"domain": domain, "records": copy.deepcopy(records or [])})
        return len(self.jobs) - 1

    def run(self):
        d = tempfile.mkdtemp()
        i, o = os.path.join(d, "in.json"), os.path.join(d, "out.json")
        with open(i, "w") as f:
            json.dump(self.jobs, f)
        subprocess.check_call([self.cmd[0], "-I", self.cmd[2], self.cmd[1], i, o])
        with open(o) as f:
            self.results = json.load(f)


PROXY = None


def convert(records, domain):
    """Library records -> compliance records; checked against the proxy later."""
    out = cu.zone_to_compliance(records, domain)
    CHECKS.append((PROXY.add(records, domain), out, records, domain))
    return out


CHECKS = []


def check_proxy():
    PROXY.run()
    bad = 0
    for job, mine, records, domain in CHECKS:
        res = PROXY.results[job]
        if "error" in res:
            REPORT["proxy_error"].append((records, res["error"]))
            bad += 1
            continue
        for a, b, src in zip(res["ok"], mine, records):
            if a != b:
                REPORT["proxy_mismatch"].append({"src": src, "proxy": a, "harness": b})
                bad += 1
    return bad


def lossy(records, domain):
    """True if a library record list does not survive compliance -> library."""
    for r in records or []:
        back = cu.to_library(cu.to_compliance(r, domain), domain)
        if back != {k: v for k, v in r.items() if not k.startswith("_")}:
            return True
    return False


def ownership_of(records, domain):
    out = []
    for r in records or []:
        priv = {k: v for k, v in r.items() if k.startswith("_")}
        if priv:
            rr = cu.to_compliance(r, domain)
            e = {"name": rr["name"], "type": rr["type"], "rdata": rr["rdata"]}
            e.update(copy.deepcopy(priv))
            out.append(e)
    return out


# ---------------------------------------------------------------------------
# Running the library (for kind tagging, fills and legacy checks)
# ---------------------------------------------------------------------------
class _T(unittest.TestCase):
    def runTest(self):
        pass


def try_run(fn, *args):
    t = _T()
    try:
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            fn(t, *args)
        return None
    except AssertionError as e:
        return "assert: {}".format(str(e)[:300])
    except Exception as e:
        return "error: {}: {}".format(type(e).__name__, str(e)[:300])


def raw_result(binding, template, zone, domain, host, params, group_ids, track, mode,
               inputs, plain):
    try:
        new, dele, final = cu.call_library(binding, template, copy.deepcopy(zone), domain, host,
                                           params, group_ids, track, mode, inputs, plain)
        return {"ok": True, "new": new, "deleted": dele, "final": final}
    except Exception as e:
        return {"ok": False, "exc": type(e).__name__, "msg": str(e)}


def norm_zone(records, domain):
    return sorted(repr(cu.normalise_rr(rr)) + repr(rr.get("ttl"))
                  for rr in cu.zone_to_compliance(records, domain))


def exc_name(name):
    for k, v in EXCEPTION_MAP.items():
        if v.__name__ == name:
            return k
    return name


# ---------------------------------------------------------------------------
# Building compliance cases
# ---------------------------------------------------------------------------
PROJECT_SPECIFIC = {}   # (file, id) -> reason
FILLED = []             # ids whose final zone was filled from today's result
LOSSY = []              # (id, what)
KIND_DIFF = []          # (id, written-for, details)


def project_reason(st, case):
    inp = case.get("input") or {}
    cid = case["id"]
    if "ttl_policy" in inp:
        return "provider TTL policy (ttl_policy)"
    if "understood_extensions" in inp:
        return "provider's own understood_extensions"
    if cid == "d05_at_mode_unknown":
        return "API argument check: unknown mode string raises ValueError"
    if cid == "d05_at_dc2_random_id":
        return "random instance id normalisation (library ownership model)"
    if cid == "d05_at_pubkey_domain_invalid_ignore_signature":
        return "about the library flag ignore_signature (Q8)"
    if st in ("process_records", "apply_template"):
        if any("_dc" in r or "_dc2" in r for r in inp.get("zone_records") or []):
            return "stored ownership input (_dc/_dc2), not rebuilt as apply sequence"
    if st == "process_records_sequence":
        if any("_dc" in r or "_dc2" in r for r in inp.get("zone_records") or []):
            return "stored ownership input (_dc/_dc2)"
    return None


def tags_for(template, plain, zone_types):
    types = {r.get("type") for r in template.get("records") or []} | set(zone_types)
    tags = []
    if "APEXCNAME" in types:
        tags.append("apexcname")
    if types & {"REDIR301", "REDIR302"}:
        tags.append("redirect")
    if "SPFM" in types:
        tags.append("spfm")
    if any(k in plain for k in ("sig", "key", "qs", "dns")) or template.get("syncPubKeyDomain"):
        tags.append("signature")
    if template.get("multiInstance"):
        tags.append("multi-instance")
    return tags


def template_for(st, inp):
    """(compliance template, augmentation inputs) of a process_records / apply_template case."""
    inputs = {}
    if st == "process_records":
        t = collections.OrderedDict()
        t["providerId"] = inp.get("provider_id") or PLACEHOLDER_PROVIDER
        t["providerName"] = PLACEHOLDER_PROVIDER_NAME
        t["serviceId"] = inp.get("service_id") or PLACEHOLDER_SERVICE
        t["serviceName"] = PLACEHOLDER_SERVICE_NAME
        if inp.get("multi_instance"):
            t["multiInstance"] = True
        t["records"] = copy.deepcopy(inp["template_records"])
        for k in ("provider_id", "service_id"):
            if k in inp:
                inputs[k] = inp[k]
        for k in ("unique_id", "redirect_records"):
            if inp.get(k) is not None:
                inputs[k] = copy.deepcopy(inp[k])
        return dict(t), inputs, None
    ref = None
    if "template" in inp:
        t = copy.deepcopy(inp["template"])
    else:
        fn = os.path.join(TEMPLATE_DIR, "{}.{}.json".format(inp["provider_id"].lower(),
                                                           inp["service_id"].lower()))
        with open(fn) as f:
            t = json.load(f)
        # Q15 (c): the case references the vendored file with the ids as in the
        # file; other spellings (case-insensitive lookup) stay library-only.
        ref = collections.OrderedDict(providerId=t["providerId"], serviceId=t["serviceId"])
        assert os.path.exists(cu.template_file(ref)), ref
        if (inp["provider_id"], inp["service_id"]) != (t["providerId"], t["serviceId"]):
            inputs["provider_id"] = inp["provider_id"]
            inputs["service_id"] = inp["service_id"]
    for k in ("unique_id",):
        if inp.get(k) is not None:
            inputs[k] = inp[k]
    if inp.get("ignore_signature"):
        inputs["ignore_signature"] = True
    return t, inputs, ref


def backing_records(st, inp, template, final, domain):
    """Library redirect backing A/AAAA records in *final* (Q5)."""
    if not any(r.get("type") in ("REDIR301", "REDIR302") for r in template.get("records") or []):
        return []
    redir = inp.get("redirect_records") if st == "process_records" else cu.REDIR_TEMPLATE_RECORDS
    redir = redir or []
    names = {r["name"].lower() for r in final if r["type"] in ("REDIR301", "REDIR302")}
    sigs = {(r["type"], str(r.get("pointsTo")), r.get("ttl")) for r in redir}
    return [r for r in final if r["type"] in ("A", "AAAA") and r["name"].lower() in names
            and (r["type"], str(r.get("data")), r.get("ttl")) in sigs]


def remove_records(final, extra):
    out = list(final)
    for e in extra:
        out.remove(e)
    return out


def build_apply(st, case, fname, mode=STRICT, force_kind=None):
    """Compliance case + augmentation for a process_records / apply_template case."""
    inp, exp = case["input"], case.get("expect") or {}
    cid = case["id"]
    domain = inp["domain"]
    template, inputs, ref = template_for(st, inp)
    binding = st
    plain = {}
    ci = collections.OrderedDict()
    ci["domain"] = domain
    if inp.get("host") is not None:
        ci["host"] = inp["host"]
    elif "host" in inp and st == "process_records":
        raise ValueError("host null in process_records case {}".format(cid))
    for k in ("params", "group_ids", "mode", "qs", "sig", "key", "dns"):
        if k in inp:
            ci[k] = copy.deepcopy(inp[k])
            plain[k] = inp[k]
    if cid in ("template_apply_ignore_sig", "template_apply_case_insensitive"):
        ci["mode"] = "async"          # Q8
        inputs["mode"] = "sync"
    if ref:
        ci["template_ref"] = ref
        plain["template_ref"] = ref
    else:
        ci["template"] = template
    zone_src = inp.get("zone_records") or []
    ci["zone"] = convert(zone_src, domain)

    written_track = bool(inp.get("multi_aware", False))
    aug = collections.OrderedDict()
    mode_part = collections.OrderedDict()
    if inputs:
        aug["inputs"] = inputs
    if lossy(zone_src, domain):
        aug["zone_records"] = copy.deepcopy(zone_src)
        LOSSY.append((cid, "input zone"))

    plain_all = dict(plain)
    if "mode" in ci:
        plain_all["mode"] = ci["mode"]
    run_args = lambda track: (binding, template, zone_src, domain, ci.get("host"),
                              ci.get("params"), ci.get("group_ids"), track, mode,
                              inputs, plain_all)
    res_w = raw_result(*run_args(written_track))
    res_o = raw_result(*run_args(not written_track))

    ce = collections.OrderedDict()
    if "exception" in exp:
        ce["outcome"] = "error"
        mode_part["exception"] = exp["exception"]
    else:
        ce["outcome"] = "success"
        expected = exp.get("records")
        if expected is None:
            if not res_w["ok"]:
                raise ValueError("count-only case {} fails today: {}".format(cid, res_w))
            expected = res_w["final"]
            if mode == STRICT:
                FILLED.append(cid)
            filled = True
        else:
            filled = False
        extra = backing_records(st, inp, template, expected, domain)
        ce["zone"] = convert(remove_records(expected, extra), domain)
        for k in ("new_count", "delete_count"):
            if exp.get(k) is not None:
                mode_part[k] = exp[k]
        if not filled:
            mode_part["ownership"] = ownership_of(expected, domain)
        if extra:
            mode_part["extra_records"] = copy.deepcopy(extra)
        if lossy(expected, domain):
            mode_part["records"] = copy.deepcopy(expected)
            if mode == STRICT:
                LOSSY.append((cid, "expected final zone"))

    # kind
    same = (res_w["ok"] == res_o["ok"]) and (
        not res_w["ok"] or norm_zone(res_w["final"], domain) == norm_zone(res_o["final"], domain))
    if force_kind:
        kind = force_kind
    elif same:
        kind = cu.BOTH
    else:
        kind = cu.TRACKING if written_track else cu.NON_TRACKING
        KIND_DIFF.append((cid, kind, res_w.get("exc"), res_o.get("exc")))
    if kind == cu.BOTH:
        aug[cu.TRACKING if written_track else cu.NON_TRACKING] = mode_part
        other = collections.OrderedDict()
        if not res_o["ok"]:
            other["exception"] = exc_name(res_o["exc"])
        for k in ("extra_records", "records"):
            if k in mode_part:
                other[k] = cu.strip_private(mode_part[k])
        aug[cu.NON_TRACKING if written_track else cu.TRACKING] = other
    else:
        aug.update(mode_part)

    cc = collections.OrderedDict()
    cc["id"] = cid
    if "description" in case:
        cc["description"] = case["description"]
    cc["kind"] = kind
    tags = tags_for(template, plain, [r.get("type") for r in zone_src])
    if tags:
        cc["tags"] = tags
    cc["input"] = ci
    cc["expect"] = ce
    return cc, aug, binding


def build_sequence(case):
    inp = case["input"]
    cid = case["id"]
    domain = inp["domain"]
    ci = collections.OrderedDict()
    ci["domain"] = domain
    zone_src = inp.get("zone_records") or []
    ci["zone"] = convert(zone_src, domain)
    aug = collections.OrderedDict()
    if lossy(zone_src, domain):
        aug["zone_records"] = copy.deepcopy(zone_src)
        LOSSY.append((cid, "input zone"))
    tracks = {bool(s.get("multi_aware", False)) for s in inp["steps"]}
    assert len(tracks) == 1, cid
    written_track = tracks.pop()
    steps, step_augs, tags = [], [], set()
    for step in inp["steps"]:
        t, inputs, _ = template_for("process_records", step)
        cs = collections.OrderedDict()
        cs["template"] = t
        for k in ("host", "params", "group_ids"):
            if k in step:
                cs[k] = copy.deepcopy(step[k])
        se = step.get("expect") or {}
        ce = collections.OrderedDict()
        sa = collections.OrderedDict()
        if inputs:
            sa["inputs"] = inputs
        if "exception" in se:
            ce["outcome"] = "error"
            sa["exception"] = se["exception"]
            if se.get("zone_unchanged"):
                sa["zone_unchanged"] = True
        else:
            ce["outcome"] = "success"
            if "records" in se:
                ce["zone"] = convert(se["records"], domain)
                if lossy(se["records"], domain):
                    sa["records"] = copy.deepcopy(se["records"])
                    LOSSY.append((cid, "step zone"))
            if "contains" in se:
                ce["contains"] = convert(se["contains"], domain)
                if lossy(se["contains"], domain):
                    raise ValueError("lossy contains in {}".format(cid))
            if "spf_terms" in se:
                ce["spf_terms"] = {cu.owner_fqdn(n, domain): list(v)
                                   for n, v in se["spf_terms"].items()}
        if step.get("expect") is not None or ce["outcome"] != "success":
            cs["expect"] = ce
        steps.append(cs)
        step_augs.append(sa)
        tags.update(tags_for(t, {}, []))
    ci["steps"] = steps
    if any(step_augs):
        aug["steps"] = step_augs
    cc = collections.OrderedDict()
    cc["id"] = cid
    if "description" in case:
        cc["description"] = case["description"]
    cc["kind"] = cu.TRACKING if written_track else cu.NON_TRACKING
    if tags:
        cc["tags"] = sorted(tags)
    cc["input"] = ci
    return cc, aug


def sequence_kind(cc, aug):
    """both if the other mode gives the same outcome and zones (strict)."""
    written = cc["kind"] == cu.TRACKING
    def trace(track):
        zone = copy.deepcopy(aug["zone_records"]) if "zone_records" in aug else \
            cu.zone_to_library(cc["input"]["zone"], cc["input"]["domain"])
        out = []
        for step, sa in zip(cc["input"]["steps"], aug.get("steps") or [{}] * len(cc["input"]["steps"])):
            r = raw_result("process_records", cu.case_template(step), zone, cc["input"]["domain"],
                           step.get("host"), step.get("params"), step.get("group_ids"), track,
                           STRICT, sa.get("inputs"), step)
            if r["ok"]:
                zone = r["final"]
                out.append(norm_zone(zone, cc["input"]["domain"]))
            else:
                out.append(("error",))
        return out
    return cu.BOTH if trace(written) == trace(not written) else cc["kind"]


# ---------------------------------------------------------------------------
# Emitting YAML
# ---------------------------------------------------------------------------
class Flow(dict):
    pass


class Dumper(yaml.SafeDumper):
    pass


def _repr_flow(dumper, data):
    return dumper.represent_mapping("tag:yaml.org,2002:map", data.items(), flow_style=True)


def _repr_odict(dumper, data):
    return dumper.represent_mapping("tag:yaml.org,2002:map", data.items(), flow_style=False)


Dumper.add_representer(Flow, _repr_flow)
Dumper.add_representer(collections.OrderedDict, _repr_odict)


def _flowify(x):
    if isinstance(x, dict):
        vals = list(x.values())
        if x and all(not isinstance(v, (dict, list)) or
                     (isinstance(v, list) and all(not isinstance(e, (dict, list)) for e in v))
                     for v in vals):
            f = Flow()
            for k, v in x.items():
                f[k] = v
            return f
        o = collections.OrderedDict()
        for k, v in x.items():
            o[k] = _flowify(v)
        return o
    if isinstance(x, list):
        return [_flowify(e) for e in x]
    return x


def _norm(x):
    return json.loads(json.dumps(x))


def dump(obj):
    """YAML text of *obj*; falls back to escaped output if raw unicode does not round-trip."""
    for uni in (True, False):
        text = yaml.dump(_flowify(obj), Dumper=Dumper, sort_keys=False, allow_unicode=uni,
                         width=4096, default_flow_style=False)
        if _norm(yaml.safe_load(text)) == _norm(obj):
            return text
    raise ValueError("YAML round-trip failed: {!r}".format(obj)[:300])


def indent(text, prefix):
    return "\n".join(prefix + l if l else l for l in text.rstrip("\n").split("\n"))


def emit_cases(header, top, cases_with_comments):
    out = [header.rstrip("\n"), ""]
    out.append(yaml.safe_dump(dict(top), sort_keys=False, default_flow_style=False,
                              width=4096, allow_unicode=True).rstrip("\n"))
    out.append("tests:")
    for comments, case in cases_with_comments:
        out.append("")
        for c in comments:
            if c.strip().startswith("# Legacy counterpart") or \
               c.strip().startswith("# Standard-strict counterpart"):
                continue
            out.append(c)
        body = dump([case]).rstrip("\n")
        out.append(indent(body, "  "))
    return "\n".join(out) + "\n"


def emit_map(header, top, entries):
    out = [header.rstrip("\n"), ""]
    out.append(yaml.safe_dump(dict(top), sort_keys=False, default_flow_style=False,
                              width=4096, allow_unicode=True).rstrip("\n"))
    out.append("tests:")
    for cid, entry, comments in entries:
        for c in comments or []:
            out.append("  " + c.strip())
        if entry:
            out.append(indent(dump({cid: entry}).rstrip("\n"), "  "))
        else:
            out.append("  {}: {{}}".format(cid))
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------
# Legacy
# ---------------------------------------------------------------------------
LEGACY_RECORDED = []    # (id, run, summary)
LEGACY_TWIN = []        # ids whose legacy twin became an override


def runner_for(suite):
    return cu.run_sequence if suite == "apply_sequence" else cu.run_apply


def legacy_failures(suite, cc, aug, binding, ovr):
    out = {}
    for suffix, track in cu.runs(cc["kind"]):
        c, a = (cc, aug) if ovr is None else cu.apply_override(cc, aug, ovr, track)
        err = try_run(runner_for(suite), c, a, binding, LEGACY, track)
        if err:
            out[track] = err
    return out


def diff_part(strict, other):
    """Keys of *other* that differ from *strict* (None = removed)."""
    d = collections.OrderedDict()
    for k in list(other.keys()) + [k for k in strict if k not in other]:
        if k not in other:
            d[k] = None
        elif strict.get(k) != other[k]:
            d[k] = copy.deepcopy(other[k])
    return d


def diff_aug(strict, other):
    d = collections.OrderedDict()
    for k in list(other.keys()) + [k for k in strict if k not in other]:
        if k in (cu.TRACKING, cu.NON_TRACKING) and isinstance(strict.get(k), dict) \
                and isinstance(other.get(k), dict):
            sub = diff_part(strict[k], other[k])
            if sub:
                d[k] = sub
        elif k not in other:
            d[k] = None
        elif strict.get(k) != other[k]:
            d[k] = copy.deepcopy(other[k])
    return d


def twin_override(st, strict_cc, strict_aug, twin_case, fname, reason):
    tcc, taug, _ = build_apply(st, twin_case, fname, mode=LEGACY, force_kind=strict_cc["kind"])
    ovr = collections.OrderedDict()
    ovr["reason"] = reason
    di = diff_part(strict_cc["input"], tcc["input"])
    de = diff_part(strict_cc["expect"], tcc["expect"])
    da = diff_aug(strict_aug, taug)
    if di:
        ovr["input"] = di
    if de:
        ovr["expect"] = de
    if da:
        ovr["augmentation"] = da
    return ovr


def record_legacy_apply(st, cc, aug, binding, track):
    """Override section describing today's legacy result of one run."""
    inp = cc["input"]
    domain = inp["domain"]
    a = cu.effective_aug(aug, track)
    zone = copy.deepcopy(a["zone_records"]) if "zone_records" in a else \
        cu.zone_to_library(inp.get("zone"), domain)
    plain = {k: inp[k] for k in ("mode", "qs", "sig", "key", "dns", "template_ref") if k in inp}
    r = raw_result(binding, cu.case_template(inp), zone, domain, inp.get("host"), inp.get("params"),
                   inp.get("group_ids"), track, LEGACY, a.get("inputs"), plain)
    exp, ag = collections.OrderedDict(), collections.OrderedDict()
    if not r["ok"]:
        exp["outcome"] = "error"
        exp["zone"] = None
        ag["exception"] = exc_name(r["exc"])
        for k in ("new_count", "delete_count", "ownership", "extra_records", "records"):
            if k in a:
                ag[k] = None
        return exp, ag, "error {}".format(r["exc"])
    final = r["final"]
    srcinp = {"redirect_records": (a.get("inputs") or {}).get("redirect_records")}
    extra = backing_records(binding, srcinp, cu.case_template(inp), final, domain)
    exp["outcome"] = "success"
    exp["zone"] = cu.zone_to_compliance(remove_records(final, extra), domain)
    if "exception" in a:
        ag["exception"] = None
    if "new_count" in a:
        ag["new_count"] = len(r["new"])
    if "delete_count" in a:
        ag["delete_count"] = len(r["deleted"])
    if "ownership" in a:
        ag["ownership"] = ownership_of(final, domain)
    if extra or "extra_records" in a:
        ag["extra_records"] = extra or None
    if lossy(final, domain) and "ownership" in a:
        ag["records"] = copy.deepcopy(final)
    elif "records" in a:
        ag["records"] = None
    return exp, ag, "success"


def compact(part_exp, part_aug, cc, aug, track):
    """Drop entries equal to the strict values."""
    a = cu.effective_aug(aug, track)
    e = collections.OrderedDict((k, v) for k, v in part_exp.items()
                                if not (v is None and k not in cc["expect"]) and cc["expect"].get(k) != v)
    g = collections.OrderedDict((k, v) for k, v in part_aug.items()
                                if not (v is None and k not in a) and a.get(k) != v)
    return e, g


def record_legacy_sequence(cc, aug, track):
    inp = cc["input"]
    domain = inp["domain"]
    a = cu.effective_aug(aug, track)
    zone = copy.deepcopy(a["zone_records"]) if "zone_records" in a else \
        cu.zone_to_library(inp.get("zone"), domain)
    steps = copy.deepcopy(inp["steps"])
    saugs = copy.deepcopy(a.get("steps") or [{} for _ in steps])
    for step, sa in zip(steps, saugs):
        r = raw_result(sa.get("binding", "process_records"), cu.case_template(step), zone, domain,
                       step.get("host"), step.get("params"), step.get("group_ids"), track,
                       LEGACY, sa.get("inputs"), step)
        e = step.get("expect")
        if not r["ok"]:
            step["expect"] = {"outcome": "error"}
            sa["exception"] = exc_name(r["exc"])
            for k in ("new_count", "delete_count", "ownership", "records", "extra_records"):
                sa.pop(k, None)
            continue
        zone = r["final"]
        comp = cu.zone_to_compliance(zone, domain)
        if e and e.get("outcome") == "error":
            step["expect"] = {"outcome": "success", "zone": comp}
            sa.pop("exception", None)
            sa.pop("zone_unchanged", None)
            continue
        if not e:
            continue
        extra = []
        if "extra_records" in sa:
            extra = backing_records(sa.get("binding", "process_records"),
                                    {"redirect_records": (sa.get("inputs") or {}).get("redirect_records")},
                                    cu.case_template(step), zone, domain)
            sa["extra_records"] = extra
            comp = cu.zone_to_compliance(remove_records(zone, extra), domain)
        if "zone" in e:
            e["zone"] = comp
            if lossy(zone, domain):
                if "ownership" not in sa:
                    raise ValueError("lossy legacy step zone {}".format(cc["id"]))
                sa["records"] = copy.deepcopy(zone)
            else:
                sa.pop("records", None)
        if "spf_terms" in e:
            e["spf_terms"] = {n: (None if cu.spf_terms(comp, n) is None else sorted(cu.spf_terms(comp, n)))
                              for n in e["spf_terms"]}
        if "contains" in e:
            missing = [rr for rr in e["contains"] if cu.compare_zones(comp, [rr])[0]]
            if missing:
                raise ValueError("legacy contains differs {}".format(cc["id"]))
        if "new_count" in sa:
            sa["new_count"] = len(r["new"])
        if "delete_count" in sa:
            sa["delete_count"] = len(r["deleted"])
        if "ownership" in sa:
            sa["ownership"] = ownership_of(zone, domain)
    part_in = {"steps": steps}
    part_aug = {"steps": saugs} if any(saugs) else {}
    return part_in, part_aug


# ---------------------------------------------------------------------------
# Q3: rebuilding stored ownership as earlier apply steps
# ---------------------------------------------------------------------------
REBUILT = []        # (file, id, number of rebuilt steps)
NOT_REBUILT = {}    # id -> reason


def _inst_key(e):
    return (e.get("id"), e.get("providerId"), e.get("serviceId"), e.get("host"))


def _rel(name, host):
    if not host:
        return name
    if name.lower() == host.lower():
        return "@"
    if name.lower().endswith("." + host.lower()):
        return name[:-len(host) - 1]
    raise ValueError("record {} not below host {}".format(name, host))


def _template_record(rec, entry, host):
    t = rec["type"]
    rel = _rel(rec["name"], host)
    if entry.get(cu_spf_key()) is not None:
        out = {"type": "SPFM", "host": rel, "spfRules": " ".join(entry[cu_spf_key()])}
    elif t in ("A", "AAAA", "CNAME", "NS", "APEXCNAME"):
        out = {"type": t, "host": rel, "pointsTo": rec["data"]}
    elif t == "MX":
        out = {"type": t, "host": rel, "pointsTo": rec["data"], "priority": rec["priority"]}
    elif t == "SRV":
        out = {"type": t, "name": rel, "target": rec["data"], "service": rec["service"],
               "protocol": "_" + rec["protocol"], "priority": rec["priority"],
               "weight": rec["weight"], "port": rec["port"]}
    elif t in ("REDIR301", "REDIR302"):
        out = {"type": t, "host": rel, "target": rec["data"]}
    else:
        out = {"type": t, "host": rel, "data": rec["data"]}
    if "ttl" in rec and out["type"] != "SPFM":
        out["ttl"] = rec["ttl"]
    if entry.get("essential") is not None and out["type"] != "SPFM":
        out["essential"] = entry["essential"]
    if entry.get("groupId") is not None:
        out["groupId"] = entry["groupId"]
    return out


def cu_spf_key():
    from domainconnectzone.DomainConnectImpl import DC2_SPF_TERMS_KEY
    return DC2_SPF_TERMS_KEY


def cu_pre_key():
    from domainconnectzone.DomainConnectImpl import DC2_PRE_EXISTING_KEY
    return DC2_PRE_EXISTING_KEY


def rebuild_steps(zone, domain, final_multi_instance, final_pid_sid):
    """
    Earlier apply steps (process_records, multi-aware) that produce the stored
    zone *zone* from a zone without ownership.  Returns (initial zone, steps)
    or raises ValueError.
    """
    import itertools
    if any("_dc" in r for r in zone):
        raise ValueError("legacy _dc input (migration)")
    order, edges = [], set()
    for r in zone:
        prev = None
        for e in r.get("_dc2") or []:
            if e.get(cu_pre_key()):
                continue
            k = _inst_key(e)
            if k[0] is None:
                raise ValueError("instance without id")
            if k not in order:
                order.append(k)
            if prev is not None:
                edges.add((prev, k))
            prev = k
    initial = []
    for r in zone:
        dc2 = r.get("_dc2") or []
        if not dc2 or dc2[0].get(cu_pre_key()):
            rec = {k: v for k, v in r.items() if not k.startswith("_")}
            if dc2 and dc2[0].get(cu_spf_key()) is not None:
                rec["data"] = " ".join(["v=spf1"] + list(dc2[0][cu_spf_key()]))
            initial.append(rec)
    pidsid = collections.Counter((k[1], k[2]) for k in order)
    def steps_for(perm):
        steps = []
        for k in perm:
            recs, groups = [], set()
            for r in zone:
                for e in r.get("_dc2") or []:
                    if not e.get(cu_pre_key()) and _inst_key(e) == k:
                        recs.append(_template_record(r, e, k[3] or ""))
                        if e.get("groupId") is not None:
                            groups.add(e["groupId"])
            t = collections.OrderedDict()
            t["providerId"] = k[1]
            t["providerName"] = PLACEHOLDER_PROVIDER_NAME
            t["serviceId"] = k[2]
            t["serviceName"] = PLACEHOLDER_SERVICE_NAME
            if pidsid[(k[1], k[2])] > 1 or (final_multi_instance and (k[1], k[2]) == final_pid_sid):
                t["multiInstance"] = True
            t["records"] = recs
            step = collections.OrderedDict(template=dict(t), host=k[3] or "")
            if groups:
                step["group_ids"] = sorted(groups)
            steps.append((step, {"inputs": {"provider_id": k[1], "service_id": k[2],
                                            "unique_id": k[0]}}))
        return steps
    perms = [order] if len(order) > 5 else itertools.permutations(order)
    for perm in perms:
        if any(order_index(perm, b) < order_index(perm, a) for a, b in edges):
            continue
        steps = steps_for(perm)
        z = copy.deepcopy(initial)
        ok = True
        for step, sa in steps:
            r = raw_result("process_records", step["template"], z, domain, step["host"], {},
                           step.get("group_ids"), True, STRICT, sa["inputs"], {})
            if not r["ok"]:
                ok = False
                break
            z = r["final"]
        if ok and cu.sorted_records(z) == cu.sorted_records(copy.deepcopy(zone)):
            return initial, steps
    raise ValueError("steps do not reproduce the stored zone")


def split_sequence_aug(aug):
    """Mode-specific step augmentation of a rebuilt (tracking) case of kind both."""
    steps = aug.pop("steps")
    other = []
    for sa in steps:
        o = collections.OrderedDict()
        for k in ("binding", "inputs", "exception"):
            if k in sa:
                o[k] = copy.deepcopy(sa[k])
        for k in ("extra_records", "records"):
            if k in sa:
                o[k] = cu.strip_private(sa[k])
        other.append(o)
    aug[cu.TRACKING] = {"steps": steps}
    aug[cu.NON_TRACKING] = {"steps": other}


def order_index(perm, k):
    return list(perm).index(k)


def build_rebuilt(st, case, fname):
    inp = case["input"]
    domain = inp["domain"]
    final_template, _, _ = template_for(st, inp)
    pid_sid = (final_template["providerId"], final_template["serviceId"])
    initial, steps = rebuild_steps(inp.get("zone_records") or [], domain,
                                   bool(final_template.get("multiInstance")), pid_sid)
    cc1, aug1, _ = build_apply(st, case, fname, force_kind=cu.TRACKING)
    final = collections.OrderedDict()
    for k in ("template", "template_ref"):
        if k in cc1["input"]:
            final[k] = cc1["input"][k]
    for k in ("host", "params", "group_ids", "mode", "qs", "sig", "key", "dns"):
        if k in cc1["input"]:
            final[k] = cc1["input"][k]
    final["expect"] = cc1["expect"]
    fa = collections.OrderedDict(binding=st)
    for k, v in aug1.items():
        if k == "zone_records":
            raise ValueError("lossy stored zone")
        fa[k] = v
    ci = collections.OrderedDict()
    ci["domain"] = domain
    ci["zone"] = convert(initial, domain)
    if lossy(initial, domain):
        raise ValueError("lossy initial zone")
    ci["steps"] = [s for s, _ in steps] + [final]
    aug = collections.OrderedDict(steps=[sa for _, sa in steps] + [fa])
    cc = collections.OrderedDict()
    cc["id"] = case["id"]
    if "description" in case:
        cc["description"] = case["description"]
    cc["kind"] = cu.TRACKING
    tags = set(cc1.get("tags") or [])
    for s, _ in steps:
        tags.update(tags_for(s["template"], {}, []))
    if tags:
        cc["tags"] = sorted(tags)
    cc["input"] = ci
    REBUILT.append((fname, case["id"], len(steps)))
    return cc, aug


def rebuilt_twin_override(st, cc, aug, twin_case, fname, reason):
    """Legacy override of a rebuilt case from its legacy twin (final step only)."""
    tcc, taug, _ = build_apply(st, twin_case, fname, mode=LEGACY, force_kind=cu.TRACKING)
    steps = copy.deepcopy(cc["input"]["steps"])
    eff = cu.effective_aug(aug, True)
    saugs = copy.deepcopy(eff["steps"])
    for k in ("template", "template_ref", "host", "params", "group_ids"):
        if k in tcc["input"]:
            steps[-1][k] = tcc["input"][k]
    steps[-1]["expect"] = tcc["expect"]
    fa = collections.OrderedDict(binding=st)
    fa.update((k, v) for k, v in taug.items() if k != "zone_records")
    saugs[-1] = fa
    ovr = collections.OrderedDict(reason=reason)
    part = collections.OrderedDict()
    if steps != cc["input"]["steps"]:
        part["input"] = {"steps": steps}
    if saugs != eff["steps"]:
        part["augmentation"] = {"steps": saugs}
    if cc["kind"] == cu.BOTH:
        if part:
            ovr[cu.TRACKING] = part
    else:
        ovr.update(part)
    return ovr


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
COMP_HEADER = """# Domain Connect compliance suite ({suite_type}).
# Implementation-agnostic: see ../README.md for the format, the comparison
# rules and how to run it.  Extracted from DomainConnectApplyZone
# test/test_definitions/standard-strict/{source} (issue #121)."""

AUG_HEADER = """# Strict augmentation (issue #121) of ../../../compliance/{comp}.
# One entry per compliance case id; only what the compliance case cannot say
# (exception class, counts, ownership, library-only inputs, ...).
# Format: compliance/README.md, section "This library's harness"."""

OVR_HEADER = """# Legacy overrides (compliance_mode "legacy", issue #121) of
# ../../../compliance/{comp}.
# One entry per compliance case whose augmentation has skip_legacy: true; it
# overrides only the fields that differ from the strict case.
# Format: compliance/README.md, section "This library's harness"."""


class Out(object):
    """One compliance file with its augmentation (and legacy override) file."""
    def __init__(self, suite, fname, st, description, binding, aug_stem):
        self.suite, self.fname, self.st = suite, fname, st
        self.description = description
        self.binding = binding
        self.comp_rel = "{}/{}".format(suite, fname)
        self.aug_stem = aug_stem
        self.cases = []      # (comments, cc, aug)
        self.overrides = []  # (id, ovr)


def recorded_reason(comments, cid):
    """Reason of a legacy entry recorded at extraction, from the strict case's draft-05 note."""
    notes = []
    for l in comments:
        m = re.match(r"\s*#\s*draft-05 \((#[0-9, #]+)\):\s*(.*)", l)
        if m:
            notes.append("Under draft-05 ({}) instead: {}".format(m.group(1), m.group(2)))
    if not notes and SECTION.get(cid):
        notes.append("Strict section: {}".format(SECTION[cid]))
    text = "Legacy behaviour (today's result, recorded at extraction, #121)."
    return " ".join([text] + notes)


def twin_reason(tf, ti):
    lines = [l.strip().lstrip("#").strip() for l in tf.comments[ti]
             if l.strip().startswith("#") and "counterpart" not in l and "---" not in l]
    return " ".join(l for l in lines if l)


def main():
    global PROXY
    if len(sys.argv) < 4:
        print(__doc__)
        sys.exit(2)
    PROXY = Proxy(*sys.argv[1:4])
    write = "--write" in sys.argv

    strict = load_sources(STRICT_DIR)
    legacy = {f.name: f for f in load_sources(LEGACY_DIR)}
    twins = {}
    for f in legacy.values():
        for i, c in enumerate(f.suite["tests"]):
            twins[c["id"]] = (f, i)

    outs = []
    removed_strict = collections.defaultdict(set)
    removed_legacy = collections.defaultdict(set)
    for src in strict:
        st = src.suite["suite_type"]
        if st not in EXPORT_TYPES:
            continue
        suite = EXPORT_TYPES[st]
        stem = src.name[:-len(".yaml")]
        binding = {"apply": st, "apply_sequence": "process_records"}.get(suite)
        out = Out(suite, src.name, st, src.suite.get("description", ""), binding, stem)
        seq = Out("apply_sequence", src.name, st, src.suite.get("description", "") +
                  " (stored ownership rebuilt as earlier apply steps)", "process_records",
                  stem + ".sequence")
        for i, case in enumerate(src.suite["tests"]):
            reason = project_reason(st, case)
            if reason and reason.startswith("stored ownership input") and suite == "apply":
                try:
                    cc, aug = build_rebuilt(st, case, src.name)
                    cc["kind"] = sequence_kind(cc, aug)
                    if cc["kind"] == cu.BOTH:
                        split_sequence_aug(aug)
                    seq.cases.append((src.comments[i], cc, aug))
                    removed_strict[src.name].add(case["id"])
                    continue
                except ValueError as e:
                    NOT_REBUILT[case["id"]] = str(e)
                    reason = "{}: {}".format(reason, e)
            if reason:
                PROJECT_SPECIFIC[(src.name, case["id"])] = reason
                continue
            if suite == "apply":
                cc, aug, _ = build_apply(st, case, src.name)
            elif suite == "apply_sequence":
                cc, aug = build_sequence(case)
                cc["kind"] = sequence_kind(cc, aug)
            else:
                cc = copy.deepcopy(case)
                aug = collections.OrderedDict()
            out.cases.append((src.comments[i], cc, aug))
            removed_strict[src.name].add(case["id"])
        for o in (out, seq):
            if o.cases:
                outs.append(o)

    bad = check_proxy()
    print("proxy cross-check mismatches:", bad)

    # legacy
    for o in outs:
        if o.suite not in ("apply", "apply_sequence"):
            continue
        for comments, cc, aug in o.cases:
            cid = cc["id"]
            ovr = None
            if cid in twins:
                tf, ti = twins[cid]
                if o.suite == "apply":
                    ovr = twin_override(o.st, cc, aug, tf.suite["tests"][ti], o.fname, twin_reason(tf, ti))
                elif o.aug_stem.endswith(".sequence"):
                    ovr = rebuilt_twin_override(o.st, cc, aug, tf.suite["tests"][ti], o.fname,
                                                twin_reason(tf, ti))
                else:
                    raise ValueError("sequence twin {}".format(cid))
                LEGACY_TWIN.append(cid)
                removed_legacy[tf.name].add(cid)
            fails = legacy_failures(o.suite, cc, aug, o.binding, ovr)
            if fails:
                if ovr is None:
                    ovr = collections.OrderedDict()
                    ovr["reason"] = recorded_reason(comments, cid)
                for track, err in fails.items():
                    c, a = (cc, aug) if not ovr else cu.apply_override(cc, aug, ovr, track)
                    if o.suite == "apply":
                        e, g, summ = record_legacy_apply(o.binding, c, a, o.binding, track)
                        e, g = compact(e, g, c, a, track)
                        part = collections.OrderedDict()
                        if e:
                            part["expect"] = e
                        if g:
                            part["augmentation"] = g
                    else:
                        pi, pa = record_legacy_sequence(c, a, track)
                        part = collections.OrderedDict(input=pi)
                        if pa:
                            part["augmentation"] = pa
                        summ = "sequence"
                    sect = cu.TRACKING if track else cu.NON_TRACKING
                    if cc["kind"] == cu.BOTH:
                        ovr[sect] = part
                    else:
                        for k, v in part.items():
                            if k in ovr and isinstance(ovr[k], dict):
                                ovr[k].update(v)
                            else:
                                ovr[k] = v
                    LEGACY_RECORDED.append((cid, sect if cc["kind"] == cu.BOTH else "",
                                            cid in twins, summ, err))
                t, n = ovr.get(cu.TRACKING), ovr.get(cu.NON_TRACKING)
                if t is not None and t == n:
                    del ovr[cu.TRACKING], ovr[cu.NON_TRACKING]
                    for k, v in t.items():
                        if k in ovr and isinstance(ovr[k], dict):
                            ovr[k].update(v)
                        else:
                            ovr[k] = v
                still = legacy_failures(o.suite, cc, aug, o.binding, ovr)
                if still:
                    REPORT["legacy_still_failing"].append((cid, still))
            if ovr is not None:
                aug["skip_legacy"] = True
                o.overrides.append((cid, ovr))

    # strict self-check
    for o in outs:
        if o.suite not in ("apply", "apply_sequence"):
            continue
        for comments, cc, aug in o.cases:
            for suffix, track in cu.runs(cc["kind"]):
                err = try_run(runner_for(o.suite), cc, aug, o.binding, STRICT, track)
                if err:
                    REPORT["strict_failing"].append((cc["id"], suffix, err))

    print("project-specific:", len(PROJECT_SPECIFIC))
    print("exported:", sum(len(o.cases) for o in outs))
    print("kinds:", collections.Counter(cc.get("kind") for o in outs for _, cc, _ in o.cases))
    print("rebuilt:", len(REBUILT), "not rebuilt:", len(NOT_REBUILT))
    print("filled:", FILLED)
    print("lossy:", sorted(set(LOSSY)))
    print("legacy twins -> overrides:", len(LEGACY_TWIN))
    print("legacy recorded:", len(LEGACY_RECORDED))
    for k, v in REPORT.items():
        print("REPORT", k, len(v))
        for x in v[:15]:
            print("   ", str(x)[:500])
    with open(os.path.join(ROOT, ".plan", "issue-121-extraction-report.json"), "w") as f:
        json.dump({
            "project_specific": [[a, b, r] for (a, b), r in sorted(PROJECT_SPECIFIC.items())],
            "rebuilt": REBUILT,
            "not_rebuilt": NOT_REBUILT,
            "filled": FILLED,
            "lossy": sorted(set(LOSSY)),
            "kind_not_both": KIND_DIFF,
            "legacy_twins": LEGACY_TWIN,
            "legacy_recorded": LEGACY_RECORDED,
            "report": {k: [repr(x) for x in v] for k, v in REPORT.items()},
        }, f, indent=1, default=str)

    if not write:
        return
    for o in outs:
        os.makedirs(os.path.join(COMP, o.suite), exist_ok=True)
        top = collections.OrderedDict(version="1.0", suite_type=o.suite, description=o.description)
        with open(os.path.join(COMP, o.suite, o.fname), "w") as f:
            f.write(emit_cases(COMP_HEADER.format(suite_type=o.suite, source=o.fname), top,
                               [(c, cc) for c, cc, _ in o.cases]))
        atop = collections.OrderedDict(version="1.0", suite_type="augmentation",
                                       compliance=o.comp_rel)
        if o.binding:
            atop["binding"] = o.binding
        with open(os.path.join(STRICT_DIR, o.aug_stem + ".augmentation.yaml"), "w") as f:
            f.write(emit_map(AUG_HEADER.format(comp=o.comp_rel), atop,
                             [(cc["id"], aug, None) for _, cc, aug in o.cases]))
        if o.overrides:
            otop = collections.OrderedDict(version="1.0", suite_type="legacy_override",
                                           compliance=o.comp_rel)
            with open(os.path.join(LEGACY_DIR, o.aug_stem + ".override.yaml"), "w") as f:
                f.write(emit_map(OVR_HEADER.format(comp=o.comp_rel), otop,
                                 [(cid, ov, None) for cid, ov in o.overrides]))
    for src in strict:
        if removed_strict.get(src.name):
            src.write_without(removed_strict[src.name], src.path)
    for fname, ids in removed_legacy.items():
        legacy[fname].write_without(ids, legacy[fname].path)


if __name__ == "__main__":
    main()
