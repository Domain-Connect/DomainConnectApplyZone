"""
Removing template instances and editing records of a zone that tracks
template ownership ('_dc2', v2 API; issues #142 and #143).

The operations work on the ownership data apply_template writes with
multi_aware=True and follow its rules (shared records, the pre-existing
sentinel, SPF provenance, RRset TTLs), so a removal is the inverse of what an
apply recorded.  Each returns an EditResult (an ApplyResult with
removed_instances), with the same reporting contract as an apply: a record
whose '_dc2' changes is reported as a change even if its DNS data stays the
same (#77, Q5(2)), and client record ids are kept (#130).

Use them through domainconnectzone.v2.
"""
import copy

from domainconnectzone.exceptions import InvalidData
from domainconnectzone.validate import (
    _name_key, is_valid_record_name, is_valid_record_type)
from domainconnectzone.ownership import (
    _RECORD_COMPARE_SKIP_STRICT, _compare_value, _convert_dc_to_dc2,
    _dc2_instance_key, _dc2_is_sentinel, _dc2_remove_entries,
    _dc2_remove_instances, _dc2_sentinel, _normalise_record)
from domainconnectzone.spfutil import (
    _spf_recompute, _spf_set_base, _spf_tracked, parse_spf_record)
from domainconnectzone.result import EditResult
from domainconnectzone.DomainConnectImpl import (
    _apply_result, _check_record_ids, _delete_cname_conflicts, _delete_map,
    _delete_ns_above, _effective_group_ids, _finish_records, _is_at_or_below,
    _owner_name, _reconcile_rrset_ttls, check_conflict_with_self,
    check_group_ids_match)


CONFLICTS_DNS = 'dns'
CONFLICTS_TEMPLATE = 'template'
CONFLICTS_NONE = 'none'
CONFLICT_MODES = (CONFLICTS_DNS, CONFLICTS_TEMPLATE, CONFLICTS_NONE)

# fields of a record that identify it when it is given by content
_REMOVE_COMPARE_SKIP = _RECORD_COMPARE_SKIP_STRICT | {'id'}

# template-only pseudo types: never a record of a zone
_PSEUDO_TYPES = ('SPFM',)


class _Zone(object):
    """A normalised working copy of the caller's zone records (as the v2
    engine prepares it): client ids set aside, '_dc' read as '_dc2'."""

    def __init__(self, zone_records):
        _check_record_ids(zone_records)
        self.ids = [zr.get('id') for zr in zone_records]
        self.records = [
            _normalise_record({k: v for k, v in zr.items() if k != 'id'})
            for zr in zone_records]
        for record in self.records:
            _convert_dc_to_dc2(record)
        self.original_dc2 = [copy.deepcopy(r.get('_dc2')) for r in self.records]
        self.instances_before = _instances(self.records)

    def find(self, item):
        """The live (not yet removed) working record *item* names: a client
        id (str), a dict with 'id', or a record given by its content (type,
        name and data fields; ttl and ownership are ignored)."""
        if isinstance(item, str) or (isinstance(item, dict) and 'id' in item):
            record_id = item if isinstance(item, str) else item['id']
            for record, rid in zip(self.records, self.ids):
                if rid is not None and rid == record_id:
                    return None if _flagged(record) else record
            return None
        if not isinstance(item, dict) or 'type' not in item:
            raise InvalidData('A record to remove must be a record id or a '
                              'record: {!r}'.format(item))
        wanted = _normalise_record(dict(item))
        for record in self.records:
            if _flagged(record):
                continue
            keys = (set(wanted) | set(record)) - _REMOVE_COMPARE_SKIP
            if all(_compare_value(wanted, k) == _compare_value(record, k)
                   for k in keys):
                return record
        return None

    def result(self, new_records):
        new_records, deleted, final = _finish_records(
            self.records, new_records, self.original_dc2, self.ids, True)
        result = _apply_result(new_records, deleted, final)
        after = _instances(final)
        removed = [instance for key, instance in self.instances_before.items()
                   if key not in after]
        return EditResult(created=result.created, deleted=result.deleted,
                          changed=result.changed, final=result.final,
                          removed_instances=removed)


