# -*- coding: utf-8 -*-
"""QGIS presentation of numerical simulation-analysis outputs."""

import json
from datetime import datetime

from qgis.PyQt.QtCore import QDate, QDateTime, QTime, QTimer, Qt
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import QDateTimeEdit, QDockWidget
from qgis.core import (Qgis, QgsColorRampShader, QgsDateTimeRange, QgsGradientColorRamp, QgsInterval, QgsLayerTreeLayer,
                       QgsProject, QgsRasterLayer, QgsRasterShader, QgsSingleBandPseudoColorRenderer)

from ..qt_compat import QAction
from .make_color_ramp import replaceColorRamp

# Turns model outputs into QGIS layers (maps or tables) handling naming, styling, and temporal navigation
class AnalysisOutputVisualizer:

    def __init__(self, plugin):
        self.plugin = plugin
        self.iface = plugin.iface
        self.canvas = plugin.canvas

    # Entry point: load the analysis outputs into a QGIS layer
    def load(self, data, selection, vector_mode):
        group_index, group = self.plugin.getGroupIndex(
            self.plugin.tr('Analysis'), True)
        base_name = self._base_name(selection, vector_mode)
        output_table = data.get('OUTPUT_TABLE')
        output_map = data.get('OUTPUT_MAP')
        raster_paths = data.get('OUTPUT_RASTER_MAPS', [])
        metadata = self._metadata(data.get('OUTPUT_RASTER_METADATA'))

        insertion_index = (self._map_insert_index(group)
                           if output_map or raster_paths else group_index)
        next_index = insertion_index
        if output_table:
            output_table.setName(base_name)
            output_table.setDisplayExpression('"group_label"')
            QgsProject.instance().addMapLayer(output_table, False)
            group.insertChildNode(next_index, QgsLayerTreeLayer(output_table))
            next_index += 1

        if output_map:
            output_map.setName(base_name + self.plugin.tr(' — temporal map'))
            output_map.setDisplayExpression('"group_label"')
            temporal = output_map.temporalProperties()
            temporal.setIsActive(True)
            temporal.setMode(temporal.ModeFeatureDateTimeInstantFromField)
            temporal.setStartField('timestamp')
            replaceColorRamp(
                output_map, '', fieldName='stat_value', colors=('white', 'red'))
            QgsProject.instance().addMapLayer(output_map, False)
            group.insertChildNode(next_index, QgsLayerTreeLayer(output_map))
            next_index += 1
            self._activate_temporal_navigation(output_map)

        for raster_path in raster_paths:
            layer_metadata = metadata.get(raster_path, {})
            dates = self._parse_dates(layer_metadata.get('dates', []))
            raster_layer = QgsRasterLayer(
                raster_path, base_name + self.plugin.tr(' — temporal map'), 'gdal')
            self._style_temporal_raster(
                raster_layer, layer_metadata.get('value_range'))
            if raster_layer.isValid() and dates:
                self._configure_temporal_raster(raster_layer, dates)
            QgsProject.instance().addMapLayer(raster_layer, False)
            group.insertChildNode(next_index, QgsLayerTreeLayer(raster_layer))
            next_index += 1
            self._activate_temporal_navigation(raster_layer, dates)

    def _base_name(self, selection, vector_mode):
        grouping_name = selection['selGroupName']
        if selection['selGroupField']:
            grouping_name += ' — ' + selection['selGroupField']
        variable_name = list(self.plugin.STEPNAME.values())[selection['selVarIdx']]
        if not vector_mode and selection['groupSource'] == 'cell':
            return '%s — %s' % (variable_name, grouping_name)
        if vector_mode:
            return '%s — by %s' % (variable_name, grouping_name)
        statistic_name = list(self.plugin.AGGRFUNCTIONS.values())[
            selection['selFunIdx']]
        return '%s — %s by %s' % (
            variable_name, statistic_name, grouping_name)

    @staticmethod
    def _metadata(raw_metadata):
        if not raw_metadata:
            return {}
        if isinstance(raw_metadata, dict):
            return raw_metadata
        try:
            return json.loads(raw_metadata)
        except (TypeError, ValueError):
            return {}

    @staticmethod
    def _parse_dates(values):
        dates = []
        for value in values:
            try:
                dates.append(datetime.strptime(value[:10], '%Y-%m-%d'))
            except (TypeError, ValueError):
                continue
        return dates

    def _map_insert_index(self, group):
        control_points_name = self.plugin.LYRNAME['idr_control_points']
        for index, node in enumerate(group.children()):
            layer = node.layer() if isinstance(node, QgsLayerTreeLayer) else None
            if layer is not None and layer.name() == control_points_name:
                return index + 1
        return 0

    @staticmethod
    def _style_temporal_raster(layer, value_range):
        if not value_range:
            return
        minimum, maximum = value_range
        if maximum <= minimum:
            maximum = minimum + max(1.0, abs(minimum) * 0.01)
        ramp = QgsGradientColorRamp(QColor(255, 245, 240), QColor('red'))
        shader_function = QgsColorRampShader(
            minimum, maximum, ramp, Qgis.ShaderInterpolationMethod.Linear,
            Qgis.ShaderClassificationMethod.EqualInterval)
        shader_function.setColorRampItemList([
            QgsColorRampShader.ColorRampItem(
                minimum + (maximum - minimum) * position,
                ramp.color(position))
            for position in (0.0, 0.25, 0.5, 0.75, 1.0)
        ])
        shader = QgsRasterShader(minimum, maximum)
        shader.setRasterShaderFunction(shader_function)
        renderer = QgsSingleBandPseudoColorRenderer(
            layer.dataProvider(), 1, shader)
        renderer.setClassificationMin(minimum)
        renderer.setClassificationMax(maximum)
        layer.setRenderer(renderer)

    @staticmethod
    def _configure_temporal_raster(layer, dates):
        temporal = layer.temporalProperties()
        temporal.setIsActive(True)
        temporal.setMode(Qgis.RasterTemporalMode.FixedRangePerBand)
        temporal.setIntervalHandlingMethod(
            Qgis.TemporalIntervalMatchMethod.MatchExactUsingStartOfRange)
        month_numbers = [date.year * 12 + date.month for date in dates]
        monthly = len(dates) > 1 and all(
            current == previous + 1
            for previous, current in zip(month_numbers, month_numbers[1:]))
        yearly = len(dates) > 1 and all(
            current.year == previous.year + 1
            for previous, current in zip(dates, dates[1:]))
        ranges = {}
        for band_index, timestamp in enumerate(dates, 1):
            if monthly:
                start = QDateTime(
                    QDate(timestamp.year, timestamp.month, 1), QTime(0, 0))
                end = start.addMonths(1)
            elif yearly:
                start = QDateTime(QDate(timestamp.year, 1, 1), QTime(0, 0))
                end = start.addYears(1)
            else:
                start = QDateTime(
                    QDate(timestamp.year, timestamp.month, timestamp.day), QTime(0, 0))
            if not monthly and not yearly and band_index < len(dates):
                following = dates[band_index]
                end = QDateTime(
                    QDate(following.year, following.month, following.day), QTime(0, 0))
            elif not monthly and not yearly and len(dates) > 1:
                end = start.addDays(max(1, (timestamp - dates[-2]).days))
            elif not monthly and not yearly:
                end = start.addDays(1)
            ranges[band_index] = QgsDateTimeRange(start, end, True, False)
        temporal.setFixedRangePerBand(ranges)

    # Loading a temporal layer automatically opens the temporal navigation panel with the correct settings
    def _activate_temporal_navigation(self, layer, dates=None):
        controller = self.canvas.temporalController()
        if dates is None:
            dates = [feature['timestamp'] for feature in layer.getFeatures()]
        normalized_dates = []
        for value in dates:
            if isinstance(value, datetime):
                normalized_dates.append((value.year, value.month, value.day))
                continue
            if isinstance(value, QDateTime):
                value = value.date()
            if not isinstance(value, QDate):
                value = QDate.fromString(str(value)[:10], 'yyyy-MM-dd')
            if value.isValid():
                normalized_dates.append((value.year(), value.month(), value.day()))
        dates = sorted(set(normalized_dates))
        display_format = 'yyyy-MM-dd'
        extent_start = (QDateTime(QDate(*dates[0]), QTime(0, 0))
                        if dates else None)
        extent_end = (QDateTime(QDate(*dates[-1]), QTime(23, 59, 59))
                      if dates else None)
        if len(dates) > 1 and controller is not None:
            month_numbers = [year * 12 + month for year, month, day in dates]
            if all(current == previous + 1
                   for previous, current in zip(month_numbers, month_numbers[1:])):
                display_format = 'MMMM yyyy'
                extent_start = QDateTime(
                    QDate(dates[0][0], dates[0][1], 1), QTime(0, 0))
                extent_end = QDateTime(
                    QDate(dates[-1][0], dates[-1][1], 1),
                    QTime(0, 0))
                controller.setFrameDuration(QgsInterval(1, Qgis.TemporalUnit.Months))
            elif all(current[0] == previous[0] + 1
                     for previous, current in zip(dates, dates[1:])):
                display_format = 'yyyy'
                extent_start = QDateTime(
                    QDate(dates[0][0], 1, 1), QTime(0, 0))
                extent_end = QDateTime(
                    QDate(dates[-1][0], 1, 1), QTime(0, 0))
                controller.setFrameDuration(QgsInterval(1, Qgis.TemporalUnit.Years))
            else:
                q_dates = [QDate(year, month, day) for year, month, day in dates]
                steps = [previous.daysTo(current)
                         for previous, current in zip(q_dates, q_dates[1:])]
                if steps and min(steps) > 0:
                    controller.setFrameDuration(
                        QgsInterval(min(steps), Qgis.TemporalUnit.Days))
        if dates and controller is not None:
            controller.setTemporalExtents(QgsDateTimeRange(
                extent_start, extent_end, True, False))
            controller.setCurrentFrameNumber(0)
        if len(dates) > 1 and controller is not None:
            controller.setNavigationMode(Qgis.TemporalNavigationMode.Animated)
        action = self.iface.mainWindow().findChild(
            QAction, 'mActionTemporalController')
        if action is not None and (not action.isCheckable() or not action.isChecked()):
            action.trigger()
        QTimer.singleShot(
            0, lambda selected_format=display_format:
            self._compact_temporal_controller(selected_format))

    # Opens the temporal controller panel and makes it as thin as possible
    def _compact_temporal_controller(self, display_format):
        main_window = self.iface.mainWindow()
        for dock in main_window.findChildren(QDockWidget):
            identity = '%s %s' % (dock.objectName(), dock.windowTitle())
            if 'temporal' not in identity.lower() or not dock.isVisible():
                continue
            for editor in dock.findChildren(QDateTimeEdit):
                editor.setDisplayFormat(display_format)
            dock.setMinimumHeight(0)
            target_height = max(1, dock.minimumSizeHint().height())
            main_window.resizeDocks([dock], [target_height], Qt.Vertical)
            break

