"""
SPF handling: the SPF term parser and term-level merge, SPFM record processing
and the multi-aware SPF provenance (issues #77, #78; split out of
DomainConnectImpl in #124).
"""
import collections
import copy
import re as _re

from domainconnectzone.exceptions import InvalidData
from domainconnectzone.ownership import _normalise_record, _dc2_sentinel, \
    _dc2_is_sentinel, _dc2_instance_key, _dc2_entry_key, _dc2_same_owners
from domainconnectzone.validate import domain_name_key, _name_key, _same_name


#: TTL of an SPFM record without "ttl" (used for a newly created SPF record).
SPFM_DEFAULT_TTL = 6000


# ---------------------------------------------------------------------------
# SPF term parser and term-level merge (issue #78, draft-05 Section 6.2, RFC 7208).
#
# These helpers know nothing about zone records, so they can be reused to
# recompute a merged SPF record from per-instance rule terms (#77).
#
# Syntax check (decision Q2 in #78, the "lighter" check): a term is a known
# mechanism or modifier name with a non-empty argument where one is needed,
# and every domain-spec / modifier value is a valid RFC 7208 Section 7.1
# macro-string.  IP addresses, CIDR lengths and domain-end are not checked.
# ---------------------------------------------------------------------------

SPF_VERSION = 'v=spf1'

SpfTerm = collections.namedtuple('SpfTerm', ['qualifier', 'name', 'sep', 'value'])

_SPF_MECHANISMS = ('all', 'include', 'a', 'mx', 'ptr', 'ip4', 'ip6', 'exists')
_SPF_MACRO_LETTERS = 'slodiphv'
_SPF_EXP_MACRO_LETTERS = 'slodiphvcrt'     # c, r, t only in exp= (RFC 7208 Section 7.2)
_SPF_TERM_RE = _re.compile(r'([+\-~?]?)([A-Za-z][A-Za-z0-9\-_.]*)(.*)\Z', _re.S)
_SPF_MACRO_EXPAND_RE = _re.compile(r'%\{([A-Za-z])[0-9]*[rR]?[.\-+,/_=]*\}|%[%_\-]')
_SPF_MACRO_SPLIT_RE = _re.compile(r'(%\{[^}]*\})')


def _spf_invalid(term, why):
    return InvalidData('Invalid SPF term {!r}: {}'.format(term, why))


def _check_spf_macro_string(term, value, letters):
    """Check *value* is a non-empty RFC 7208 Section 7.1 macro-string."""
    if not value:
        raise _spf_invalid(term, 'empty argument')
    i = 0
    while i < len(value):
        c = value[i]
        if c == '%':
            m = _SPF_MACRO_EXPAND_RE.match(value, i)
            if not m:
                raise _spf_invalid(term, 'invalid macro')
            if m.group(1) is not None and m.group(1).lower() not in letters:
                raise _spf_invalid(term, 'invalid macro letter {!r}'.format(m.group(1)))
            i = m.end()
        elif '\x21' <= c <= '\x7e':
            i += 1
        else:
            raise _spf_invalid(term, 'invalid character {!r}'.format(c))


def _check_spf_visible(term, value):
    """Check *value* is non-empty visible ASCII (no further checks, decision Q2)."""
    if not value:
        raise _spf_invalid(term, 'empty argument')
    if any(not '\x21' <= c <= '\x7e' for c in value):
        raise _spf_invalid(term, 'invalid character')


def _split_spf_cidr(value):
    """Split "domain-spec/cidr" at the first "/" outside a %{...} macro."""
    depth = False
    for i, c in enumerate(value):
        if c == '{' and i > 0 and value[i - 1] == '%':
            depth = True
        elif c == '}':
            depth = False
        elif c == '/' and not depth:
            return value[:i], value[i:]
    return value, ''


