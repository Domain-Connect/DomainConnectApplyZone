# coding=utf-8
"""
Meta tests of the compliance suite (compliance/, issue #121) and its
augmentation and legacy override files.

- Every compliance file validates against compliance/schema.
- Every unquoted value has the same type in YAML 1.1 (PyYAML) and in the
  YAML 1.2 core schema, so the suite reads the same in every language (#155).
- Compliance case ids are unique.
- Every compliance case has exactly one augmentation entry, and every
  augmentation entry belongs to a compliance case (no orphans).
- skip_legacy: true <=> a legacy override entry exists.
- Every template_ref resolves: in a sequence step to a template of the
  case's input.templates, else (and in an apply case) to a vendored file in
  compliance/templates/.
- Case-level templates of a sequence (#130): each template id (providerId +
  serviceId, case-insensitive) at most once per case and never the ids of a
  vendored file.  With the schema (a step cannot define a template) a
  template keeps one definition within a case.
- Self test of the library harness: in an apply case (single step) the
  expectations contains and spf_terms are evaluated, in every run
  (tracking/non-tracking, standard-strict/legacy, both bindings); a wrong
  expectation fails, and a case without expect must succeed.
"""
import collections
import copy
import os
import re
import unittest

import jsonschema
import yaml

try:
    from .compliance_utils import (
        AUG_INPUT_KEYS, AUG_KEYS, COMPLIANCE_DIR, OVR_KEYS, augmentation_files,
        case_template_of, compliance_files, override_files, run_apply, schema, template_file)
    from .harness_utils import LEGACY, STRICT, check_keys
except ImportError:
    from compliance_utils import (  # type: ignore[no-redef]
        AUG_INPUT_KEYS, AUG_KEYS, COMPLIANCE_DIR, OVR_KEYS, augmentation_files,
        case_template_of, compliance_files, override_files, run_apply, schema, template_file)
    from harness_utils import LEGACY, STRICT, check_keys  # type: ignore[no-redef]


def _compliance_ids():
    ids = {}
    for rel, suite in compliance_files():
        for case in suite.get("tests") or []:
            ids.setdefault((rel, case["id"]), 0)
            ids[(rel, case["id"])] += 1
    return ids


# Plain (unquoted) scalars of the YAML 1.2 core schema (YAML 1.2.2, 10.3.2)
_YAML12_CORE = (
    ("int", re.compile(r"[-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+")),
    ("float", re.compile(r"[-+]?(\.[0-9]+|[0-9]+(\.[0-9]*)?)([eE][-+]?[0-9]+)?"
                         r"|[-+]?\.(inf|Inf|INF)|\.(nan|NaN|NAN)")),
    ("bool", re.compile(r"true|True|TRUE|false|False|FALSE")),
    ("null", re.compile(r"null|Null|NULL|~|")),
)


def _yaml12_type(text):
    return next((name for name, rx in _YAML12_CORE if rx.fullmatch(text)), "str")


def _scalars(node):
    if isinstance(node, yaml.ScalarNode):
        yield node
    elif isinstance(node, yaml.SequenceNode):
        for item in node.value:
            yield from _scalars(item)
    elif isinstance(node, yaml.MappingNode):
        for key, value in node.value:
            yield from _scalars(key)
            yield from _scalars(value)


