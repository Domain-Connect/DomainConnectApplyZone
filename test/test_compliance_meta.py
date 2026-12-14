# coding=utf-8
"""
Meta tests of the compliance suite (compliance/, issue #121) and its
augmentation and legacy override files.

- Every compliance file validates against compliance/schema.
- Compliance case ids are unique.
- Every compliance case has exactly one augmentation entry, and every
  augmentation entry belongs to a compliance case (no orphans).
- skip_legacy: true <=> a legacy override entry exists.
- Every template_ref names a vendored file in compliance/templates/.
"""
import collections
import os
import unittest

import jsonschema

try:
    from .compliance_utils import (
        AUG_INPUT_KEYS, AUG_KEYS, COMPLIANCE_DIR, OVR_KEYS, augmentation_files,
        compliance_files, override_files, schema, template_file)
    from .harness_utils import check_keys
except ImportError:
    from compliance_utils import (  # type: ignore[no-redef]
        AUG_INPUT_KEYS, AUG_KEYS, COMPLIANCE_DIR, OVR_KEYS, augmentation_files,
        compliance_files, override_files, schema, template_file)
    from harness_utils import check_keys  # type: ignore[no-redef]


def _compliance_ids():
    ids = {}
    for rel, suite in compliance_files():
        for case in suite.get("tests") or []:
            ids.setdefault((rel, case["id"]), 0)
            ids[(rel, case["id"])] += 1
    return ids


class ComplianceMetaTests(unittest.TestCase):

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
        """A template_ref names a vendored file whose ids are exactly those of the ref."""
        import json
        refs = []
        for rel, suite in compliance_files():
            for case in suite.get("tests") or []:
                inp = case.get("input") or {}
                for part in [inp] + list(inp.get("steps") or []):
                    if "template_ref" in part:
                        refs.append((case["id"], part["template_ref"]))
        self.assertTrue(refs)
        for cid, ref in refs:
            path = template_file(ref)
            self.assertTrue(os.path.exists(path), "{}: no file {}".format(cid, path))
            with open(path) as f:
                t = json.load(f)
            self.assertEqual((t["providerId"], t["serviceId"]),
                             (ref["providerId"], ref["serviceId"]), cid)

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


if __name__ == "__main__":
    unittest.main()