def is_spf_record(data):
    """
    Return True if TXT *data* is an SPF record: exactly "v=spf1" or starting
    with "v=spf1 ", compared case-insensitively (RFC 7208 Section 4.5).
    """
    if not isinstance(data, str):
        return False
    head = data[:len(SPF_VERSION) + 1].lower()
    return head == SPF_VERSION or head == SPF_VERSION + ' '


def parse_spf_term(term):
    """
    Validate a single SPF term and return its parts.

    :param term: one whitespace-free term, e.g. "-include:_spf.example.net",
        "a/24", "exp=explain.%{d}" (macros already unescaped, i.e. "%{i}",
        not "%%{i}").
    :return: SpfTerm(qualifier, name, sep, value): *qualifier* is "" or one of
        "+-~?" (mechanisms only), *name* is the mechanism or modifier name
        lower-cased, *sep* is "" (no argument), ":" or "/" for mechanisms and
        "=" for modifiers, *value* is the argument text as written.
    :raises: InvalidData if the term is not valid syntax, or is a version
        modifier ("v=...").
    """
    if not isinstance(term, str):
        raise _spf_invalid(term, 'not a string')
    m = _SPF_TERM_RE.match(term)
    if not m:
        raise _spf_invalid(term, 'not a mechanism or modifier')
    qualifier, name, rest = m.group(1), m.group(2).lower(), m.group(3)
    sep, value = rest[:1], rest[1:]

    if sep == '=':
        # modifier: redirect=, exp= or unknown-modifier (name "=" macro-string)
        if qualifier:
            raise _spf_invalid(term, 'a modifier takes no qualifier')
        if name == 'v':
            raise _spf_invalid(term, 'the version is not a term')
        _check_spf_macro_string(term, value,
                                _SPF_EXP_MACRO_LETTERS if name == 'exp' else _SPF_MACRO_LETTERS)
        return SpfTerm(qualifier, name, sep, value)

    if name not in _SPF_MECHANISMS:
        raise _spf_invalid(term, 'unknown mechanism')

    if name == 'all':
        if rest:
            raise _spf_invalid(term, '"all" takes no argument')
    elif name in ('include', 'exists'):
        if sep != ':':
            raise _spf_invalid(term, 'domain-spec required')
        _check_spf_macro_string(term, value, _SPF_MACRO_LETTERS)
    elif name in ('ip4', 'ip6'):
        if sep != ':':
            raise _spf_invalid(term, 'address required')
        _check_spf_visible(term, value)
    elif name == 'ptr':
        if sep == ':':
            _check_spf_macro_string(term, value, _SPF_MACRO_LETTERS)
        elif rest:
            raise _spf_invalid(term, 'invalid argument')
    else:  # a, mx: [":" domain-spec] [dual-cidr-length]
        if sep == ':':
            domain, cidr = _split_spf_cidr(value)
            _check_spf_macro_string(term, domain, _SPF_MACRO_LETTERS)
        elif sep == '/':
            cidr = rest
        elif rest:
            raise _spf_invalid(term, 'invalid argument')
        else:
            cidr = ''
        if cidr:
            _check_spf_visible(term, cidr[1:])
    return SpfTerm(qualifier, name, sep, value)


def _spf_lower_outside_macros(value):
    return ''.join(part if part.startswith('%{') else part.lower()
                   for part in _SPF_MACRO_SPLIT_RE.split(value))


def spf_term_key(term):
    """
    Return the comparison key of a (valid) SPF term for de-duplication
    (decision Q5 in #78): names case-insensitive, "+" equal to no qualifier,
    domain text case-insensitive outside macros (macro letters keep their
    case, an upper-case letter means URL-encoding).  Values of unknown
    modifiers are compared as written.

    :raises: InvalidData if *term* is not valid syntax.
    """
    t = parse_spf_term(term)
    qualifier = '' if t.qualifier == '+' else t.qualifier
    if t.sep == '=' and t.name not in ('redirect', 'exp'):
        value = t.value
    else:
        value = _spf_lower_outside_macros(t.value)
    return (qualifier, t.name, t.sep, value)


