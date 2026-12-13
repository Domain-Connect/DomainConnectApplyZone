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
under compliance_mode "legacy" (issue #90) and must always pass.
"""

KNOWN_FAILURES = {

    # #73 CNAME exclusivity
    "d05_cname_over_existing_caa": 73,
    "d05_cname_over_existing_srv": 73,
    "d05_existing_cname_under_caa": 73,
    "d05_existing_cname_under_spfm": 73,
    "d05_existing_cname_under_srv": 73,


    # #81 validate_template syntax rules
    "d05_vt_at_in_a_points_to": 81,
    "d05_vt_at_in_ns_points_to": 81,
    "d05_vt_at_not_alone_in_host": 81,
    "d05_vt_description_too_long": 81,
    "d05_vt_essential_invalid": 81,
    "d05_vt_group_id_not_dc_id": 81,
    "d05_vt_logo_url_not_https": 81,
    "d05_vt_provider_id_too_long": 81,
    "d05_vt_provider_name_empty": 81,
    "d05_vt_record_crit_empty": 81,
    "d05_vt_record_crit_variable": 81,
    "d05_vt_record_field_name_not_in_grammar": 81,
    "d05_vt_required_field_missing_a_points_to": 81,
    "d05_vt_required_field_missing_txt_data": 81,
    "d05_vt_service_name_too_long": 81,
    "d05_vt_template_crit_empty": 81,
    "d05_vt_template_spec_version_zero": 81,
    "d05_vt_txt_conflict_matching_mode_invalid": 81,
    "d05_vt_txt_prefix_mode_without_prefix": 81,
    "d05_vt_type_class_n": 81,
    "d05_vt_type_trailing_dash": 81,
    "d05_vt_variable_description_too_long": 81,
    "d05_vt_variable_name_reserved_redirect_uri": 81,
    "d05_vt_variable_name_reserved_state": 81,
    "d05_vt_version_leading_zero": 81,
}