class ComplianceMetaTests(unittest.TestCase):

    def test_same_types_in_yaml_1_1_and_1_2(self):
        for rel, _suite in compliance_files():
            with open(os.path.join(COMPLIANCE_DIR, rel), encoding="utf-8") as f:
                root = yaml.compose(f, Loader=yaml.SafeLoader)
            differ = ["line {}: {}".format(n.start_mark.line + 1, n.value)
                      for n in _scalars(root)
                      if n.style is None and n.tag.rpartition(":")[2] != _yaml12_type(n.value)]
            self.assertFalse(differ, "{}: quote these values".format(rel))

    def test_schema(self):
        validator = jsonschema.Draft202012Validator(schema())
        files = list(compliance_files())
        self.assertTrue(files)
        for rel, suite in files:
            errors = sorted(validator.iter_errors(suite), key=lambda e: list(e.path))
            self.assertFalse(errors, "{}: {}".format(
                rel, "; ".join("{}: {}".format(list(e.path), e.message) for e in errors[:5])))

    def test_suite_type_matches_folder(self):
        for rel, suite in compliance_files():
            self.assertEqual(rel.split(os.sep)[0], suite["suite_type"], rel)

    def test_template_refs(self):
        """A template_ref names a case-level template (sequence step) or a
        vendored file whose ids are exactly those of the ref."""
        import json
        refs = []
        for rel, suite in compliance_files():
            for case in suite.get("tests") or []:
                inp = case.get("input") or {}
                for part in [inp] + list(inp.get("steps") or []):
                    if "template_ref" in part and \
                            case_template_of(inp.get("templates"), part["template_ref"]) is None:
                        refs.append((case["id"], part["template_ref"]))
        self.assertTrue(refs)
        for cid, ref in refs:
            path = template_file(ref)
            self.assertTrue(os.path.exists(path), "{}: no file {}".format(cid, path))
            with open(path) as f:
                t = json.load(f)
            self.assertEqual((t["providerId"], t["serviceId"]),
                             (ref["providerId"], ref["serviceId"]), cid)

    def test_case_templates(self):
        """A sequence's case-level templates: unique ids per case, no ids of
        a vendored file (ids compared case-insensitively)."""
        import glob
        vendored = set()
        for path in glob.glob(os.path.join(COMPLIANCE_DIR, "templates", "*.json")):
            prov, serv = os.path.basename(path)[:-len(".json")].rsplit(".", 1)
            vendored.add((prov.lower(), serv.lower()))
        self.assertTrue(vendored)
        seen_any = False
        for rel, suite in compliance_files("apply_sequence"):
            for case in suite.get("tests") or []:
                keys = [(t["providerId"].lower(), t["serviceId"].lower())
                        for t in case["input"].get("templates") or []]
                seen_any = seen_any or bool(keys)
                dup = [k for k, n in collections.Counter(keys).items() if n > 1]
                self.assertEqual(dup, [], "{}: template defined twice".format(case["id"]))
                clash = sorted(set(keys) & vendored)
                self.assertEqual(clash, [], "{}: ids of a vendored template".format(case["id"]))
                for step in case["input"]["steps"]:
                    self.assertNotIn("template", step, case["id"])
        self.assertTrue(seen_any)
        # legacy overrides that replace the steps follow the same format
        for path, suite in override_files().items():
            for cid, entry in (suite.get("tests") or {}).items():
                entry = entry or {}
                for part in [entry] + [entry.get(k) or {} for k in ("tracking", "non-tracking")]:
                    for step in (part.get("input") or {}).get("steps") or []:
                        self.assertNotIn("template", step, "{} in {}".format(cid, path))

    def test_ids_unique(self):
        count = collections.Counter(cid for (_, cid) in _compliance_ids())
        self.assertEqual([cid for cid, n in count.items() if n > 1], [])
        self.assertEqual([k for k, n in _compliance_ids().items() if n > 1], [])

    def test_augmentation_for_every_case(self):
        ids = set(_compliance_ids())
        augs = collections.Counter()
        for path, suite in augmentation_files().items():
            self.assertTrue(os.path.exists(os.path.join(COMPLIANCE_DIR, suite["compliance"])),
                            "{}: no compliance file {}".format(path, suite["compliance"]))
            for cid in suite.get("tests") or {}:
                augs[(suite["compliance"], cid)] += 1
        self.assertEqual(sorted(ids - set(augs)), [], "compliance cases without augmentation")
        self.assertEqual(sorted(set(augs) - ids), [], "orphaned augmentation entries")
        self.assertEqual([k for k, n in augs.items() if n > 1], [], "duplicate augmentation entries")

    def test_file_layout(self):
        # #130 round 4: one augmentation file per compliance file, named
        # <dir>.<base>.augmentation.yaml after compliance/<dir>/<base>.yaml;
        # legacy override files likewise (<dir>.<base>.override.yaml), at
        # most one per compliance file.
        def expected(rel, kind):
            d, base = rel.split("/")
            return "{}.{}.{}.yaml".format(d, base[:-len(".yaml")], kind)
        comp = {rel for rel, _ in compliance_files()}
        aug = collections.Counter()
        for path, suite in augmentation_files().items():
            self.assertEqual(os.path.basename(path),
                             expected(suite["compliance"], "augmentation"), path)
            aug[suite["compliance"]] += 1
        self.assertEqual(sorted(comp - set(aug)), [], "compliance files without augmentation file")
        self.assertEqual([r for r, n in aug.items() if n > 1], [])
        for path, suite in override_files().items():
            self.assertEqual(os.path.basename(path),
                             expected(suite["compliance"], "override"), path)

    def test_augmentation_keys(self):
        for path, suite in augmentation_files().items():
            for cid, entry in (suite.get("tests") or {}).items():
                entry = entry or {}
                check_keys(entry, AUG_KEYS, "{} in {}".format(cid, path))
                parts = [entry] + [entry[k] for k in ("tracking", "non-tracking") if entry.get(k)]
                for part in parts:
                    check_keys(part.get("inputs") or {}, AUG_INPUT_KEYS, "inputs of {}".format(cid))
                    for sa in part.get("steps") or []:
                        check_keys((sa or {}).get("inputs") or {}, AUG_INPUT_KEYS,
                                   "step inputs of {}".format(cid))

    def test_skip_legacy_iff_legacy_entry(self):
        skip = set()
        for path, suite in augmentation_files().items():
            for cid, entry in (suite.get("tests") or {}).items():
                if (entry or {}).get("skip_legacy"):
                    skip.add((suite["compliance"], cid))
        ovr = set()
        for path, suite in override_files().items():
            for cid, entry in (suite.get("tests") or {}).items():
                check_keys(entry or {}, OVR_KEYS, "{} in {}".format(cid, path))
                self.assertTrue((entry or {}).get("reason"), "{}: override without reason".format(cid))
                ovr.add((suite["compliance"], cid))
        self.assertEqual(sorted(skip - ovr), [], "skip_legacy without legacy entry")
        self.assertEqual(sorted(ovr - skip), [], "legacy entry without skip_legacy")


