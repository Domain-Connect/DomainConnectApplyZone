domainconnectzone package
=========================

.. py:module:: domainconnectzone

The ``domainconnectzone`` package applies Domain Connect templates
(draft-ietf-dconn-domainconnect-05) to a DNS zone. See ``README.adoc`` for
the full description, including ``compliance_mode``.

.. important::

   Since 5.0.0 the default ``compliance_mode`` is ``"standard-strict"``
   (draft-05 behaviour). Callers that need the 4.x behaviour must pass
   ``compliance_mode="legacy"``.

Classes
------------------------------------------

.. autoclass:: domainconnectzone.DomainConnect
   :members:
   :undoc-members:
   :show-inheritance:

.. autoclass:: domainconnectzone.DomainConnectTemplates
   :members:
   :undoc-members:
   :show-inheritance:

Functions
------------------------------------------
.. autofunction:: domainconnectzone.process_records
.. autofunction:: domainconnectzone.resolve_variables
.. autofunction:: domainconnectzone.DomainConnectImpl.get_records_variables

Exceptions
------------------------------------------

.. autoexception:: domainconnectzone.InvalidTemplate
   :show-inheritance:
.. autoexception:: domainconnectzone.HostRequired
   :show-inheritance:
.. autoexception:: domainconnectzone.InvalidSignature
   :show-inheritance:
.. autoexception:: domainconnectzone.MissingParameter
   :show-inheritance:
.. autoexception:: domainconnectzone.InvalidData
   :show-inheritance:
.. autoexception:: domainconnectzone.InvalidGroupId
   :show-inheritance:

Utility functions
-------------------------------

Signature utility functions
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. autofunction:: domainconnectzone.verify_sig
.. autofunction:: domainconnectzone.generate_sig
.. autofunction:: domainconnectzone.get_publickey

Query string utility functions
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
.. autofunction:: domainconnectzone.qs2dict
.. autofunction:: domainconnectzone.qsfilter

Template and argument checks (``domainconnectzone.checks``)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. automodule:: domainconnectzone.checks
   :members: check_compliance_mode, check_apply_mode, check_template_spec_version,
             check_sync_block, check_sync_pub_key_domain, check_sync_redirect_domain,
             check_template_crit, check_record_crit, check_understood_extensions,
             check_ttl_policy, check_domain_and_host,
             COMPLIANCE_STANDARD_STRICT, COMPLIANCE_LEGACY, COMPLIANCE_MODES,
             DEFAULT_COMPLIANCE_MODE, APPLY_MODE_SYNC, APPLY_MODE_ASYNC, APPLY_MODES,
             SUPPORTED_TEMPLATE_SPEC_VERSIONS

SPF helpers (``domainconnectzone.spfutil``)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. automodule:: domainconnectzone.spfutil
   :members: is_spf_record, parse_spf_term, spf_term_key, parse_spf_rules,
             parse_spf_record, merge_spf_terms, build_spf_record, SPFM_DEFAULT_TTL
