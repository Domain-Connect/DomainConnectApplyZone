"""
Record normalisation, the _dc2 ownership list and identical-record sharing
(issues #75, #87; split out of DomainConnectImpl in #124).
"""
import copy

from domainconnectzone.validate import domain_name_key


_CORE_TYPES = {'A', 'AAAA', 'CNAME', 'APEXCNAME', 'MX', 'NS', 'SRV', 'TXT', 'SPFM',
               'REDIR301', 'REDIR302'}

# Maps RR type → list of fields whose string values must NOT be lowercased
# during normalisation.
#
# Special patterns:
#   '*'  — applies to every RR type.
#   '?'  — applies to every non-core (custom) RR type.
#
# Rationale for exceptions:
#   TXT  — record data is free-form text; case is semantically significant
#           (e.g. SPF rules, DKIM keys, human-readable values).
#   REDIR301/REDIR302 — the target is a URL; its path and query are
#           case-sensitive (#162).
#   '?'  — custom type data is opaque; the library cannot know whether case
#           matters, so it is preserved.
_NORMALISE_CASE_PRESERVE = {
    'TXT': ['data'],
    'REDIR301': ['data'],
    'REDIR302': ['data'],
    '?':   ['data'],  # custom (non-core) types
}


def _normalise_record(record):
    """Return a normalised copy of record.

    - 'type' is uppercased.
    - All other string field values are lowercased, except for fields listed in
      _NORMALISE_CASE_PRESERVE for the record's RR type (e.g. 'data' for TXT
      and custom RR types).
    - Non-string values and the '_dc' provenance dict are left untouched.

    Used to build a normalised working copy of zone_records at the start of
    process_records, and to normalise newly computed records before the
    duplicate-skip check, so that case differences between zone and template
    inputs do not produce spurious duplicates.
    """
    rtype = str(record.get('type', '')).upper()
    is_custom = rtype not in _CORE_TYPES

    preserve = set(['type', '_dc'])
    for pattern, fields in _NORMALISE_CASE_PRESERVE.items():
        if pattern == '*':
            preserve.update(fields)
        elif pattern == '?' and is_custom:
            preserve.update(fields)
        elif pattern == rtype:
            preserve.update(fields)

    result = {}
    record['type'] = record['type'].upper()
    for k, v in record.items():
        if isinstance(v, str) and k not in preserve:
            result[k] = v.lower()
        else:
            result[k] = v
    return result

_RECORD_COMPARE_SKIP = {'_delete', '_replace', 'ttl', "_dc"}
# standard-strict (#87): the _dc2 ownership list is internal metadata as well.
_RECORD_COMPARE_SKIP_STRICT = _RECORD_COMPARE_SKIP | {'_dc2'}


# ---------------------------------------------------------------------------
# _dc2 ownership list (decision D5, issue #87; standard-strict only)
#
# A zone record may carry '_dc2': a list of ownership entries, one per template
# instance that owns the record.  Each entry is a dict with 'id', 'providerId',
# 'serviceId', 'host' and 'essential'.  Follow-up issues add fields to the
# entries (#67 'groupId', #77 the SPF contribution); entries are copied as
# whole dicts, so unknown fields are carried along unchanged.
# ---------------------------------------------------------------------------

# Sentinel entry (issue #75, decision Q1/1a): a pre-existing record without
# owner that becomes shared with a template instance gets this entry first in
# its '_dc2'.  It is not an instance: it is never removed by re-apply or
# cascade, never matched by an instance key, and when it is the only entry
# left, '_dc2' is dropped so the record is unowned again.
DC2_PRE_EXISTING_KEY = 'preExisting'


def _dc2_sentinel():
    """Return a new sentinel entry for a pre-existing, unowned record."""
    return {DC2_PRE_EXISTING_KEY: True}


def _dc2_is_sentinel(entry):
    """True if *entry* is the pre-existing sentinel, not an instance."""
    return isinstance(entry, dict) and entry.get(DC2_PRE_EXISTING_KEY) is True


def _dc2_from_record(record):
    """Return a deep copy of the ownership list of *record*, or None.

    '_dc2' is used if present; otherwise a non-null legacy '_dc' dict is read
    as a one-entry list.  A record with neither has no owners (None).
    """
    if '_dc2' in record and record['_dc2'] is not None:
        return copy.deepcopy(list(record['_dc2']))
    if isinstance(record.get('_dc'), dict):
        return [copy.deepcopy(record['_dc'])]
    return None


