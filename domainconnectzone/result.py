"""
The result of a draft-05 apply (issue #130): domainconnectzone.v2.DomainConnect.apply_template
and domainconnectzone.v2.process_records return an ApplyResult; the removal and
edit operations of issues #142 and #143 return an EditResult.
"""
import dataclasses
from typing import List, Tuple


@dataclasses.dataclass
class ApplyResult:
    """
    The changes an apply makes to the zone, and the zone afterwards.

    Records are dicts in the zone-record model (``type``, ``name``, ``data``,
    ``ttl``, type-specific fields, ``_dc2`` ownership when multi-aware); they
    carry no internal flags (``_delete`` / ``_replace``).

    A deleted record and an added record are reported as one change
    ``(before, after)`` when the pairing is unambiguous: both have the same
    DNS owner name and type and

    1. the same client ``id``; or
    2. the same content apart from the ownership metadata (fields starting
       with ``_``), so only their ownership changed; or
    3. they are the only remaining deleted and the only remaining added
       record with that owner name and type.

    Everything else is reported in ``deleted`` / ``created``.

    :ivar created: records to add to the zone.  They never have an ``id``.
    :ivar deleted: records to remove from the zone, as received (with their
        client ``id``, if any).
    :ivar changed: ``(before, after)`` tuples: *before* is the record as
        received (with its ``id``), *after* the record replacing it.  *after*
        always gets the ``id`` of *before*.  A record whose only change is its
        ownership (``_dc2``) is a change, never a delete plus a create.
    :ivar final: all records of the zone after the apply (records that were
        not touched keep their ``id``).
    """
    created: List[dict]
    deleted: List[dict]
    changed: List[Tuple[dict, dict]]
    final: List[dict]


@dataclasses.dataclass
class EditResult(ApplyResult):
    """
    The result of removing a template instance or editing records by hand
    (issues #142, #143): domainconnectzone.v2.remove_template,
    remove_template_instance, DomainConnect.remove_template and
    edit_records.  The fields of ApplyResult, with the same meaning, and:

    :ivar removed_instances: the template instances that were applied before
        and are no longer applied afterwards (no record of the zone carries
        an ownership entry of them any more), in the order they first appear
        in the zone.  Each is a dict with ``id``, ``providerId``,
        ``serviceId`` and ``host``, so a provider can tell the user that the
        change also removes these templates before it is confirmed.
    """
    removed_instances: List[dict] = dataclasses.field(default_factory=list)
