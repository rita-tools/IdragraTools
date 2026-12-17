# -*- coding: utf-8 -*-

import re

# Prevents SQL injection by quoting identifiers
def quote_identifier(value):
    if not isinstance(value, str) or not value or '\x00' in value:
        raise ValueError('Invalid SQL identifier: %r' % (value,))
    return '"%s"' % value.replace('"', '""')


def quote_identifier_list(values):
    """Quote a list, tuple, or comma-separated string of identifiers."""
    if values in ('', None) or values == []:
        return '*'
    if isinstance(values, str):
        if values.strip() == '*':
            return '*'
        values = [value.strip() for value in values.split(',')]
    return ', '.join(quote_identifier(value) for value in values)


def quote_order_by(value):
    """Quote a comma-separated ORDER BY clause containing names and ASC/DESC."""
    if not value:
        return ''
    terms = []
    for term in value.split(','):
        match = re.fullmatch(r'\s*(.+?)(?:\s+(ASC|DESC))?\s*', term, re.IGNORECASE)
        if not match:
            raise ValueError('Invalid ORDER BY term: %r' % term)
        identifier, direction = match.groups()
        quoted = quote_identifier(identifier)
        terms.append('%s %s' % (quoted, direction.upper()) if direction else quoted)
    return ', '.join(terms)