def _flagged(record):
    return '_delete' in record or '_replace' in record


def _instances(records):
    """The template instances owning *records* that are not flagged,
    instance key -> {id, providerId, serviceId, host}, in order."""
    instances = {}
    for record in records:
        if _flagged(record):
            continue
        for entry in record.get('_dc2') or []:
            if _dc2_is_sentinel(entry):
                continue
            key = _dc2_instance_key(entry)
            if key not in instances:
                instances[key] = {'id': entry.get('id'),
                                  'providerId': entry.get('providerId'),
                                  'serviceId': entry.get('serviceId'),
                                  'host': entry.get('host')}
    return instances


def _remove_entries(zone_records, removed):
    """Remove the ownership entries for which *removed* is True."""
    zone = _Zone(zone_records)
    _dc2_remove_entries(zone.records, removed, '_delete', skip=_spf_tracked)
    new_records = []
    _spf_recompute(zone.records, new_records, removed, {}, None, {})
    return zone.result(new_records)


def remove_template(zone_records, provider_id, service_id, host,
                    group_ids=None, instance_id=None):
    """
    Remove an applied template from a zone (issue #142, v2 API).

    Every ownership entry ('_dc2') of the template's instances on *host* is
    removed from every record, as a re-apply removes the previous instance:

    - a record that loses its last entry is deleted;
    - a record still owned by another instance stays with the shortened
      '_dc2' (reported as a change, its DNS data is unchanged);
    - a record whose only remaining entry is the pre-existing sentinel stays
      and is unowned again;
    - an SPF record built by SPFM is recomputed without the removed rules
      (and a base term the removed rules loosened gets its qualifier back);
      it is deleted if no rule and no pre-existing term is left.

    :param zone_records: all records of the zone, as for process_records
        (with '_dc2', or a legacy '_dc'; optional client 'id').  Not changed.
    :param provider_id: the template's providerId, compared exactly.
    :param service_id: the template's serviceId, compared exactly.
    :param host: the host the template was applied to ('' or None for the
        domain itself); compared case-insensitively.
    :param group_ids: optional list of group ids: only the entries of these
        groups and those without groupId are removed, as an additive group
        re-apply replaces them (draft-05 Section 10.3.1); '' ids count as not
        supplied.  None or empty removes all entries.
    :param instance_id: optional instance id: only the instance with this
        id is removed (for multiInstance templates).
    :return: EditResult.  Nothing matches: an empty change.
    :raises: InvalidData if a zone record 'id' is not a str or not unique.
    """
    host_key = _host_key(host)
    groups = _effective_group_ids(group_ids, True)

    def removed(entry):
        return (not _dc2_is_sentinel(entry) and
                entry.get('providerId') == provider_id and
                entry.get('serviceId') == service_id and
                _host_key(entry.get('host')) == host_key and
                (instance_id is None or entry.get('id') == instance_id) and
                (not groups or 'groupId' not in entry or
                 entry['groupId'] in groups))

    return _remove_entries(zone_records, removed)


def remove_template_instance(zone_records, instance_id):
    """
    Remove the template instance with the id *instance_id* (the unique_id of
    its apply) from a zone (issue #142, v2 API).  As remove_template, for
    every entry with this id, whatever the template and host.

    :raises: ValueError if instance_id is None.
    :raises: InvalidData if a zone record 'id' is not a str or not unique.
    """
    if instance_id is None:
        raise ValueError('instance_id is required')

    def removed(entry):
        return not _dc2_is_sentinel(entry) and entry.get('id') == instance_id

    return _remove_entries(zone_records, removed)


def _host_key(host):
    return str(host or '').lower()


def _check_added(add):
    """Validate the records to add; return normalised copies."""
    records = []
    for record in add or []:
        if not isinstance(record, dict):
            raise InvalidData('A record to add must be a dict: {!r}'.format(record))
        if 'id' in record:
            raise InvalidData('A record to add has no id: {!r}'.format(record))
        if any(str(k).startswith('_') for k in record):
            raise InvalidData('A record to add carries no ownership or '
                              'internal fields: {!r}'.format(record))
        rtype = record.get('type')
        name = record.get('name')
        if (not isinstance(rtype, str) or not is_valid_record_type(rtype.upper())
                or rtype.upper() in _PSEUDO_TYPES):
            raise InvalidData('Invalid record type: {!r}'.format(rtype))
        if not isinstance(name, str) or not (
                name == '@' or is_valid_record_name(name, wildcard=True)):
            raise InvalidData('Invalid record name: {!r}'.format(name))
        records.append(_normalise_record(copy.deepcopy(record)))
    return records