def parse_spf_rules(rules):
    """
    Parse and validate the spfRules of an SPFM template record (after variable
    substitution).

    :param rules: whitespace-separated terms.
    :return: list of term strings, in the given order.
    :raises: InvalidData if *rules* has no term, or a term is invalid, is the
        version, an "all" mechanism or a "redirect=" modifier.
    """
    if not isinstance(rules, str):
        raise InvalidData('Invalid spfRules {!r}'.format(rules))
    terms = rules.split()
    if not terms:
        # decision Q10 in #78: an SPFM record must contribute at least one term
        raise InvalidData('Empty spfRules')
    for term in terms:
        t = parse_spf_term(term)
        if t.name == 'all' and t.sep != '=':
            raise _spf_invalid(term, 'spfRules must not contain an "all" term')
        if t.name == 'redirect' and t.sep == '=':
            raise _spf_invalid(term, 'spfRules must not contain "redirect="')
    return terms


def parse_spf_record(data):
    """
    Parse the TXT data of an existing SPF record.

    :param data: TXT data for which is_spf_record() is True.
    :return: list of term strings without the version, in record order.
    :raises: InvalidData if *data* is not an SPF record or a term is invalid.
    """
    if not is_spf_record(data):
        raise InvalidData('Not an SPF record: {!r}'.format(data))
    terms = data.split()[1:]
    for term in terms:
        parse_spf_term(term)
    return terms


def _spf_is_modifier(term, name):
    t = parse_spf_term(term)
    return t.sep == '=' and t.name == name


def _spf_legacy_term_key(term):
    """Comparison key of the deprecated (legacy) API: spf_term_key, or the exact text if the term does not parse."""
    try:
        return spf_term_key(term)
    except InvalidData:
        return ('', None, None, term)


# Qualifier order for the least-restrictive rule (draft-05 SPFM section,
# decision Q14 in #78): pass ("+" or none) < neutral < softfail < fail.
_SPF_QUALIFIER_RANK = {'': 0, '+': 0, '?': 1, '~': 2, '-': 3}


def _spf_rule_key(key):
    """
    The "same rule" key (term key without the qualifier) of a mechanism other
    than "all", or None for modifiers, "all" and terms that do not parse.
    """
    qualifier, name, sep, value = key
    if name is None or sep == '=' or name == 'all':
        return None
    return (name, sep, value)


def merge_spf_terms(existing_terms, new_terms, strict=True):
    """
    Merge *new_terms* into *existing_terms* on term level (decisions Q6, Q11 in #78).

    The result is the new terms not already present (by spf_term_key, in their
    given order, repeated ones once) followed by the existing terms in their
    original order and text.  The result is deterministic; if nothing is added
    or changed it is equal to *existing_terms*.  The inputs are not modified.

    Least-restrictive rule (draft-05 SPFM section, decision Q14 in #78): a
    mechanism other than "all" that is the same rule apart from its qualifier
    is kept once, with the least restrictive qualifier ("+"/none, "?", "~",
    "-" in that order).  An existing rule keeps its position and a winning new
    term replaces only its text; a rule found only among the new terms sits at
    its first occurrence.  On a tie the earlier term stays.  Duplicates inside
    *existing_terms* are compared and replaced at their first occurrence only.

    :param strict: True (v2 API): every term must be valid syntax and
        the mergeability checks below apply.  False (legacy): no checks; terms
        that do not parse are compared as exact strings.

    :raises: InvalidData (strict only) if a term is invalid, the existing terms
        cannot be merged (contain "redirect=" or more than one "exp="), or the
        merged terms would contain two different "exp=" modifiers.
    """
    existing_terms = list(existing_terms)
    key_of = spf_term_key if strict else _spf_legacy_term_key
    if strict:
        if any(_spf_is_modifier(t, 'redirect') for t in existing_terms):
            raise InvalidData('SPF record with "redirect=" cannot be merged')
        if sum(1 for t in existing_terms if _spf_is_modifier(t, 'exp')) > 1:
            raise InvalidData('SPF record with more than one "exp=" cannot be merged')

    existing_terms = list(existing_terms)
    keys = set(key_of(t) for t in existing_terms)
    # Same rule apart from the qualifier (Q14): where it sits, as
    # (list, index); the first occurrence in the existing terms counts.
    rules = {}
    for i, term in enumerate(existing_terms):
        rule = _spf_rule_key(key_of(term))
        if rule is not None and rule not in rules:
            rules[rule] = (existing_terms, i)
    added = []
    for term in new_terms:
        key = key_of(term)
        rule = _spf_rule_key(key)
        if rule is not None and rule in rules:
            # Least restrictive qualifier wins; on a tie the earlier term stays.
            where, i = rules[rule]
            if (_SPF_QUALIFIER_RANK[key[0]] <
                    _SPF_QUALIFIER_RANK[key_of(where[i])[0]]):
                where[i] = term
            continue
        if key not in keys:
            keys.add(key)
            if rule is not None:
                rules[rule] = (added, len(added))
            added.append(term)
    merged = added + existing_terms

    if strict and len(set(spf_term_key(t) for t in merged
                          if _spf_is_modifier(t, 'exp'))) > 1:
        raise InvalidData('Merged SPF record would contain two different "exp=" modifiers')
    return merged


