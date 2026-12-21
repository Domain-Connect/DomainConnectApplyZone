# coding=utf-8
"""
Known failures of the YAML compliance suites against
draft-ietf-dconn-domainconnect-05 (see issue #85 and the plan in #86).

Maps a YAML test case id to the GitHub issue whose implementation makes it
pass.  All YAML harnesses wrap the listed cases in unittest.expectedFailure.
An expected failure that starts passing is reported as an unexpected success
and fails the run, so every implementation PR must remove its own entries.

The map lives on the Python side so the YAML files stay language-agnostic.
The conformance plan is complete when this map is empty.

Plain unittest tests use @unittest.expectedFailure with a "# draft-05 #NN"
comment instead.

Known failures apply to the standard-strict set (test_definitions/standard-strict/)
only.  The legacy set (test_definitions/legacy/) describes today's behaviour
with the deprecated legacy API (issues #90, #130) and must always pass.
"""

KNOWN_FAILURES = {
}
