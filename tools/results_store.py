# -*- coding: utf-8 -*-
"""Session-scoped access and caching for IdrAgra simulation outputs."""

import glob
import os
import re
from collections import OrderedDict
from datetime import datetime, timedelta

import numpy as np
import pandas as pd


_MONTH_RE = re.compile(r"^(?P<year>\d{4})_month(?P<step>\d+)_")
_STEP_RE = re.compile(r"^(?P<year>\d{4})_step(?P<step>\d+)_")


# Stores simulation results that have been imported in the current session so that they can be reused
class SimulationResultStore:

    # Takes note of the idragraparameters.txt file and resets the cache (default cache size: 512 MB)
    def __init__(self, idragra_file, max_array_cache_bytes=512 * 1024 * 1024):
        self._idragra_file = os.path.normcase(os.path.abspath(idragra_file))
        self.max_array_cache_bytes = max_array_cache_bytes
        self.clear()

    def configure(self, idragra_file):
        normalized = os.path.normcase(os.path.abspath(idragra_file))
        if normalized != self._idragra_file:
            self.clear()
            self._idragra_file = normalized
        return self

    def clear(self):
        self._settings = None
        self._period_files = {}
        self._arrays = OrderedDict()
        self._array_cache_bytes = 0
        self._aggregations = {}

    @property
    def idragra_file(self):
        return self._idragra_file

    @property
    def root_folder(self):
        return os.path.dirname(self.idragra_file)

    @property
    def settings(self):
        if self._settings is None:
            settings = {'inputpath': 'geodata/', 'outputpath': 'simout/',
                        'monthlyflag': True, 'startdate': 1, 'enddate': 366, 'deltadate': 366}
            with open(self.idragra_file, encoding='utf-8') as stream:
                for raw_line in stream:
                    line = raw_line.split('#', 1)[0].strip()
                    if '=' not in line:
                        continue
                    name, value = (part.strip() for part in line.split('=', 1))
                    key = name.casefold()
                    if key in settings:
                        settings[key] = value
            settings['monthlyflag'] = str(settings['monthlyflag']).upper() not in ('F', 'FALSE', '0')
            for key in ('startdate', 'enddate', 'deltadate'):
                settings[key] = int(settings[key])
            self._settings = settings
        return dict(self._settings)

    @property
    def input_folder(self):
        return self._resolve_folder(self.settings['inputpath'])

    @property
    def output_folder(self):
        return self._resolve_folder(self.settings['outputpath'])

    def _resolve_folder(self, configured_path):
        path = str(configured_path).strip().strip('"\'').rstrip('/\\')
        return os.path.normpath(path if os.path.isabs(path) else os.path.join(self.root_folder, path))

    def discover(self, variable):
        """Return sorted ``(datetime, path)`` pairs for a result variable."""
        if variable not in self._period_files:
            settings = self.settings
            results = []
            pattern = os.path.join(self.output_folder, '*_%s.asc' % variable)
            for path in glob.glob(pattern):
                timestamp = self._output_date(os.path.basename(path), settings)
                if timestamp is not None:
                    results.append((timestamp, os.path.normpath(path)))
            self._period_files[variable] = tuple(sorted(results, key=lambda item: item[0]))
        return list(self._period_files[variable])

    def read_array(self, path, dtype=float):
        """Load an ASCII grid once and return the cached NumPy array."""
        key = (os.path.normcase(os.path.abspath(path)), np.dtype(dtype).str)
        if key not in self._arrays:
            array = np.loadtxt(path, dtype=dtype, skiprows=6)
            self._remember_array(key, array)
        else:
            # Put the latest accessed data at the end of the cache
            self._arrays.move_to_end(key)
        return self._arrays[key]

    def _remember_array(self, key, array):
        previous = self._arrays.pop(key, None)
        if previous is not None:
            self._array_cache_bytes -= previous.nbytes
        self._arrays[key] = array
        self._arrays.move_to_end(key)
        self._array_cache_bytes += array.nbytes
        while (self._array_cache_bytes > self.max_array_cache_bytes
               and len(self._arrays) > 1):
            unused_key, unused_array = self._arrays.popitem(last=False)
            self._array_cache_bytes -= unused_array.nbytes

    def cache_info(self):
        return {
            'arrays': len(self._arrays),
            'array_bytes': self._array_cache_bytes,
            'discovered_variables': len(self._period_files),
            'aggregations': len(self._aggregations),
        }

    def read_input_array(self, filename, dtype=float):
        return self.read_array(os.path.join(self.input_folder, filename), dtype)

    def temporal_result_periods(self, variable, aggregation='native', days=None,
                                feedback=None):
        """Return dated raw or proportionally aggregated raster result periods."""
        source_periods = self._native_result_periods(variable)
        if aggregation == 'native':
            return source_periods
        targets = self._target_periods(source_periods, aggregation, days)
        results = []
        nodata = -9999
        for target_index, target in enumerate(targets):
            cache_key = (
                'temporal_result', variable, aggregation, days,
                target['start'], target['end'])
            if cache_key in self._arrays:
                values = self._arrays[cache_key]
                self._arrays.move_to_end(cache_key)
            else:
                values = None
                valid_any = None
                for source in source_periods:
                    overlap_start = max(target['start'], source['start'])
                    overlap_end = min(target['end'], source['end'])
                    if overlap_end <= overlap_start:
                        continue
                    source_values = self.read_array(source['path'], float)
                    if values is None:
                        values = np.zeros(source_values.shape, dtype=float)
                        valid_any = np.zeros(source_values.shape, dtype=bool)
                    fraction = ((overlap_end - overlap_start).total_seconds() /
                                (source['end'] - source['start']).total_seconds())
                    valid = np.logical_and(
                        source_values != nodata, np.isfinite(source_values))
                    values[valid] += source_values[valid] * fraction
                    valid_any[valid] = True
                if values is None:
                    continue
                values[~valid_any] = nodata
                self._remember_array(cache_key, values)
            result = dict(target)
            result['timestamp'] = target['end'] - timedelta(days=1)
            result['values'] = values
            result['path'] = None
            results.append(result)
            if feedback is not None and targets:
                feedback.setProgress(100.0 * (target_index + 1) / len(targets))
        return results

    def period_values(self, period):
        """Return an array for a native or aggregated result period."""
        if period.get('values') is not None:
            return period['values']
        return self.read_array(period['path'], float)

    def _native_result_periods(self, variable):
        files = self.discover(variable)
        settings = self.settings
        periods = []
        previous_end_by_year = {}
        for timestamp, path in files:
            if settings['monthlyflag']:
                start = datetime(timestamp.year, timestamp.month, 1)
                end = (datetime(timestamp.year + (timestamp.month == 12),
                                timestamp.month % 12 + 1, 1))
            else:
                end = timestamp + timedelta(days=1)
                start = previous_end_by_year.get(timestamp.year)
                if start is None:
                    start = (datetime(timestamp.year, 1, 1) +
                             timedelta(days=settings['startdate'] - 1))
                if start >= end:
                    start = end - timedelta(days=settings['deltadate'])
                previous_end_by_year[timestamp.year] = end
            periods.append({
                'start': start, 'end': end, 'timestamp': timestamp,
                'path': path, 'values': None,
            })
        return periods

    @staticmethod
    def _target_periods(source_periods, aggregation, days):
        if not source_periods:
            return []
        simulation_start = source_periods[0]['start']
        simulation_end = source_periods[-1]['end']
        if aggregation == 'total':
            return [{'start': simulation_start, 'end': simulation_end}]
        targets = []
        if aggregation == 'days':
            if not days or days < 1:
                raise ValueError('A positive number of days is required.')
            cursor = simulation_start
            while cursor < simulation_end:
                end = min(cursor + timedelta(days=days), simulation_end)
                targets.append({'start': cursor, 'end': end})
                cursor = end
            return targets
        if aggregation == 'monthly':
            cursor = datetime(simulation_start.year, simulation_start.month, 1)
            advance = lambda value: datetime(
                value.year + (value.month == 12), value.month % 12 + 1, 1)
        elif aggregation == 'yearly':
            cursor = datetime(simulation_start.year, 1, 1)
            advance = lambda value: datetime(value.year + 1, 1, 1)
        elif aggregation == 'weekly':
            cursor = (simulation_start - timedelta(days=simulation_start.weekday())).replace(
                hour=0, minute=0, second=0, microsecond=0)
            advance = lambda value: value + timedelta(days=7)
        else:
            raise ValueError('Unsupported temporal aggregation: %s' % aggregation)
        while cursor < simulation_end:
            next_cursor = advance(cursor)
            start = max(cursor, simulation_start)
            end = min(next_cursor, simulation_end)
            if end > start:
                targets.append({'start': start, 'end': end})
            cursor = next_cursor
        return targets

    def aggregate_raster_groups(self, variable, grouping, statistic='_mean',
                                temporal_aggregation='native', temporal_days=None,
                                feedback=None):
        """Aggregate a result variable over a predefined grouping raster."""
        statistic = statistic if statistic.startswith('_') else '_' + statistic
        cache_key = ('raster_groups', variable, grouping, statistic,
                     temporal_aggregation, temporal_days)
        if cache_key in self._aggregations:
            if feedback is not None:
                feedback.setProgress(100.0)
            return self._aggregations[cache_key].copy()

        functions = {
            '_count': lambda values, weights: values.size,
            '_sum': lambda values, weights: np.sum(values),
            '_mean': lambda values, weights: np.mean(values),
            '_area_weighted_mean': lambda values, weights: np.average(values, weights=weights),
            '_median': lambda values, weights: np.median(values),
            '_stdev': lambda values, weights: np.std(values),
            '_min': lambda values, weights: np.min(values),
            '_max': lambda values, weights: np.max(values),
            '_range': lambda values, weights: np.ptp(values),
            '_variance': lambda values, weights: np.var(values),
        }
        if statistic not in functions:
            raise ValueError('Unsupported aggregation statistic: %s' % statistic)

        area_grid = self._area_grid()
        periods = self.temporal_result_periods(
            variable, temporal_aggregation, temporal_days, feedback)
        rows = []
        group_cache = {}
        nodata = -9999
        for file_index, period in enumerate(periods):
            timestamp = period['timestamp']
            group_filename = self._group_filename(grouping, timestamp.year)
            if group_filename not in group_cache:
                group_cache[group_filename] = self.read_input_array(group_filename, np.int64)
            groups = group_cache[group_filename]
            values = self.period_values(period)
            if groups.shape != values.shape or area_grid.shape != values.shape:
                raise ValueError('Grouping, area and result rasters must have matching dimensions.')

            valid = np.logical_and.reduce((
                groups != nodata, values != nodata, np.isfinite(values),
                area_grid != nodata, np.isfinite(area_grid)))
            for group_value in np.unique(groups[valid]):
                group_mask = groups == group_value
                value_mask = np.logical_and(valid, group_mask)
                selected_values = values[value_mask]
                selected_weights = area_grid[value_mask]
                if selected_values.size == 0:
                    continue
                if (statistic == '_area_weighted_mean'
                        and np.sum(selected_weights) == 0):
                    continue
                group_area_mask = np.logical_and.reduce((
                    group_mask, area_grid != nodata, np.isfinite(area_grid)))
                rows.append({
                    'timestamp': timestamp,
                    'group_value': int(group_value),
                    'group_label': str(int(group_value)),
                    'group_area': float(np.sum(area_grid[group_area_mask])),
                    'stat_value': float(functions[statistic](selected_values, selected_weights)),
                    'element_count': int(selected_values.size),
                })
            if feedback is not None and periods:
                feedback.setProgress(100.0 * (file_index + 1) / len(periods))

        columns = ('timestamp', 'group_value', 'group_label', 'group_area', 'stat_value', 'element_count')
        self._aggregations[cache_key] = pd.DataFrame(rows, columns=columns)
        return self._aggregations[cache_key].copy()

    def aggregate_irrigation_units(self, variable, feedback=None):
        """Return area-weighted means by irrigation unit and output date."""
        grouped = self.aggregate_raster_groups(
            variable, 'irr_units', '_area_weighted_mean', feedback=feedback)
        result = grouped.rename(columns={
            'group_value': 'group_id', 'stat_value': 'value', 'element_count': 'cell_count',
        }).drop(columns=['group_label', 'group_area'])
        if result.empty:
            result['timestamp'] = pd.Series(dtype=str)
        else:
            result['timestamp'] = pd.to_datetime(result['timestamp']).dt.strftime('%Y-%m-%d')
        return result

    def _area_grid(self):
        area_path = os.path.join(self.input_folder, 'shapearea.asc')
        if os.path.isfile(area_path):
            return self.read_input_array('shapearea.asc', float)
        domain_path = os.path.join(self.input_folder, 'domain.asc')
        with open(domain_path, encoding='utf-8') as stream:
            header = [stream.readline().split() for unusedLine in range(6)]
        cell_size = float(next(parts[1] for parts in header if parts[0].casefold() == 'cellsize'))
        return np.full(self.read_input_array('domain.asc').shape, cell_size * cell_size, dtype=float)

    @staticmethod
    def _group_filename(grouping, year):
        static = {'irr_units': 'irr_units.asc', 'soilid': 'soilid.asc'}
        temporal = {'irr_meth': 'irr_meth_%s.asc', 'soiluse': 'soiluse_%s.asc'}
        if grouping in static:
            return static[grouping]
        if grouping in temporal:
            return temporal[grouping] % year
        raise ValueError('Unsupported grouping raster: %s' % grouping)

    @staticmethod
    def _output_date(filename, settings):
        monthly = settings['monthlyflag']
        match = (_MONTH_RE if monthly else _STEP_RE).match(filename)
        if not match:
            return None
        year = int(match.group('year'))
        step = int(match.group('step'))
        if monthly:
            next_month = datetime(year + (step == 12), step % 12 + 1, 1)
            return next_month - timedelta(days=1)
        result = datetime(year, 1, 1) + timedelta(days=settings['startdate'] + step * settings['deltadate'] - 2)
        return min(result, datetime(year, 12, 31))