# An apply case (single step) that creates an SPF record and an A record.
_SELF_CASE = {
    "id": "self_test_spfm_apply",
    "description": "Self test: SPFM and A record in one apply",
    "kind": "both",
    "input": {
        "domain": "example.com",
        "zone": [{"name": "www.example.com.", "type": "A", "ttl": 300, "rdata": "192.0.2.9"}],
        "template": {
            "providerId": "p.example", "providerName": "Provider Example",
            "serviceId": "s", "serviceName": "Test",
            "records": [
                {"type": "SPFM", "host": "@", "spfRules": "include:a.example"},
                {"type": "A", "host": "@", "pointsTo": "192.0.2.1", "ttl": 300},
            ],
        },
    },
    "expect": {
        "outcome": "success",
        "contains": [{"name": "example.com.", "type": "A", "ttl": 300, "rdata": "192.0.2.1"}],
        "spf_terms": {"example.com.": ["include:a.example", "~all"]},
    },
}

_SELF_RUNS = [(binding, mode, track)
              for binding in ("process_records", "apply_template")
              for mode in (STRICT, LEGACY)
              for track in (True, False)]


class ComplianceHarnessSelfTests(unittest.TestCase):
    """
    The library harness evaluates contains and spf_terms of an apply case
    (test/compliance_utils.py, _check_success, called by run_apply), exactly
    as for sequence steps.
    """

    def _run(self, case):
        for binding, mode, track in _SELF_RUNS:
            with self.subTest(binding=binding, mode=mode, track=track):
                run_apply(self, case, {}, binding, mode, track)

    def _assert_fails(self, case, exc=AssertionError):
        for binding, mode, track in _SELF_RUNS:
            with self.subTest(binding=binding, mode=mode, track=track):
                with self.assertRaises(exc):
                    run_apply(self, case, {}, binding, mode, track)

    def _suite(self, case):
        return {"version": "1.0", "suite_type": "apply", "description": "self test",
                "tests": [case]}

    def test_case_is_valid(self):
        validator = jsonschema.Draft202012Validator(schema())
        for case in (_SELF_CASE, {k: v for k, v in _SELF_CASE.items() if k != "expect"}):
            errors = list(validator.iter_errors(self._suite(case)))
            self.assertFalse(errors, [e.message for e in errors])

    def test_correct_expectation_passes(self):
        self._run(_SELF_CASE)

    def test_no_expect_means_success(self):
        case = {k: v for k, v in _SELF_CASE.items() if k != "expect"}
        self._run(case)

    def test_wrong_spf_terms_fails(self):
        for terms in (["include:b.example", "~all"], ["include:a.example", "-all"], None):
            case = copy.deepcopy(_SELF_CASE)
            case["expect"]["spf_terms"] = {"example.com.": terms}
            self._assert_fails(case)

    def test_wrong_contains_fails(self):
        case = copy.deepcopy(_SELF_CASE)
        case["expect"]["contains"] = [
            {"name": "example.com.", "type": "A", "ttl": 300, "rdata": "192.0.2.2"}]
        self._assert_fails(case)

    def test_no_expect_fails_on_error(self):
        case = copy.deepcopy(_SELF_CASE)
        del case["expect"]
        case["input"]["template"]["records"][1]["pointsTo"] = "not-an-ip"
        # The library's error is not caught: the test fails.
        self._assert_fails(case, Exception)


if __name__ == "__main__":
    unittest.main()
