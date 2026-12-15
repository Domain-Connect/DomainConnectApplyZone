"""
Issue #130 (user decision): compliance sequences declare their templates at
case level (input.templates); a step names its template with template_ref.
Mechanical, text-level conversion of compliance/apply_sequence/*.yaml (steps
with an inline `template:` block), checked by re-parsing: every step resolves
to the same template as before.

Run from the repository root:  python .plan/issue-130-case-templates.py
"""
import glob
import json
import os

import yaml

VENDORED = {tuple(os.path.basename(p)[:-5].rsplit(".", 1)) for p in glob.glob("compliance/templates/*.json")}
VENDORED = {(p.lower(), s.lower()) for p, s in VENDORED}


def resolve(case, step):
    if "template" in step:
        return step["template"]
    ref = step["template_ref"]
    for t in case["input"].get("templates") or []:
        if (t["providerId"], t["serviceId"]) == (ref["providerId"], ref["serviceId"]):
            return t
    return json.load(open("compliance/templates/{}.{}.json".format(ref["providerId"], ref["serviceId"])))


def convert(text):
    lines = text.split("\n")
    out, i = [], 0
    case_start = None
    while i < len(lines):
        line = lines[i]
        if line.startswith("  - id: "):
            case_start = len(out)
        if line == "      steps:":
            # collect the steps of this case
            j = i + 1
            steps_out, templates, order = [], {}, []
            while j < len(lines) and (lines[j].startswith("      ") or lines[j] == "" and
                                      j + 1 < len(lines) and lines[j + 1].startswith("       ")):
                if lines[j] == "      - template:":
                    k = j + 1
                    body = []
                    while k < len(lines) and lines[k].startswith("          "):
                        body.append(lines[k][10:])
                        k += 1
                    t = yaml.safe_load("\n".join(body))
                    key = (t["providerId"].lower(), t["serviceId"].lower())
                    if key in VENDORED:
                        raise ValueError("inline template with vendored ids {}".format(key))
                    if key in templates:
                        if templates[key][0] != t:
                            raise ValueError("template {} redefined".format(key))
                    else:
                        templates[key] = (t, body)
                        order.append(key)
                    steps_out.append("      - template_ref: {{providerId: {}, serviceId: {}}}".format(
                        t["providerId"], t["serviceId"]))
                    j = k
                else:
                    steps_out.append(lines[j])
                    j += 1
            if order:
                out.append("      templates:")
                for key in order:
                    body = templates[key][1]
                    out.append("      - " + body[0])
                    out.extend(("        " + b) if b else b for b in body[1:])
            out.append(line)
            out.extend(steps_out)
            i = j
            continue
        out.append(line)
        i += 1
    return "\n".join(out)


for path in sorted(glob.glob("compliance/apply_sequence/*.yaml")):
    old_text = open(path).read()
    new_text = convert(old_text)
    old, new = yaml.safe_load(old_text), yaml.safe_load(new_text)
    assert [c["id"] for c in old["tests"]] == [c["id"] for c in new["tests"]]
    for co, cn in zip(old["tests"], new["tests"]):
        so, sn = co["input"]["steps"], cn["input"]["steps"]
        assert len(so) == len(sn)
        for a, b in zip(so, sn):
            assert resolve(co, a) == resolve(cn, b), (co["id"])
            assert {k: v for k, v in a.items() if k not in ("template", "template_ref")} == \
                {k: v for k, v in b.items() if k not in ("template", "template_ref")}, co["id"]
            assert "template" not in b
        rest = lambda c: {k: v for k, v in c.items() if k != "input"}
        assert rest(co) == rest(cn)
        assert {k: v for k, v in co["input"].items() if k != "steps"} == \
            {k: v for k, v in cn["input"].items() if k not in ("steps", "templates")}
    open(path, "w").write(new_text)
    print(path, "ok")
