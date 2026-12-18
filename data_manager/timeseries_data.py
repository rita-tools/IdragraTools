import csv
import os
import sqlite3
from datetime import datetime, timedelta

DATABASE_TABLES = {
    'ws_tmin', 'ws_tmax', 'ws_ptot', 'ws_umin', 'ws_umax',
    'ws_vmed', 'ws_rgcorr', 'ws_co2', 'node_act_disc', 'node_disc'
}


def normalized_separator(separator):
    if separator == r'\t':
        return '\t'
    if len(separator) != 1:
        raise ValueError('The column separator must be a single character.')
    return separator


def read_comparison_csv(filename, time_column, value_column, rows_to_skip, time_format, separator):
    separator = normalized_separator(separator)
    values = {}
    with open(filename, 'r', encoding='utf-8-sig', newline='') as source:
        reader = csv.reader(source, delimiter=separator)
        for _ in range(rows_to_skip):
            next(reader, None)
        for row_number, row in enumerate(reader, start=rows_to_skip + 1):
            if not row or not any(value.strip() for value in row):
                continue
            try:
                timestamp = datetime.strptime(row[time_column].strip(), time_format).strftime('%Y-%m-%d')
                value = float(row[value_column].strip())
            except (IndexError, ValueError) as error:
                raise ValueError('Unable to parse %s at row %s: %s' %(os.path.basename(filename), row_number, error)) from error
            values[timestamp] = value
    if not values:
        raise ValueError('The selected CSV contains no comparison values.')
    return values


def read_control_point_series(item):
    values = {}
    field = item['field']
    for year in item['years']:
        filename = os.path.join(
            item['output_folder'],
            '%s_%s_%s_%s.csv' % (year, item.get('file_kind', 'cell'), item['row'], item['column']))
        if not os.path.isfile(filename):
            continue
        with open(filename, 'r', encoding='utf-8-sig', newline='') as source:
            reader = csv.DictReader(source, delimiter=';')
            if not reader.fieldnames:
                continue
            names = {name.strip(): name for name in reader.fieldnames}
            date_field = 'date' if item.get('file_kind') == 'phenology' else 'Giulian_day'
            if date_field not in names or field not in names:
                continue
            for row_number, row in enumerate(reader, start=2):
                try:
                    if date_field == 'date':
                        timestamp = datetime.strptime(row[names[date_field]].strip(), '%Y-%m-%d').strftime('%Y-%m-%d')
                    else:
                        julian_day = int(float(row[names[date_field]].strip()))
                        timestamp = datetime.strptime('%s%03d' % (year, julian_day), '%Y%j').strftime('%Y-%m-%d')
                    raw_value = row[names[field]].strip()
                    if raw_value:
                        values[timestamp] = float(raw_value)
                except (TypeError, ValueError) as error:
                    raise ValueError(
                        'Unable to parse %s at row %s: %s' % (os.path.basename(filename), row_number, error)
                        ) from error
    return values


def combined_timeseries(database_path, series, start_date, end_date):
    start = datetime.strptime(start_date, '%Y-%m-%d').date()
    end = datetime.strptime(end_date, '%Y-%m-%d').date()
    if end < start:
        raise ValueError('The end date must not precede the start date.')

    values_by_series = []
    connection = None
    try:
        for item in series:
            if item.get('source') == 'external':
                values_by_series.append(item['values'])
                continue
            if item.get('source') == 'control_point':
                values_by_series.append(read_control_point_series(item))
                continue
            table = item['table']
            if table not in DATABASE_TABLES:
                raise ValueError('Unsupported timeseries table: %s' % table)
            if connection is None:
                connection = sqlite3.connect(database_path)
            records = connection.execute(
                'SELECT date(timestamp), recval FROM "%s" '
                'WHERE wsid = ? AND date(timestamp) BETWEEN date(?) AND date(?) '
                'ORDER BY date(timestamp)' % table,  # nosec B608 -- table is allowlisted above
                (item['id'], start_date, end_date),
            )
            values_by_series.append({timestamp: value for timestamp, value in records})
    finally:
        if connection is not None:
            connection.close()

    headers = ['timestamp'] + [item['name'] for item in series]
    rows = []
    current = start
    while current <= end:
        timestamp = current.isoformat()
        rows.append([timestamp] + [values.get(timestamp) for values in values_by_series])
        current += timedelta(days=1)
    return headers, rows