def build_spf_record(terms):
    """Return the TXT data "v=spf1 <terms...>" joined by single spaces."""
    return ' '.join([SPF_VERSION] + list(terms))


def process_spfm_record(template_record, zone_records, strict=False):
    """
    Will process an spfm record from a template.

    This will result in marking an old SPF record for deletion, and returning
    a new SPF record.

    An spfm record in the template will merge the data in with existing spf TXT
    records, or will create a new spf TXT record.

    An existing SPF record is a TXT record at the host whose data is exactly
    "v=spf1" or starts with "v=spf1 ", compared case-insensitively (both APIs).

    v2 API (draft-05 Section 6.2, Section 9.4, issue #78): spfRules are validated as
    RFC 7208 terms (parse_spf_rules) and merged on term level
    (merge_spf_terms); the merged record is rebuilt with build_spf_record.
    InvalidData is raised for invalid spfRules and for an existing SPF record
    that cannot be merged (invalid term, "redirect=", more than one "exp=",
    more than one SPF record at the host).

    legacy: the same term-level merge and rebuild (decision Q11 in #78), but
    no validation and no "unmergeable" checks; terms that do not parse are
    compared as exact strings, and the first SPF record at the host is used.

    :param template_record: The record from the template to process.
    :type template_record: dict
        - keys: 'host', 'spfRules' (required), '_delete' (optional)

    :param zone_records: A list of all records in the current zone.
    :type zone_records: list
        - elements: dict
        - keys: 'type', 'name', 'data', '_delete' (optional), 'ttl' (optional)

    :param strict: True for the draft-05 (v2) engine.  If the rules
        are already in the existing SPF record, that record's content is
        returned unchanged (instead of None), so process_records keeps it as an
        identical record and, multi-aware, records the new owner on it (#75).
    :type strict: bool

    An SPF record flagged '_replace' (re-apply of the instance that wrote it,
    #76, both APIs) is the existing record: the rules are merged into its
    data and a record is always returned, even if the data is unchanged; the
    '_replace' record itself is deleted by process_records.

    :return: The new SPF record if one was processed, otherwise None.
        - type: dict or None
        - keys: 'type', 'name', 'data', 'ttl' (if provided in the template_record)

    :raises: KeyError if a required key is missing from the provided template_record.
             InvalidData (v2 API) as described above.
    """

    host = template_record['host']
    rules = template_record['spfRules']

    spf_records = [zone_record for zone_record in zone_records
                   if zone_record['type'].upper() == 'TXT' and
                   _name_key(zone_record['name']) == _name_key(host) and
                   is_spf_record(zone_record['data'])]

    if strict:
        rule_terms = parse_spf_rules(rules)
        if len(spf_records) > 1:
            raise InvalidData('More than one SPF record at {!r} cannot be merged'.format(host))

        if not spf_records:
            # No SPF record yet: create one using the template TTL
            return {'type': 'TXT',
                    'name': host,
                    'data': build_spf_record(merge_spf_terms([], rule_terms) + ['~all']),
                    'ttl': int(template_record.get('ttl', 6000))}

        zone_record = spf_records[0]
        existing_terms = parse_spf_record(zone_record['data'])
        merged = merge_spf_terms(existing_terms, rule_terms)
        if merged == existing_terms:
            # Every rule is already present: the SPF record stays as it is; it
            # is returned so that it is handled as an identical record (#75).
            # A '_replace' record (#76) is deleted anyway and is replaced by
            # this record.
            return {'type': 'TXT',
                    'name': host,
                    'data': zone_record['data'],
                    'ttl': int(zone_record.get('ttl', 6000))}

        if '_replace' not in zone_record:
            zone_record['_delete'] = 1
        # Keep the existing record's TTL
        return {'type': 'TXT',
                'name': host,
                'data': build_spf_record(merged),
                'ttl': int(zone_record.get('ttl', 6000))}

    # legacy: no validation, same term-level merge (decision Q11 in #78)
    rule_terms = rules.split()
    if not spf_records:
        # If we didn't have an spf record, create one using the template TTL
        return {'type': 'TXT',
                'name': host,
                'data': build_spf_record(
                    merge_spf_terms([], rule_terms, strict=False) + ['~all']),
                'ttl': int(template_record.get('ttl', 6000))}

    zone_record = spf_records[0]
    existing_terms = zone_record['data'].split()[1:]
    merged = merge_spf_terms(existing_terms, rule_terms, strict=False)
    if merged == existing_terms and '_replace' not in zone_record:
        # Every rule is already present
        return None

    # We will delete the old record for spf (a '_replace' record, #76, is
    # deleted anyway and is replaced by the returned record)
    if '_replace' not in zone_record:
        zone_record['_delete'] = 1
    # Store the new record, keeping the existing record's TTL
    return {'type': 'TXT',
            'name': host,
            'data': build_spf_record(merged),
            'ttl': int(zone_record.get('ttl', 6000))}