def _dns_conflicts(record, zone_records):
    """CNAME exclusivity (RFC 2181 Section 10.1, as draft-05 Section 10.4)
    and the APEXCNAME rule of the added record."""
    _delete_cname_conflicts(record, zone_records)
    if record['type'] == 'APEXCNAME':
        _delete_same_name(record, zone_records, _delete_map['APEXCNAME'])


def _template_conflicts(record, zone_records):
    """The conflict rules of draft-05 Section 10.4, as if *record* were a
    template record of its type (TXT: txtConflictMatchingMode None)."""
    rtype = record['type']
    owner = _owner_name(record)
    if rtype in _delete_map:
        _delete_same_name(record, zone_records, _delete_map[rtype])
    elif rtype == 'SRV':
        for zone_record in zone_records:
            if (zone_record['type'] == 'SRV' and '_replace' not in zone_record
                    and _owner_name(zone_record) == owner):
                zone_record['_delete'] = 1
    elif rtype == 'NS':
        for zone_record in zone_records:
            if ('_replace' not in zone_record and
                    _is_at_or_below(_owner_name(zone_record), owner)):
                zone_record['_delete'] = 1
    if rtype != 'NS':
        _delete_ns_above(owner, zone_records)
    _delete_cname_conflicts(record, zone_records)


def _delete_same_name(record, zone_records, types):
    name = _name_key(record['name'])
    for zone_record in zone_records:
        if (zone_record['type'] in types and '_replace' not in zone_record and
                _name_key(zone_record['name']) == name):
            zone_record['_delete'] = 1


def _find_identical(record, zone_records):
    """The zone record identical to *record* (type, name and data fields;
    ttl and ownership ignored), not removed by hand ('_replace'), or None.
    A record flagged '_delete' by a conflict rule matches (#75)."""
    for zone_record in zone_records:
        if '_replace' in zone_record:
            continue
        keys = (set(record) | set(zone_record)) - _RECORD_COMPARE_SKIP_STRICT
        if all(_compare_value(record, k) == _compare_value(zone_record, k)
               for k in keys):
            return zone_record
    return None


def _mark_pre_existing(zone_record):
    """A record added by hand that a template owns: put the pre-existing
    sentinel first in its '_dc2', so that it stays, unowned, when its last
    owner goes (review of #144).  An SPF record with SPF provenance (#77)
    gets all its terms as the stored base, so it stays as it was added."""
    owners = zone_record.get('_dc2')
    if not owners:
        return
    if _spf_tracked(zone_record):
        zone_record['_dc2'] = _spf_set_base(
            owners, parse_spf_record(zone_record['data']))
    elif not _dc2_is_sentinel(owners[0]):
        zone_record['_dc2'] = [_dc2_sentinel()] + list(owners)


def _keep_identical(added, zone_records):
    """Added records identical to a zone record that is not removed by
    hand are not added: the zone record is kept (its conflict '_delete' is
    cleared) and marked pre-existing.  Returns the records still to add."""
    new_records = []
    for record in added:
        match = _find_identical(record, zone_records)
        if match is None:
            new_records.append(record)
            continue
        match.pop('_delete', None)
        _mark_pre_existing(match)
    return new_records