def _convert_dc_to_dc2(record):
    """Replace a legacy '_dc' of *record* by '_dc2' (in place).

    If the record has both, '_dc2' wins and '_dc' is dropped.  The list is a
    deep copy, so changes do not reach the caller's records.
    """
    owners = _dc2_from_record(record)
    record.pop('_dc', None)
    if owners is not None:
        record['_dc2'] = owners
    else:
        record.pop('_dc2', None)


def _host_key(host):
    """Compare hosts case-insensitively, treating None and '' as the apex (#181)."""
    if host is None:
        return ''
    return host.lower() if isinstance(host, str) else host


def _template_key(entry):
    """Identify a template on a host. A missing field is not an explicit null."""
    host = _host_key(entry['host']) if 'host' in entry else None
    return (entry.get('providerId'), entry.get('serviceId'), host)


def _dc2_instance_key(entry):
    """Identity of the template instance of an ownership entry.

    With an 'id' this is effectively the id; entries without an id fall back
    to providerId + serviceId + host.  The pre-existing sentinel is not an
    instance and has no key (None), so it never equals the key of an
    instance, not even of one without id.
    """
    if _dc2_is_sentinel(entry):
        return None
    return (entry.get('id'),) + _template_key(entry)


def _dc2_entry_key(entry):
    """Identity of an ownership entry (#67, decision Q1 a).

    The instance key plus the entry's groupId (None without one): a record
    may carry several entries of one instance, one per group that wrote it.
    The sentinel has no key (None).
    """
    if _dc2_is_sentinel(entry):
        return None
    return _dc2_instance_key(entry) + (entry.get('groupId'),)


def _dc2_same_owners(entries, others):
    """True if two ownership lists hold the same entries, in any order (#141)."""
    if entries == others:
        return True
    if len(entries or []) != len(others or []):
        return False

    # Compare without rewriting a stored null host on an unchanged record (#181).
    def comparable(entry):
        return dict(entry, host=_host_key(entry['host'])) if 'host' in entry else entry

    rest = [comparable(entry) for entry in others or []]
    for entry in entries or []:
        entry = comparable(entry)
        if entry not in rest:
            return False
        rest.remove(entry)
    return True


def _dc2_remove_instances(zone_records, instance_keys, flag, skip=None):
    """Remove the entries of the instances *instance_keys* from every record.

    See _dc2_remove_entries.
    """
    if not instance_keys:
        return
    _dc2_remove_entries(zone_records,
                        lambda e: _dc2_instance_key(e) in instance_keys,
                        flag, skip)


def _dc2_remove_entries(zone_records, removed, flag, skip=None):
    """Remove the entries for which *removed* is True from every record.

    Records already marked '_delete' or '_replace' are left alone.  A record
    that loses its last entry is marked with *flag* ('_delete' or '_replace')
    and keeps its '_dc2' as it was in the zone.  A record that keeps at least
    one entry stays, with the shortened '_dc2'; its DNS data is unchanged, so
    it is reported in final_records only.  Records without '_dc2' are never
    touched.

    The pre-existing sentinel (#75) is never removed.  A record whose only
    remaining entry is the sentinel is kept, and its '_dc2' is dropped: it is
    unowned again.

    Records for which *skip* returns True are left alone (SPF records with
    SPF provenance are recomputed by _spf_recompute instead, #77).
    """
    for zone_record in zone_records:
        if '_delete' in zone_record or '_replace' in zone_record:
            continue
        if skip is not None and skip(zone_record):
            continue
        owners = zone_record.get('_dc2')
        if not owners:
            continue
        remaining = [e for e in owners
                     if _dc2_is_sentinel(e) or not removed(e)]
        if len(remaining) == len(owners):
            continue
        if any(not _dc2_is_sentinel(e) for e in remaining):
            zone_record['_dc2'] = remaining
        elif remaining:
            # only the sentinel is left: the record is unowned again
            del zone_record['_dc2']
        else:
            zone_record[flag] = 1 if flag == '_delete' else True


