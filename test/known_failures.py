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
    # #63 crit (D8)
    "d05_at_crit_record_inactive": 63,
    "d05_at_crit_record_unknown_present": 63,
    "d05_at_crit_template_declared_extension": 63,
    "d05_at_crit_template_undeclared_extension": 63,
    "d05_at_crit_template_unknown_present": 63,
    "d05_at_crit_template_unknown_unprefixed_present": 63,
    "d05_crit_record_declared_extension": 63,
    "d05_crit_record_inactive_rejects_template": 63,
    "d05_crit_record_other_extension_declared": 63,
    "d05_crit_record_unknown_present_a": 63,
    "d05_crit_record_unknown_present_aaaa": 63,
    "d05_crit_record_unknown_present_apexcname": 63,
    "d05_crit_record_unknown_present_caa": 63,
    "d05_crit_record_unknown_present_cname": 63,
    "d05_crit_record_unknown_present_mx": 63,
    "d05_crit_record_unknown_present_ns": 63,
    "d05_crit_record_unknown_present_srv": 63,
    "d05_crit_record_unknown_present_txt": 63,
    "d05_crit_record_unknown_unprefixed_present": 63,

    # #64 templateSpecVersion
    "d05_at_template_spec_version_2": 64,

    # #65 syncBlock / apply mode (D1)
    # d05_at_sig_mode_sync_valid and d05_at_sig_mode_async_valid also need the
    # fix of #88 (fragment data starting with "n").
    "d05_at_mode_unknown": 65,
    "d05_at_no_syncblock_mode_async": 65,
    "d05_at_sig_mode_async_invalid": 65,
    "d05_at_sig_mode_async_missing": 65,
    "d05_at_sig_mode_async_only_key": 65,
    "d05_at_sig_mode_async_only_sig": 65,
    "d05_at_sig_mode_async_valid": 65,
    "d05_at_sig_mode_sync_missing": 65,
    "d05_at_sig_mode_sync_valid": 65,
    "d05_at_syncblock_false_mode_async": 65,
    "d05_at_syncblock_false_mode_sync": 65,
    "d05_at_syncblock_mode_async": 65,
    "d05_at_syncblock_mode_default": 65,
    "d05_at_syncblock_mode_sync": 65,

    # #66 groupId matching no record
    "d05_at_group_no_match_raises": 66,
    "d05_group_no_grouped_records_raises": 66,
    "d05_group_no_match_raises": 66,
    "d05_seq_group_no_match_zone_unchanged": 66,
    "group_apply_none_matching": 66,
    "redir301_with_groupid_filtered_out": 66,

    # #67 multi-aware re-apply with groupId (builds on #87)
    "d05_multi_group_entry_has_groupid": 67,
    "d05_multi_group_reapply_keeps_other_groups": 67,

    # #68 re-substitution of parameter values
    "d05_resubst_builtin_domain": 68,
    "d05_resubst_custom_data": 68,
    "d05_resubst_host_a": 68,
    "d05_resubst_host_aaaa": 68,
    "d05_resubst_host_caa": 68,
    "d05_resubst_host_cname": 68,
    "d05_resubst_host_mx": 68,
    "d05_resubst_host_ns": 68,
    "d05_resubst_host_srv": 68,
    "d05_resubst_host_txt": 68,
    "d05_resubst_pointsto_apexcname": 68,
    "d05_resubst_pointsto_cname": 68,
    "d05_resubst_pointsto_mx": 68,
    "d05_resubst_pointsto_ns": 68,
    "d05_resubst_spfrules": 68,
    "d05_resubst_srv_target": 68,
    "d05_resubst_txt_data": 68,

    # #69 variable grammar, %% escape (D2)
    "d05_pct_escape_custom_data": 69,
    "d05_pct_escape_in_host_a": 69,
    "d05_pct_escape_in_host_aaaa": 69,
    "d05_pct_escape_in_host_caa": 69,
    "d05_pct_escape_in_host_cname": 69,
    "d05_pct_escape_in_host_mx": 69,
    "d05_pct_escape_in_host_ns": 69,
    "d05_pct_escape_in_host_srv": 69,
    "d05_pct_escape_in_host_txt": 69,
    "d05_pct_escape_in_pointsto_apexcname": 69,
    "d05_pct_escape_in_pointsto_cname": 69,
    "d05_pct_escape_in_pointsto_mx": 69,
    "d05_pct_escape_in_pointsto_ns": 69,
    "d05_pct_escape_in_srv_target": 69,
    "d05_pct_escape_spfrules": 69,
    "d05_pct_escape_then_variable": 69,
    "d05_pct_escape_txt_spf_macro": 69,
    "d05_pct_escape_txt_uri": 69,
    "d05_pct_invalid_variable_name_rejected": 69,
    "d05_vars_escaped_percent_is_not_a_variable": 69,

    # #70 SRV protocol / service
    "d05_srv_protocol_dccp": 70,
    "d05_srv_protocol_sctp": 70,
    "d05_srv_protocol_tls_rejected": 70,
    "d05_srv_protocol_without_underscore_rejected": 70,
    "d05_srv_service_hostname_rejected": 70,
    "d05_srv_service_multi_label_rejected": 70,
    "d05_srv_service_without_underscore_rejected": 70,
    "srv_add": 70,
    "srv_protocol_and_service_variables": 70,
    "srv_underscore_service_and_protocol_on_apex": 70,

    # #71 SRV target "."
    "d05_srv_target_dot": 71,

    # #72 numeric fields, TTL policy (D3)
    "d05_at_ttl_invalid": 72,
    "d05_at_ttl_policy_range": 72,
    "d05_at_ttl_policy_raster": 72,
    "d05_mx_priority_65536": 72,
    "d05_mx_priority_negative": 72,
    "d05_mx_priority_variable_65536": 72,
    "d05_mx_priority_variable_non_numeric": 72,
    "d05_srv_port_65536": 72,
    "d05_srv_port_negative": 72,
    "d05_srv_port_variable_99999": 72,
    "d05_srv_port_variable_non_numeric": 72,
    "d05_srv_priority_65536": 72,
    "d05_srv_priority_negative": 72,
    "d05_srv_priority_variable_99999": 72,
    "d05_srv_priority_variable_non_numeric": 72,
    "d05_srv_weight_65536": 72,
    "d05_srv_weight_negative": 72,
    "d05_srv_weight_variable_99999": 72,
    "d05_srv_weight_variable_non_numeric": 72,
    "d05_ttl_negative_a": 72,
    "d05_ttl_negative_aaaa": 72,
    "d05_ttl_negative_apexcname": 72,
    "d05_ttl_negative_caa": 72,
    "d05_ttl_negative_cname": 72,
    "d05_ttl_negative_mx": 72,
    "d05_ttl_negative_ns": 72,
    "d05_ttl_negative_srv": 72,
    "d05_ttl_negative_txt": 72,
    "d05_ttl_policy_invalid_still_rejected": 72,
    "d05_ttl_policy_range_inside": 72,
    "d05_ttl_policy_range_max": 72,
    "d05_ttl_policy_range_min_a": 72,
    "d05_ttl_policy_range_min_aaaa": 72,
    "d05_ttl_policy_range_min_apexcname": 72,
    "d05_ttl_policy_range_min_caa": 72,
    "d05_ttl_policy_range_min_cname": 72,
    "d05_ttl_policy_range_min_mx": 72,
    "d05_ttl_policy_range_min_ns": 72,
    "d05_ttl_policy_range_min_srv": 72,
    "d05_ttl_policy_range_min_txt": 72,
    "d05_ttl_policy_raster_nearest_higher": 72,
    "d05_ttl_policy_raster_nearest_lower": 72,
    "d05_ttl_policy_raster_tie_lower": 72,
    "d05_ttl_policy_variable": 72,
    "d05_ttl_variable_negative_a": 72,
    "d05_ttl_variable_negative_aaaa": 72,
    "d05_ttl_variable_negative_apexcname": 72,
    "d05_ttl_variable_negative_caa": 72,
    "d05_ttl_variable_negative_cname": 72,
    "d05_ttl_variable_negative_mx": 72,
    "d05_ttl_variable_negative_ns": 72,
    "d05_ttl_variable_negative_srv": 72,
    "d05_ttl_variable_negative_txt": 72,
    "d05_ttl_variable_non_numeric_a": 72,
    "d05_ttl_variable_non_numeric_aaaa": 72,
    "d05_ttl_variable_non_numeric_apexcname": 72,
    "d05_ttl_variable_non_numeric_caa": 72,
    "d05_ttl_variable_non_numeric_cname": 72,
    "d05_ttl_variable_non_numeric_mx": 72,
    "d05_ttl_variable_non_numeric_ns": 72,
    "d05_ttl_variable_non_numeric_srv": 72,
    "d05_ttl_variable_non_numeric_txt": 72,

    # #73 CNAME exclusivity
    "d05_cname_over_existing_caa": 73,
    "d05_cname_over_existing_srv": 73,
    "d05_existing_cname_under_caa": 73,
    "d05_existing_cname_under_spfm": 73,
    "d05_existing_cname_under_srv": 73,

    # #74 RRset TTL (D4; builds on #72, #75)
    "custom_caa_no_conflict_delete": 74,
    "d05_rrset_ttl_beats_policy": 74,
    "d05_rrset_ttl_custom": 74,
    "d05_rrset_ttl_existing_differ_lowest": 74,
    "d05_rrset_ttl_multi_instance": 74,
    "d05_rrset_ttl_new_rrset_lowest_a": 74,
    "d05_rrset_ttl_new_rrset_lowest_aaaa": 74,
    "d05_rrset_ttl_new_rrset_lowest_caa": 74,
    "d05_rrset_ttl_new_rrset_lowest_mx": 74,
    "d05_rrset_ttl_new_rrset_lowest_ns": 74,
    "d05_rrset_ttl_new_rrset_lowest_srv": 74,
    "d05_rrset_ttl_new_rrset_lowest_txt": 74,
    "d05_rrset_ttl_txt_none_mode": 74,
    "d05_rrset_ttl_txt_prefix_mode": 74,
    "duplicate_dont_skip_txt_case_diff": 74,
    "multi_reapply_txt_with_multi_instance": 74,
    "txt_matching_mode_none": 74,
    "txt_matching_mode_prefix": 74,

    # #75 identical records (builds on #87)
    "d05_identical_different_ttl_a": 75,
    "d05_identical_different_ttl_aaaa": 75,
    "d05_identical_different_ttl_cname": 75,
    "d05_identical_different_ttl_mx": 75,
    "d05_identical_different_ttl_ns": 75,
    "d05_identical_different_ttl_srv": 75,
    "d05_identical_legacy_dc_shared": 75,
    "d05_identical_shared_multi_aware_a": 75,
    "d05_identical_shared_multi_aware_aaaa": 75,
    "d05_identical_shared_multi_aware_apexcname": 75,
    "d05_identical_shared_multi_aware_caa": 75,
    "d05_identical_shared_multi_aware_cname": 75,
    "d05_identical_shared_multi_aware_mx": 75,
    "d05_identical_shared_multi_aware_ns": 75,
    "d05_identical_shared_multi_aware_srv": 75,
    "d05_identical_shared_multi_aware_txt": 75,
    "d05_seq_shared_record_remove_one_owner": 75,
    "d05_seq_unowned_record_survives": 75,
    "duplicate_skip_a": 75,
    "duplicate_skip_aaaa": 75,
    "duplicate_skip_cname": 75,
    "duplicate_skip_mx": 75,
    "duplicate_skip_ns": 75,
    "duplicate_skip_srv_case_diff": 75,
    "duplicate_skip_srv": 75,

    # #76 SPFM re-apply
    "d05_seq_spfm_reapply_changed_rules": 76,
    "d05_seq_spfm_reapply_same_rules": 76,

    # #77 SPF provenance (builds on #87)
    "d05_seq_spfm_pre_existing_rules_kept": 77,
    "d05_seq_spfm_remove_drops_only_own_rules": 77,
    "d05_seq_spfm_replace_drops_only_own_rules": 77,
    "d05_seq_spfm_second_template_keeps_first": 77,

    # #78 spfRules validation and merge
    # d05_spfm_macro_merge and d05_spfrules_invalid_6 also need the %% escape (#69).
    "d05_spfm_existing_invalid_term_raises": 78,
    "d05_spfm_existing_redirect_raises": 78,
    "d05_spfm_macro_merge": 78,
    "d05_spfm_term_not_substring": 78,
    "d05_spfm_uppercase_version_recognised": 78,
    "d05_spfrules_invalid_1": 78,
    "d05_spfrules_invalid_2": 78,
    "d05_spfrules_invalid_3": 78,
    "d05_spfrules_invalid_4": 78,
    "d05_spfrules_invalid_5": 78,
    "d05_spfrules_invalid_6": 78,

    # #79 IDN U-labels (D6)
    "d05_idn_alabel_conflicts_with_ulabel": 79,
    "d05_idn_cname_ulabel_owner_vs_alabel": 79,
    "d05_idn_ulabel_conflicts_with_alabel": 79,
    "d05_idn_ulabel_domain": 79,
    "d05_idn_ulabel_host_a": 79,
    "d05_idn_ulabel_host_aaaa": 79,
    "d05_idn_ulabel_host_apexcname": 79,
    "d05_idn_ulabel_host_caa": 79,
    "d05_idn_ulabel_host_cname": 79,
    "d05_idn_ulabel_host_mx": 79,
    "d05_idn_ulabel_host_ns": 79,
    "d05_idn_ulabel_host_param": 79,
    "d05_idn_ulabel_host_srv": 79,
    "d05_idn_ulabel_host_txt": 79,
    "d05_idn_ulabel_identical_to_alabel": 79,
    "d05_idn_ulabel_pointsto_cname": 79,
    "d05_idn_ulabel_pointsto_mx": 79,
    "d05_idn_ulabel_pointsto_ns": 79,
    "d05_idn_ulabel_srv_target": 79,

    # #80 syncPubKeyDomain / syncRedirectDomain
    "d05_vt_pubkey_domain_alabel_tld": 80,
    "d05_vt_pubkey_domain_underscore_label": 80,
    "d05_vt_redirect_domain_ulabel": 80,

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
    "d05_vt_variable_name_not_in_grammar": 81,
    "d05_vt_variable_name_reserved_redirect_uri": 81,
    "d05_vt_variable_name_reserved_state": 81,
    "d05_vt_version_leading_zero": 81,

    # #82 variables per group
    "d05_vars_group_includes_ungrouped": 82,
    "d05_vars_group_list": 82,

    # #83 public key / signature (D7)
    # d05_pubkey_each_fragment_split_over_strings, d05_sig_percent_encoded,
    # d05_sig_form_decoded and d05_sig_key_record_split_over_strings also need
    # the fix of #88 (fragment data starting with "n").
    # d05_sig_key_with_dot_rejected passes today only because of #88; the #88
    # PR registers it here unless #83 is already fixed.
    "d05_pubkey_duplicate_index": 83,
    "d05_pubkey_each_fragment_split_over_strings": 83,
    "d05_pubkey_fragment_split_over_strings": 83,
    "d05_pubkey_malformed_index": 83,
    "d05_sig_form_decoded": 83,
    "d05_sig_key_record_split_over_strings": 83,
    "d05_sig_malformed_key_record": 83,
    "d05_sig_percent_encoded": 83,

    # #84 query-string decoding (D7)
    "d05_qs_filter_equals_in_filtered_value": 84,
    "d05_qs_filter_equals_in_value": 84,
    "d05_qs_parse_equals_in_value": 84,
    "d05_qs_parse_filtered_equals_in_value": 84,
    "d05_qs_parse_name_decoded": 84,
    "d05_qs_parse_percent_decoded": 84,
    "d05_qs_parse_percent_space": 84,
    "d05_qs_parse_utf8": 84,

    # #87 _dc2 ownership list (D5)
    "d05_at_dc2_random_id": 87,
    "d05_dc2_cascade_only_essential_always": 87,
    "d05_dc2_conflict_removes_only_that_instance": 87,
    "d05_dc2_conflict_removes_only_that_instance_legacy_dc": 87,
    "d05_dc2_legacy_dc_output": 87,
    "d05_dc2_output": 87,
    "d05_dc2_reapply_keeps_record_shared_with_other_instance": 87,
    "d05_dc2_remove_one_owner_keeps_shared_record": 87,
    "multi_different_template_cascade_delete": 87,
    "multi_essential_blocks_delete": 87,
    "multi_reapply_same_template": 87,
    "multi_reapply_txt_without_multi_instance": 87,
    "template_multi_aware_reapply": 87,
    "template_multi_instance_add_no_conflict": 87,
    "template_multi_simple": 87,
    "template_multi_simple_no_id": 87,

    # #88 public key fragment data starting with "n" (the test key's second
    # fragment starts with "n")
    "d05_at_sig_default_mode_valid": 88,
    "d05_pubkey_fragment_data_starting_with_n": 88,
    "d05_pubkey_fragments_out_of_order": 88,
    "d05_pubkey_full_spec": 88,
    "d05_pubkey_two_fragments": 88,
    "d05_sig_valid": 88,
}
