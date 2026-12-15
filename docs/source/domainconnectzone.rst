domainconnectzone package
=========================

.. py:module:: domainconnectzone

The ``domainconnectzone`` package applies Domain Connect templates
(draft-ietf-dconn-domainconnect-05) to a DNS zone. See ``README.adoc`` for
the full description.

.. important::

   Since 5.0.0 there are two APIs and no mode switch. The v2 API
   (:class:`~domainconnectzone.DomainConnectV2`,
   :func:`~domainconnectzone.process_records_v2`,
   :func:`~domainconnectzone.DomainConnectImpl.get_records_variables_v2`,
   ``DomainConnectTemplates.get_variable_names_v2``) follows draft-05 and
   returns an :class:`~domainconnectzone.ApplyResult`. The 4.x API
   (:class:`~domainconnectzone.DomainConnect`,
   :func:`~domainconnectzone.process_records`,
   :func:`~domainconnectzone.DomainConnectImpl.get_records_variables`,
   ``DomainConnectTemplates.get_variable_names``) keeps the pre-draft-05
   (legacy) behaviour and is deprecated: it emits a ``DeprecationWarning``.

Classes
------------------------------------------

.. autoclass:: domainconnectzone.DomainConnectV2
   :members:
   :inherited-members:
   :undoc-members:

.. autoclass:: domainconnectzone.ApplyResult

.. autoclass:: domainconnectzone.DomainConnect
   :members:
   :inherited-members:
   :undoc-members:

   .. deprecated:: 5.0.0
      Use :class:`DomainConnectV2` (draft-05).

.. autoclass:: domainconnectzone.DomainConnectTemplates
   :members:
   :undoc-members:
   :show-inheritance:

Functions
------------------------------------------
.. autofunction:: domainconnectzone.process_records_v2
.. autofunction:: domainconnectzone.DomainConnectImpl.get_records_variables_v2
.. autofunction:: domainconnectzone.resolve_variables
.. autofunction:: domainconnectzone.DomainConnectImpl.is_active_record
.. autofunction:: domainconnectzone.DomainConnectImpl.get_active_records

Deprecated functions (legacy, pre-draft-05)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. autofunction:: domainconnectzone.process_records

   .. deprecated:: 5.0.0
      Use :func:`process_records_v2` (draft-05).

.. autofunction:: domainconnectzone.DomainConnectImpl.get_records_variables

   .. deprecated:: 5.0.0
      Use :func:`get_records_variables_v2` (draft-05).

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
   :members: check_apply_mode, check_template_spec_version,
             check_sync_block, check_sync_pub_key_domain, check_sync_redirect_domain,
             check_template_crit, check_record_crit, check_understood_extensions,
             check_ttl_policy, check_domain_and_host,
             APPLY_MODE_SYNC, APPLY_MODE_ASYNC, APPLY_MODES,
             SUPPORTED_TEMPLATE_SPEC_VERSIONS

SPF helpers (``domainconnectzone.spfutil``)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. automodule:: domainconnectzone.spfutil
   :members: is_spf_record, parse_spf_term, spf_term_key, parse_spf_rules,
             parse_spf_record, merge_spf_terms, build_spf_record, SPFM_DEFAULT_TTL