# ---------------------------------------------------------------------------
# SPF provenance (issue #77, draft-05 SPFM section, D5; standard-strict,
# multi-aware only)
#
# Every instance that contributes to an SPF TXT record has its own '_dc2'
# entry with essential "OnApply" (the SPF record is non-essential) and its
# terms in DC2_SPF_TERMS_KEY.  Terms not contributed by an instance (those of
# a pre-existing record, or added by hand) are the base, stored in the
# preExisting sentinel under the same key.  A record created by a template has
# no stored base; its implicit base is ["~all"].
#
# The record is recomputed by folding the base and the contributions in
# '_dc2' order with merge_spf_terms whenever an SPFM record is applied at its
# host or a contributing instance is removed (re-apply or cascade).
# ---------------------------------------------------------------------------

DC2_SPF_TERMS_KEY = 'spfTerms'
_SPF_IMPLICIT_BASE = ('~all',)


def _is_spf_txt(record):
    """True if *record* is an SPF TXT record."""
    return (str(record.get('type', '')).upper() == 'TXT' and
            is_spf_record(record.get('data', '')))


def _spf_tracked(record):
    """True if *record* is an SPF TXT record with SPF provenance in '_dc2'."""
    return _is_spf_txt(record) and any(
        isinstance(e, dict) and DC2_SPF_TERMS_KEY in e
        for e in record.get('_dc2') or [])


def _spf_rule_or_key(term):
    """The rule of *term* without qualifier, or its full key for "all" and modifiers."""
    key = spf_term_key(term)
    return _spf_rule_key(key) or key