# Record types whose 'data' is a domain name (#79, D6, Q4 a)
_DOMAIN_NAME_DATA_TYPES = {'CNAME', 'APEXCNAME', 'MX', 'NS', 'SRV'}


def _compare_value(record, key):
    """The value of record[key] as compared for identical records: a string;
    the owner name and the domain-name data (CNAME, APEXCNAME, MX, NS, SRV
    target) in normalised form, so a U-label equals its A-label (#79)."""
    value = str(record.get(key, ''))
    if key == 'name' or (key == 'data' and
                         str(record.get('type', '')).upper() in _DOMAIN_NAME_DATA_TYPES):
        return domain_name_key(value)
    return value


def _find_identical_zone_record(new_record, zone_records,
                                skip=_RECORD_COMPARE_SKIP):
    """Return the zone record identical to new_record, or None.

    Both new_record and all entries in zone_records are expected to have been
    passed through _normalise_record first so that case differences do not
    produce false mismatches.

    Only matches records that are not already marked for deletion or replacement:
    - A '_delete' flag means either conflict handling marked the record (i.e. it
      genuinely conflicts and should be replaced) or a previous template record
      in the same run already removed it.  In both cases the new record must
      still be added.
    - A '_replace' flag means the record is a placeholder and must not block an
      add.

    Comparison builds the superset of keys present in either record, excludes
    the fields in _RECORD_COMPARE_SKIP (internal flags and ttl), then compares
    all remaining values as strings.
    """
    for zr in zone_records:
        if '_delete' in zr or '_replace' in zr:
            continue
        keys = (set(new_record) | set(zr)) - skip
        if all(_compare_value(new_record, k) == _compare_value(zr, k)
               for k in keys):
            return zr
    return None


def _share_identical_records(new_records, zone_records, multi_aware):
    """v2 API (#75, draft-05 Section 10.4.1.3): keep identical records.

    Each new record that is identical (_RECORD_COMPARE_SKIP_STRICT: ttl and
    ownership metadata ignored) to a zone record not flagged '_replace' is not
    a conflict, regardless of the conflict rules: the zone record's conflict
    '_delete' flag is cleared, the existing record (with its TTL) is kept and
    the new record is dropped.  Multi-aware, the new owner entry is appended
    to the record's '_dc2' (once per instance and groupId, #67); an unowned
    record first gets the pre-existing sentinel.

    Must run before the essential cascade, so that a shared record does not
    cascade its previous owner.  Returns the new records still to be added.
    """
    kept = []
    for new_record in new_records:
        match = None
        for zone_record in zone_records:
            if '_replace' in zone_record:
                continue
            keys = (set(new_record) | set(zone_record)) - \
                _RECORD_COMPARE_SKIP_STRICT
            if all(_compare_value(new_record, k) == _compare_value(zone_record, k)
                   for k in keys):
                match = zone_record
                break
        if match is None:
            kept.append(new_record)
            continue
        match.pop('_delete', None)
        if multi_aware:
            owners = match.get('_dc2') or [_dc2_sentinel()]
            present = set(_dc2_entry_key(e) for e in owners
                          if not _dc2_is_sentinel(e))
            for entry in new_record.get('_dc2') or []:
                if _dc2_entry_key(entry) not in present:
                    owners.append(entry)
                    present.add(_dc2_entry_key(entry))
            match['_dc2'] = owners
    return kept


def _keep_unchanged_records(new_records, zone_records):
    """v2 API, re-apply (#141): keep the records that stay the same.

    A zone record flagged '_replace' (its only owner was the previous
    instance) whose new record has the same data, TTL and ownership entries is
    neither deleted nor added: its flag is cleared and the new record dropped.
    Must run last, after the TTLs of the new records are final.  Returns the
    new records still to be added.
    """
    kept = []
    for new_record in new_records:
        for zone_record in zone_records:
            if '_replace' not in zone_record or '_delete' in zone_record:
                continue
            keys = (set(new_record) | set(zone_record)) - {'_replace', '_dc2'}
            if all(k in new_record and k in zone_record and
                   str(new_record[k]) == str(zone_record[k]) for k in keys) and \
                    _dc2_same_owners(new_record.get('_dc2'), zone_record.get('_dc2')):
                del zone_record['_replace']
                break
        else:
            kept.append(new_record)
    return kept