def edit_records(zone_records, remove=None, add=None, cascade=True,
                 conflicts=CONFLICTS_DNS):
    """
    Edit the records of a zone by hand: remove and add records, and return
    the whole change after conflicts and the ownership cascade (issue #143,
    v2 API).

    Steps:

    1. The records in *remove* are deleted.
    2. Every record in *add* deletes the existing records it conflicts with
       (see *conflicts*).  An added record identical to an existing record
       not removed in step 1 (type, name and data fields; ttl ignored) is
       not added; that record is kept with its TTL, even if a conflict rule
       flagged it.  If a template owns it, it gets the pre-existing sentinel
       first in its '_dc2' (an SPF record built by SPFM: all its terms as the
       stored base), so it stays, unowned, when its last owner is removed;
       the ownership change is reported as a change.
    3. Cascade (*cascade* True): every template instance that owns a deleted
       record (step 1 or 2) with essential "Always" is removed as by
       remove_template: its entries are removed from all other records,
       records left without owner are deleted, records shared with another
       instance or pre-existing stay, SPF records are recomputed without its
       rules.  An entry with essential "OnApply" (e.g. every SPF record
       built by SPFM) does not cascade: the record goes, the instance stays.
       *cascade* False: only the deleted records go.
    4. RRset TTL (draft-05 Section 10.2 step 8.b.i): an added record that
       joins an RRset that keeps an existing record gets the lowest TTL of
       the existing records; added records forming an RRset of their own
       get the lowest of their TTLs.  Existing records are not changed.

    :param zone_records: all records of the zone, as for process_records
        (with '_dc2', or a legacy '_dc'; optional client 'id').  Not changed.
    :param remove: records to delete.  Each item is a client record id
        (str), a dict with 'id', or a record given by its content (type,
        name and data fields such as data, priority, service, ...; ttl and
        ownership are ignored), which removes one matching record.
    :param add: records to add, in the zone-record model ('type', 'name',
        'data', 'ttl', type-specific fields).  They have no 'id' and no
        ownership ('_' fields): a record added by hand is unowned.
    :param cascade: drop the template instances a deleted record breaks
        (default True).
    :param conflicts: the existing records an added record replaces:
        "dns" (default): only what DNS forbids: CNAME exclusivity at the
        owner name (RRSIG, NSEC and KEY coexist with a CNAME) and an added
        APEXCNAME's own rule; "template": the draft-05 conflict rules, as if
        the record were a template record of its type (A replaces A, AAAA
        and CNAME at its name, MX replaces MX, SRV the SRV records at its
        owner name, NS everything at or below it, any record the NS records
        above it, TXT with txtConflictMatchingMode None); "none": no record
        is replaced.
    :return: EditResult; removed_instances lists the instances no longer
        applied.
    :raises: ValueError if conflicts is not one of "dns", "template", "none".
    :raises: InvalidData if a record to remove is not in the zone (or given
        twice), a record to add is invalid (no valid type or name, an 'id' or
        an '_' field, the template-only type SPFM), two added records
        conflict with each other (CNAME or NS, unless conflicts is "none"),
        or a zone record 'id' is not a str or not unique.
    """
    if conflicts not in CONFLICT_MODES:
        raise ValueError('conflicts must be one of {}: {!r}'.format(
            ', '.join(CONFLICT_MODES), conflicts))
    zone = _Zone(zone_records)
    added = _check_added(add)

    # 1. records removed by hand ('_replace': no conflict rule or identical
    # record may bring them back)
    for item in remove or []:
        record = zone.find(item)
        if record is None:
            raise InvalidData('Record to remove not in the zone: {!r}'.format(item))
        record['_replace'] = True

    # 2. conflicts of the added records
    if conflicts != CONFLICTS_NONE:
        for i, record in enumerate(added):
            check_conflict_with_self(record, added[:i])
            if conflicts == CONFLICTS_DNS:
                _dns_conflicts(record, zone.records)
            else:
                _template_conflicts(record, zone.records)
    new_records = _keep_identical(added, zone.records)

    # 3. the ownership cascade
    cascaded = set()
    if cascade:
        for record in zone.records:
            if not _flagged(record):
                continue
            for entry in record.get('_dc2') or []:
                if (not _dc2_is_sentinel(entry) and
                        entry.get('essential') == 'Always'):
                    cascaded.add(_dc2_instance_key(entry))
        _dc2_remove_instances(zone.records, cascaded, '_delete',
                              skip=_spf_tracked)
    kept = {}
    _spf_recompute(zone.records, new_records,
                   lambda e: _dc2_instance_key(e) in cascaded, {}, None, kept)

    # 4. RRset TTLs of the added records
    _reconcile_rrset_ttls(new_records, zone.records, kept)

    return zone.result(new_records)
