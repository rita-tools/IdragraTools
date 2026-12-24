"""Calendar and observation queries shared by the model input exporters."""

from .sql_utils import quote_identifier


WEATHER_TABLES = ('ws_tmax', 'ws_tmin', 'ws_ptot', 'ws_umax', 'ws_umin', 'ws_vmed', 'ws_rgcorr')
DISCHARGE_TABLE = 'node_act_disc'


def calendar_query(start_date, end_date, series):
    """Return SQL and bindings for one column per (table, station ID) pair."""
    fields = ['calendar.timestamp']
    joins = []
    parameters = [end_date, start_date, start_date]
    for index, (table, station_id) in enumerate(series):
        if table not in (*WEATHER_TABLES, DISCHARGE_TABLE):
            raise ValueError('Unsupported export time-series table: %s' % table)
        alias = 'series_%d' % index
        fields.append(alias + '.recval')
        # Table names come from the allowlist above and aliases are generated here.
        joins.append(
            'LEFT JOIN %s AS %s ON %s.timestamp = calendar.timestamp AND %s.wsid = ?' %
            (quote_identifier(table), alias, alias, alias)
        )
        parameters.append(station_id)
    sql = """
        WITH RECURSIVE days(offset) AS (
            SELECT 0 UNION ALL SELECT offset + 1 FROM days
            LIMIT (SELECT julianday(?) - julianday(?) + 1)
        ), calendar AS (
            SELECT offset, date(julianday(?), '+' || offset || ' days') AS timestamp FROM days
        )
        SELECT %s FROM calendar
        %s
        ORDER BY calendar.offset
    """ % (', '.join(fields), '\n'.join(joins))  # nosec B608
    return sql, parameters
