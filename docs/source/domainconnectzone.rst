domainconnectzone package
=========================

.. py:module:: domainconnectzone

The ``domainconnectzone`` package applies Domain Connect templates
(draft-ietf-dconn-domainconnect-05) to a DNS zone. See ``README.adoc`` for
the full description.

.. important::

   5.0.0 adds a new API for draft-05 in the module
   :mod:`domainconnectzone.v2`, under the same names as before:
   :class:`~domainconnectzone.v2.DomainConnect`,
   :func:`~domainconnectzone.v2.process_records`,
   :func:`~domainconnectzone.v2.get_records_variables`,
   :class:`~domainconnectzone.v2.DomainConnectTemplates` (draft-05
   ``get_variable_names``) and :class:`~domainconnectzone.v2.ApplyResult`.
   Its ``apply_template`` and ``verify_sig`` take the received query string
   (``query_string``, with ``sig`` and ``key``). The existing API of the
   package (:class:`domainconnectzone.DomainConnect`,
   :func:`domainconnectzone.process_records`,
   :func:`domainconnectzone.DomainConnectImpl.get_records_variables`,
   ``domainconnectzone.DomainConnectTemplates.get_variable_names``) keeps its
   pre-draft-05 (legacy) behaviour and the 4.7.2 signatures, and is
   deprecated: it emits a ``DeprecationWarning``. Some changes of 5.0.0
   apply to both APIs; see ``CHANGELOG.md``. Step by step instructions
   are in "Migrating from 4.7.2 to 5.0.0" in ``README.adoc``.

Usage::

   from domainconnectzone.v2 import DomainConnect, process_records, \
       get_records_variables, DomainConnectTemplates

Draft-05 API (``domainconnectzone.v2``)
------------------------------------------

.. py:module:: domainconnectzone.v2

.. autoclass:: domainconnectzone.v2.DomainConnect
   :members:
   :inherited-members:
   :undoc-members:

.. autoclass:: domainconnectzone.v2.ApplyResult

.. autoclass:: domainconnectzone.v2.EditResult
   :show-inheritance:

.. autoclass:: domainconnectzone.v2.DomainConnectTemplates
   :members: get_variable_names
   :show-inheritance:

   The other methods are those of
   :class:`domainconnectzone.DomainConnectTemplates`.

.. autofunction:: domainconnectzone.v2.process_records
.. autofunction:: domainconnectzone.v2.get_records_variables
.. autofunction:: domainconnectzone.v2.remove_template
.. autofunction:: domainconnectzone.v2.remove_template_instance
.. autofunction:: domainconnectzone.v2.edit_records

Package classes and functions
------------------------------------------

.. py:currentmodule:: domainconnectzone

.. autoclass:: domainconnectzone.DomainConnectTemplates
   :members:
   :undoc-members:
   :show-inheritance:

.. autofunction:: domainconnectzone.resolve_variables
.. autofunction:: domainconnectzone.DomainConnectImpl.is_active_record
.. autofunction:: domainconnectzone.DomainConnectImpl.get_active_records

Deprecated API (legacy, pre-draft-05)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. autoclass:: domainconnectzone.DomainConnect
   :members:
   :inherited-members:
   :undoc-members:

   .. deprecated:: 5.0.0
      Use :class:`domainconnectzone.v2.DomainConnect` (draft-05).

.. autofunction:: domainconnectzone.process_records

   .. deprecated:: 5.0.0
      Use :func:`domainconnectzone.v2.process_records` (draft-05).

.. autofunction:: domainconnectzone.DomainConnectImpl.get_records_variables

   .. deprecated:: 5.0.0
      Use :func:`domainconnectzone.v2.get_records_variables` (draft-05).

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

TXT data (``domainconnectzone.txtutil``)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. automodule:: domainconnectzone.txtutil
   :members: parse_txt_data

SPF helpers (``domainconnectzone.spfutil``)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. automodule:: domainconnectzone.spfutil
   :members: is_spf_record, parse_spf_term, spf_term_key, parse_spf_rules,
             parse_spf_record, merge_spf_terms, build_spf_record, SPFM_DEFAULT_TTL