def _spf_base(entries):
    """Return (base terms, stored) of an ownership list."""
    if entries and _dc2_is_sentinel(entries[0]) and \
            DC2_SPF_TERMS_KEY in entries[0]:
        return list(entries[0][DC2_SPF_TERMS_KEY]), True
    return list(_SPF_IMPLICIT_BASE), False


def _spf_contributions(entries):
    """The SPF contributions of an ownership list, one per instance.

    An instance can have several entries, one per groupId (#67); their terms
    are joined (in entry order, without duplicates) into one contribution at
    the position of the instance's first entry, so the merged record keeps
    the instance's terms in template order.
    """
    contributions = []
    by_instance = {}
    for e in entries:
        if _dc2_is_sentinel(e) or DC2_SPF_TERMS_KEY not in e:
            continue
        key = _dc2_instance_key(e)
        if key not in by_instance:
            by_instance[key] = []
            contributions.append(by_instance[key])
        terms = by_instance[key]
        keys = set(spf_term_key(t) for t in terms)
        terms.extend(t for t in e[DC2_SPF_TERMS_KEY]
                     if spf_term_key(t) not in keys)
    return contributions


def _spf_compute(base, contributions):
    """Fold the contributions into the base, in order (merge_spf_terms)."""
    terms = list(base)
    for contribution in contributions:
        terms = merge_spf_terms(terms, contribution)
    return terms


def _spf_set_base(entries, base):
    """Return *entries* with the sentinel (first) holding *base*."""
    rest = entries[1:] if entries and _dc2_is_sentinel(entries[0]) else entries
    sentinel = _dc2_sentinel()
    sentinel[DC2_SPF_TERMS_KEY] = list(base)
    return [sentinel] + list(rest)


def _spf_absorb(record_terms, entries):
    """Absorb hand edits of an SPF record into its base (decision Q3/3b).

    *entries* is (a copy of) the record's ownership list.  The record's terms
    are compared with the recompute of the stored provenance:
    - terms only in the record join the base;
    - base terms whose rule was removed from the record leave the base;
    - contributed terms removed by hand are left alone (they come back on
      recompute while their instance is applied).
    A record without SPF provenance (pre-existing, or owned only by entries
    without DC2_SPF_TERMS_KEY) has an empty stored base, so all its terms
    become the base (decision Q2, (ii)); its entries are kept.

    Returns the new ownership list.
    """
    tracked = any(DC2_SPF_TERMS_KEY in e for e in entries)
    if tracked:
        base, stored = _spf_base(entries)
    else:
        base, stored = [], True
    expected = _spf_compute(base, _spf_contributions(entries))
    expected_keys = set(spf_term_key(t) for t in expected)
    record_keys = set(spf_term_key(t) for t in record_terms)
    if expected_keys == record_keys:
        return _spf_set_base(entries, base) if not tracked else entries

    removed_rules = set(_spf_rule_or_key(t) for t in expected
                        if spf_term_key(t) not in record_keys)
    kept = [t for t in base if _spf_rule_or_key(t) not in removed_rules]
    kept_keys = set(spf_term_key(t) for t in kept)
    new_base = [t for t in record_terms
                if spf_term_key(t) not in expected_keys or
                spf_term_key(t) in kept_keys]
    new_base += [t for t in kept if spf_term_key(t) not in record_keys]
    if (not stored and
            [spf_term_key(t) for t in new_base] ==
            [spf_term_key(t) for t in _SPF_IMPLICIT_BASE]):
        return entries
    return _spf_set_base(entries, new_base)


