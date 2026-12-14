# -*- coding: utf-8 -*-
"""Read and aggregate IdrAgra outputs without importing result tables."""

import glob
import os
import re
from datetime import datetime, timedelta

import numpy as np
import pandas as pd


_MONTH_RE = re.compile(r"^(?P<year>\d{4})_month(?P<step>\d+)_")
_STEP_RE = re.compile(r"^(?P<year>\d{4})_step(?P<step>\d+)_")


def _read_project_settings(idragra_file):
    settings = {'inputpath': 'geodata/', 'outputpath': 'simout/',
                'monthlyflag': True, 'startdate': 1, 'deltadate': 366}
    with open(idragra_file, encoding='utf-8') as stream:
        for raw_line in stream:
            line = raw_line.split('#', 1)[0].strip()
            if '=' not in line:
                continue
            name, value = (part.strip() for part in line.split('=', 1))
            key = name.casefold()
            if key in settings:
                settings[key] = value
    settings['monthlyflag'] = str(settings['monthlyflag']).upper() not in ('F', 'FALSE', '0')
    settings['startdate'] = int(settings['startdate'])
    settings['deltadate'] = int(settings['deltadate'])
    return settings


def _output_date(filename, monthly, start_day, delta_days):
    match = (_MONTH_RE if monthly else _STEP_RE).match(filename)
    if not match:
        return None
    year = int(match.group('year'))
    step = int(match.group('step'))
    if monthly:
        next_month = datetime(year + (step == 12), step % 12 + 1, 1)
        return (next_month - timedelta(days=1)).strftime('%Y-%m-%d')
    result = datetime(year, 1, 1) + timedelta(days=start_day + step * delta_days - 2)
    return min(result, datetime(year, 12, 31)).strftime('%Y-%m-%d')


def aggregate_irrigation_units(idragra_file, variable, feedback=None):
    """Return area-weighted irrigation-unit means for one output variable.

    The result has ``timestamp``, ``group_id``, ``value`` and ``cell_count``
    columns. Nothing is written to the project database.
    """
    settings = _read_project_settings(idragra_file)
    root = os.path.dirname(idragra_file)
    input_dir = os.path.join(root, str(settings['inputpath']).rstrip('/\\'))
    output_dir = os.path.join(root, str(settings['outputpath']).rstrip('/\\'))

    unit_grid = np.loadtxt(os.path.join(input_dir, 'irr_units.asc'), dtype=np.int64, skiprows=6)
    try:
        area_grid = np.loadtxt(os.path.join(input_dir, 'shapearea.asc'), dtype=float, skiprows=6)
    except (OSError, ValueError):
        area_grid = np.ones(unit_grid.shape, dtype=float)

    nodata = -9999
    unit_flat = unit_grid.ravel()
    area_flat = area_grid.ravel()
    group_ids = [int(value) for value in np.unique(unit_flat) if value != nodata]
    group_indices = {group_id: np.flatnonzero(unit_flat == group_id) for group_id in group_ids}

    files = sorted(glob.glob(os.path.join(output_dir, '*_%s.asc' % variable)))
    rows = []
    total = len(files)
    for file_index, filename in enumerate(files):
        timestamp = _output_date(os.path.basename(filename), settings['monthlyflag'],
                                 settings['startdate'], settings['deltadate'])
        if timestamp is None:
            continue
        values = np.loadtxt(filename, dtype=float, skiprows=6).ravel()
        for group_id, indices in group_indices.items():
            valid_indices = indices[values[indices] != nodata]
            if valid_indices.size == 0:
                continue
            weights = area_flat[valid_indices]
            weight_sum = np.sum(weights)
            if weight_sum == 0:
                continue
            rows.append({'timestamp': timestamp, 'group_id': group_id,
                         'value': float(np.sum(values[valid_indices] * weights) / weight_sum),
                         'cell_count': int(valid_indices.size)})
        if feedback is not None and total:
            feedback.setProgress(100.0 * (file_index + 1) / total)

    return pd.DataFrame(rows, columns=('timestamp', 'group_id', 'value', 'cell_count'))