def _spf_recompute(zone_records, new_records, removed, contributions,
                   owner, kept=None):
    """Recompute SPF records (v2 API, multi-aware; issue #77).

    :param removed: predicate on an ownership entry: True for the entries
        removed in this call (re-apply, group re-apply and cascade); their
        terms are dropped.
    :param contributions: owner name -> (groups, ttl) of the SPFM records of
        the instance being applied; groups maps the groupId (None for
        ungrouped records) to the terms.  Each group gets its own entry
        (#67, decision Q1 a).
    :param owner: the ownership entry of the instance being applied.
    :param kept: optional dict; every record rebuilt from an existing SPF
        record (with its TTL) is added as id -> record (#74, Q3 a).

    A record whose data or '_dc2' changes is replaced: the zone record is
    flagged '_delete' and the recomputed record is appended to *new_records*
    (decision Q5).  If only the term order would change, the data is kept.
    A record left with no contribution and no stored base is deleted.
    """
    names = set(contributions)
    # #79: one owner name in two forms (U-label / A-label) is handled once
    name_keys = set(domain_name_key(n) for n in names)
    for zone_record in zone_records:
        if ('_delete' in zone_record or '_replace' in zone_record or
                not _spf_tracked(zone_record)):
            continue
        if any(not _dc2_is_sentinel(e) and removed(e)
               for e in zone_record['_dc2']):
            if domain_name_key(zone_record['name']) not in name_keys:
                name_keys.add(domain_name_key(zone_record['name']))
                names.add(zone_record['name'])

    for name in sorted(names):
        records = [r for r in zone_records
                   if _same_name(r['name'], name) and _is_spf_txt(r) and
                   '_delete' not in r and '_replace' not in r]
        if name in contributions:
            if len(records) > 1:
                raise InvalidData('More than one SPF record at {!r} cannot be '
                                  'merged'.format(name))
        else:
            records = [r for r in records if _spf_tracked(r)]

        new_entries = []
        if name in contributions:
            groups, ttl = contributions[name]
            for group_id, terms in groups.items():
                new_entry = copy.deepcopy(owner)
                new_entry['essential'] = 'OnApply'
                if group_id is not None:
                    new_entry['groupId'] = group_id
                new_entry[DC2_SPF_TERMS_KEY] = list(terms)
                new_entries.append(new_entry)

        if not records:
            if new_entries:
                new_records.append(_normalise_record({
                    'type': 'TXT', 'name': name,
                    'data': build_spf_record(
                        _spf_compute(_SPF_IMPLICIT_BASE,
                                     _spf_contributions(new_entries))),
                    'ttl': ttl,
                    '_dc2': new_entries}))
            continue

        for zone_record in records:
            record_terms = parse_spf_record(zone_record['data'])
            entries = _spf_absorb(record_terms,
                                  copy.deepcopy(zone_record.get('_dc2') or []))
            entries = [e for e in entries
                       if _dc2_is_sentinel(e) or not removed(e)]
            for new_entry in copy.deepcopy(new_entries):
                key = _dc2_entry_key(new_entry)
                for e in entries:
                    if _dc2_entry_key(e) == key:
                        e[DC2_SPF_TERMS_KEY] = [
                            t for t in e.get(DC2_SPF_TERMS_KEY, [])
                            if spf_term_key(t) not in set(
                                spf_term_key(n) for n in new_entry[DC2_SPF_TERMS_KEY])
                        ] + new_entry[DC2_SPF_TERMS_KEY]
                        e['essential'] = 'OnApply'
                        break
                else:
                    entries.append(new_entry)

            base, stored = _spf_base(entries)
            contribs = _spf_contributions(entries)
            if not contribs and not (stored and base):
                zone_record['_delete'] = 1
                continue
            terms = _spf_compute(base, contribs)
            if set(spf_term_key(t) for t in terms) == \
                    set(spf_term_key(t) for t in record_terms):
                data = zone_record['data']
            else:
                data = build_spf_record(terms)
            if all(_dc2_is_sentinel(e) for e in entries):
                entries = None
            if data == zone_record['data'] and \
                    _dc2_same_owners(entries, zone_record.get('_dc2')):
                continue
            zone_record['_delete'] = 1
            new_record = {'type': 'TXT', 'name': name, 'data': data,
                          'ttl': int(zone_record.get('ttl', 6000))}
            if entries is not None:
                new_record['_dc2'] = entries
            new_record = _normalise_record(new_record)
            if kept is not None:
                kept[id(new_record)] = new_record
            new_records.append(new_record)
