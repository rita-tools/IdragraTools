# -*- coding: utf-8 -*-

import json
import os

import numpy as np
import processing
import qgis
from osgeo import gdal
from qgis.PyQt.QtCore import QCoreApplication, QDate, QVariant
from qgis.PyQt.QtGui import QIcon
from qgis.core import (
	QgsCoordinateReferenceSystem,
	QgsFeature,
	QgsFeatureSink,
	QgsField,
	QgsFields,
	QgsGeometry,
	QgsProcessing,
	QgsProcessingAlgorithm,
	QgsProcessingParameterBoolean,
	QgsProcessingParameterEnum,
	QgsProcessingParameterFeatureSink,
	QgsProcessingParameterFeatureSource,
	QgsProcessingParameterField,
	QgsProcessingParameterFile,
	QgsProcessingParameterNumber,
	QgsProcessingParameterString,
	QgsProcessingOutputMultipleLayers,
	QgsProcessingOutputString,
	QgsProcessingUtils,
	QgsWkbTypes,
)

from ..tools.raster_display_metadata import raster_value_range


class IdragraAnalyzeOutputs(QgsProcessingAlgorithm):
	"""Unified analysis entry point for grid and vector simulation outputs."""

	IDRAGRAFILE = 'IDRAGRA_FILE'
	VECTORMODE = 'VECTOR_MODE'
	DOMAINLAY = 'DOMAIN_LAY'
	RESVAR = 'RES_VAR'
	GROUPSOURCE = 'GROUP_SOURCE'
	CUSTOMLAY = 'CUSTOM_LAYER'
	CUSTOMFIELD = 'CUSTOM_FIELD'
	MERGE = 'MERGE'
	AGGRFUN = 'AGGR_FUN'
	TEMPORALAGGR = 'TEMPORAL_AGGR'
	TEMPORALDAYS = 'TEMPORAL_DAYS'
	CREATEMAP = 'CREATE_MAP'
	OUTPUTTABLE = 'OUTPUT_TABLE'
	OUTPUTMAP = 'OUTPUT_MAP'
	OUTPUTRASTERMAPS = 'OUTPUT_RASTER_MAPS'
	OUTPUTRASTERMETADATA = 'OUTPUT_RASTER_METADATA'

	def tr(self, string):
		return QCoreApplication.translate('Processing', string)

	def createInstance(self):
		return IdragraAnalyzeOutputs()

	def name(self):
		return 'IdragraAnalyzeOutputs'

	def displayName(self):
		return self.tr('Analyze simulation outputs')

	def group(self):
		return self.tr('Analysis')

	def groupId(self):
		return 'IdragraAnalysis'

	def icon(self):
		return QIcon(os.path.join(os.path.dirname(__file__), 'idragra_tool.png'))

	def shortHelpString(self):
		return self.tr(
			'Creates a normalized long-format results table for either grid or vector '
			'simulations. A temporal spatial layer can optionally be created.')

	def initAlgorithm(self, config=None):
		plugin = qgis.utils.plugins['IdragraTools']
		self.STEPNAME = plugin.STEPNAME
		self.AGGRFUNCTIONS = plugin.AGGRFUNCTIONS

		self.addParameter(QgsProcessingParameterFile(
			self.IDRAGRAFILE, self.tr('IdrAgra file'),
			behavior=QgsProcessingParameterFile.Behavior.File,
			extension='txt',
			fileFilter=self.tr('IdrAgra parameters (*.txt);;All files (*.*)')))
		self.addParameter(QgsProcessingParameterBoolean(
			self.VECTORMODE, self.tr('Vector simulation'), False))
		self.addParameter(QgsProcessingParameterFeatureSource(
			self.DOMAINLAY, self.tr('Simulation domain'), [], None, True))
		self.addParameter(QgsProcessingParameterEnum(
			self.RESVAR, self.tr('Result variable'), list(self.STEPNAME.values())))
		self.addParameter(QgsProcessingParameterString(
			self.GROUPSOURCE, self.tr('Grouping source'), 'irr_units'))
		self.addParameter(QgsProcessingParameterFeatureSource(
			self.CUSTOMLAY, self.tr('Custom polygon zones'), [], None, True))
		self.addParameter(QgsProcessingParameterField(
			self.CUSTOMFIELD, self.tr('Custom grouping field'), None,
			self.CUSTOMLAY, QgsProcessingParameterField.Any, optional=True))
		self.addParameter(QgsProcessingParameterBoolean(
			self.MERGE, self.tr('Aggregate polygons with the same field value'), True))
		self.addParameter(QgsProcessingParameterEnum(
			self.AGGRFUN, self.tr('Spatial statistic'), list(self.AGGRFUNCTIONS.values())))
		self.addParameter(QgsProcessingParameterEnum(
			self.TEMPORALAGGR, self.tr('Temporal aggregation'),
			[self.tr('Native output timestep'), self.tr('Simulation total'),
			 self.tr('Yearly'), self.tr('Monthly'), self.tr('Weekly'),
			 self.tr('Every X days')]))
		self.addParameter(QgsProcessingParameterNumber(
			self.TEMPORALDAYS, self.tr('Number of days'),
			QgsProcessingParameterNumber.Integer, 30, False, 1, 3660))
		self.addParameter(QgsProcessingParameterBoolean(
			self.CREATEMAP, self.tr('Also create a temporal map layer'), False))
		self.addParameter(QgsProcessingParameterFeatureSink(
			self.OUTPUTTABLE, self.tr('Output statistics table'), QgsProcessing.TypeVector))
		self.addParameter(QgsProcessingParameterFeatureSink(
			self.OUTPUTMAP, self.tr('Output temporal map'), QgsProcessing.TypeVectorPolygon,
			optional=True, createByDefault=False))
		self.addOutput(QgsProcessingOutputMultipleLayers(
			self.OUTPUTRASTERMAPS, self.tr('Output temporal raster maps')))
		self.addOutput(QgsProcessingOutputString(
			self.OUTPUTRASTERMETADATA, self.tr('Temporal raster metadata')))

	def processAlgorithm(self, parameters, context, feedback):
		vectorMode = self.parameterAsBoolean(parameters, self.VECTORMODE, context)
		if vectorMode:
			return self._analyzeVector(parameters, context, feedback)
		return self._analyzeGrid(parameters, context, feedback)

	def _resultStore(self, idragraFile):
		return qgis.utils.plugins['IdragraTools'].simulationResultStore(idragraFile)

	def _artifacts(self):
		return qgis.utils.plugins['IdragraTools'].simulationResultArtifacts()

	@staticmethod
	def _periodMetadata(periods):
		return [{'start': period['start'].strftime('%Y-%m-%d'),
				 'end': period['end'].strftime('%Y-%m-%d')}
				for period in periods]

	@classmethod
	def _rasterMetadata(cls, path, periods, valueRange):
		periodMetadata = cls._periodMetadata(periods)
		return json.dumps({path: {
			'dates': [period['timestamp'].strftime('%Y-%m-%d') for period in periods],
			'periods': periodMetadata,
			'value_range': list(valueRange) if valueRange is not None else None,
		}, '__periods__': periodMetadata})

	def _temporalSelection(self, parameters, context):
		keys = ('native', 'total', 'yearly', 'monthly', 'weekly', 'days')
		index = self.parameterAsEnum(parameters, self.TEMPORALAGGR, context)
		return keys[index], self.parameterAsInt(parameters, self.TEMPORALDAYS, context)

	def _rasterSeries(self, store, variable, periods):
		series = []
		reference = store.discover(variable)[0][1]
		for index, period in enumerate(periods):
			path = period.get('path')
			if path is None:
				path = self._artifacts().write_raster_array(
					reference, store.period_values(period),
					'%s_%04d' % (variable, index + 1))
			series.append((period['timestamp'], path))
		return series

	def _analyzeGrid(self, parameters, context, feedback):
		groupSource = self.parameterAsString(parameters, self.GROUPSOURCE, context)
		idragraFile = self.parameterAsFile(parameters, self.IDRAGRAFILE, context)
		variable = list(self.STEPNAME.keys())[
			self.parameterAsEnum(parameters, self.RESVAR, context)]
		temporalAggregation, temporalDays = self._temporalSelection(parameters, context)
		if groupSource == 'cell':
			store = self._resultStore(idragraFile)
			periods = store.temporal_result_periods(
				variable, temporalAggregation, temporalDays, feedback)
			series = self._rasterSeries(store, variable, periods)
			artifacts = self._artifacts()
			stackPath = artifacts.build_temporal_raster_stack(
				variable, series)
			valueRange = raster_value_range(series)
			feedback.setProgress(100.0)
			return {'OUTPUT_TABLE': None, 'OUTPUT_MAP': None,
					self.OUTPUTRASTERMAPS: [stackPath],
					self.OUTPUTRASTERMETADATA: self._rasterMetadata(
						stackPath, periods, valueRange)}
		common = {
			'IDRAGRA_FILE': idragraFile,
			'AGGR_VAR': self.parameterAsEnum(parameters, self.RESVAR, context),
			'AGGR_FUN': self.parameterAsEnum(parameters, self.AGGRFUN, context),
			'TEMPORAL_AGGR': self.parameterAsEnum(parameters, self.TEMPORALAGGR, context),
			'TEMPORAL_DAYS': temporalDays,
			'OUTPUT_TABLE': parameters[self.OUTPUTTABLE],
		}
		if groupSource == 'custom':
			createMap = self.parameterAsBoolean(parameters, self.CREATEMAP, context)
			common.update({
				'AGGR_LAY': parameters.get(self.CUSTOMLAY),
				'AGGR_FLD': self.parameterAsFields(parameters, self.CUSTOMFIELD, context)[0],
				'MERGE': self.parameterAsBoolean(parameters, self.MERGE, context),
				'CREATE_MAP': createMap,
				'OUTPUT_MAP': parameters.get(self.OUTPUTMAP) if createMap else None,
			})
			result = processing.run(
				'idragratools:IdragraGroupStats', common, context=context,
				feedback=feedback, is_child_algorithm=True)
			result[self.OUTPUTRASTERMAPS] = []
			customPeriods = self._resultStore(idragraFile).temporal_result_periods(
				variable, temporalAggregation, temporalDays)
			result[self.OUTPUTRASTERMETADATA] = json.dumps({
				'__periods__': self._periodMetadata(customPeriods)})
			return result

		result = self._analyzePredefinedGrid(
			parameters, context, feedback, groupSource)
		if self.parameterAsBoolean(parameters, self.CREATEMAP, context):
			path, periods, valueRange = self._createGridMap(
				parameters, context, feedback, result['OUTPUT_TABLE'], groupSource)
			result[self.OUTPUTRASTERMAPS] = [path]
			result[self.OUTPUTRASTERMETADATA] = self._rasterMetadata(
				path, periods, valueRange)
		return result

	def _analyzePredefinedGrid(self, parameters, context, feedback, groupSource):
		idragraFile = self.parameterAsFile(parameters, self.IDRAGRAFILE, context)
		variable = list(self.STEPNAME.keys())[
			self.parameterAsEnum(parameters, self.RESVAR, context)]
		statistic = list(self.AGGRFUNCTIONS.keys())[
			self.parameterAsEnum(parameters, self.AGGRFUN, context)]
		temporalAggregation, temporalDays = self._temporalSelection(parameters, context)
		result = self._resultStore(idragraFile).aggregate_raster_groups(
			variable, groupSource, statistic, temporalAggregation, temporalDays,
			feedback)

		fields = QgsFields()
		fields.append(QgsField('timestamp', QVariant.Date))
		fields.append(QgsField('group_value', QVariant.String))
		fields.append(QgsField('group_label', QVariant.String))
		fields.append(QgsField('group_area', QVariant.Double))
		fields.append(QgsField('stat_value', QVariant.Double))
		fields.append(QgsField('element_count', QVariant.Int))
		(sink, tableId) = self.parameterAsSink(
			parameters, self.OUTPUTTABLE, context, fields,
			QgsWkbTypes.NoGeometry, QgsCoordinateReferenceSystem())
		for row in result.itertuples(index=False):
			feature = QgsFeature(fields)
			feature.setAttributes([
				QDate(row.timestamp.year, row.timestamp.month, row.timestamp.day),
				str(row.group_value), row.group_label, row.group_area,
				row.stat_value, row.element_count,
			])
			sink.addFeature(feature, QgsFeatureSink.FastInsert)
		return {'OUTPUT_TABLE': tableId, 'OUTPUT_MAP': None,
				self.OUTPUTRASTERMAPS: [], self.OUTPUTRASTERMETADATA: '{}'}

	def _createGridMap(self, parameters, context, feedback, tableReference, groupSource):
		idragraFile = self.parameterAsFile(parameters, self.IDRAGRAFILE, context)
		store = self._resultStore(idragraFile)
		inputFolder = store.input_folder
		variable = list(self.STEPNAME.keys())[
			self.parameterAsEnum(parameters, self.RESVAR, context)]
		temporalAggregation, temporalDays = self._temporalSelection(parameters, context)
		periods = store.temporal_result_periods(
			variable, temporalAggregation, temporalDays)
		if hasattr(tableReference, 'getFeatures'):
			tableLayer = tableReference
		else:
			tableLayer = (context.getMapLayer(tableReference) or
						  QgsProcessingUtils.mapLayerFromString(tableReference, context))
		if tableLayer is None:
			raise RuntimeError(self.tr('Unable to read the grouped statistics table.'))

		valuesByDate = {}
		for feature in tableLayer.getFeatures():
			dateValue = feature['timestamp']
			dateKey = dateValue.toString('yyyy-MM-dd') if hasattr(dateValue, 'toString') else str(dateValue)[:10]
			valuesByDate.setdefault(dateKey, {})[int(feature['group_value'])] = float(feature['stat_value'])
		allStatistics = [value for dateValues in valuesByDate.values()
						 for value in dateValues.values()]

		staticFiles = {'irr_units': 'irr_units.asc', 'soilid': 'soilid.asc'}
		temporalFiles = {'irr_meth': 'irr_meth_%s.asc', 'soiluse': 'soiluse_%s.asc'}
		outputs = []
		for index, period in enumerate(periods):
			timestamp = period['timestamp']
			dateKey = timestamp.strftime('%Y-%m-%d')
			if groupSource in temporalFiles:
				groupName = temporalFiles[groupSource] % timestamp.year
			else:
				groupName = staticFiles[groupSource]
			groupPath = os.path.join(inputFolder, groupName)
			source = gdal.Open(groupPath)
			if source is None:
				raise RuntimeError(self.tr('Unable to open grouping raster: %s') % groupPath)
			groups = source.GetRasterBand(1).ReadAsArray()
			mapped = np.full(groups.shape, -9999, dtype=np.float32)
			for groupValue, statistic in valuesByDate.get(dateKey, {}).items():
				mapped[groups == groupValue] = statistic

			outputPath = self._artifacts().new_path(
				'%s_%s_%s' % (variable, groupSource, dateKey), '.tif')
			destination = gdal.GetDriverByName('GTiff').Create(
				outputPath, source.RasterXSize, source.RasterYSize, 1, gdal.GDT_Float32,
				options=['COMPRESS=DEFLATE'])
			destination.SetGeoTransform(source.GetGeoTransform())
			destination.SetProjection(source.GetProjection())
			band = destination.GetRasterBand(1)
			band.SetNoDataValue(-9999)
			band.WriteArray(mapped)
			band.FlushCache()
			destination = None
			source = None
			outputs.append((timestamp, outputPath))
			feedback.setProgress(100.0 * (index + 1) / len(periods))
		stackPath = self._artifacts().build_temporal_raster_stack(variable, outputs)
		valueRange = ((min(allStatistics), max(allStatistics))
					  if allStatistics else None)
		return stackPath, periods, valueRange

	def _analyzeVector(self, parameters, context, feedback):
		idragraFile = self.parameterAsFile(parameters, self.IDRAGRAFILE, context)
		domainLayer = self.parameterAsVectorLayer(parameters, self.DOMAINLAY, context)
		if domainLayer is None:
			raise RuntimeError(self.tr('A simulation domain layer is required in vector mode.'))

		varIndex = self.parameterAsEnum(parameters, self.RESVAR, context)
		variable = list(self.STEPNAME.keys())[varIndex]
		store = self._resultStore(idragraFile)
		temporalAggregation, temporalDays = self._temporalSelection(parameters, context)
		periods = store.temporal_result_periods(
			variable, temporalAggregation, temporalDays, feedback)
		if not periods:
			raise RuntimeError(self.tr('No output files were found for %s.') % variable)

		fields = QgsFields()
		fields.append(QgsField('timestamp', QVariant.Date))
		fields.append(QgsField('group_value', QVariant.String))
		fields.append(QgsField('group_label', QVariant.String))
		fields.append(QgsField('group_area', QVariant.Double))
		fields.append(QgsField('stat_value', QVariant.Double))
		fields.append(QgsField('element_count', QVariant.Int))
		(tableSink, tableId) = self.parameterAsSink(
			parameters, self.OUTPUTTABLE, context, fields,
			QgsWkbTypes.NoGeometry, QgsCoordinateReferenceSystem())

		createMap = self.parameterAsBoolean(parameters, self.CREATEMAP, context)
		mapSink = None
		mapId = None
		if createMap:
			mapWkbType = QgsWkbTypes.multiType(domainLayer.wkbType())
			(mapSink, mapId) = self.parameterAsSink(
				parameters, self.OUTPUTMAP, context, fields,
				mapWkbType, domainLayer.sourceCrs())

		domainFeatures = list(domainLayer.getFeatures())
		idField = 'id' if domainLayer.fields().indexOf('id') >= 0 else None
		nameField = 'name' if domainLayer.fields().indexOf('name') >= 0 else None
		areaField = 'area_m2' if domainLayer.fields().indexOf('area_m2') >= 0 else None
		groupSource = self.parameterAsString(parameters, self.GROUPSOURCE, context)
		if groupSource != 'feature' and domainLayer.fields().indexOf(groupSource) < 0:
			raise RuntimeError(self.tr(
				'The vector simulation domain does not contain the grouping field "%s".') %
				groupSource)

		groups = {}
		for featureIndex, feature in enumerate(domainFeatures):
			if groupSource == 'feature':
				groupValue = feature[idField] if idField else feature.id()
				groupLabel = feature[nameField] if nameField else groupValue
			else:
				groupValue = feature[groupSource]
				groupLabel = groupValue
			groupKey = str(groupValue)
			area = float(feature[areaField]) if areaField and feature[areaField] is not None else feature.geometry().area()
			group = groups.setdefault(groupKey, {
				'label': str(groupLabel), 'indices': [], 'areas': [], 'geometries': []})
			group['indices'].append(featureIndex)
			group['areas'].append(area)
			if createMap:
				group['geometries'].append(feature.geometry())
		if createMap:
			for group in groups.values():
				group['geometry'] = QgsGeometry.collectGeometry(group.pop('geometries'))

		statistic = list(self.AGGRFUNCTIONS.keys())[
			self.parameterAsEnum(parameters, self.AGGRFUN, context)]
		if groupSource != 'feature' and statistic == '_sum':
			raise RuntimeError(self.tr(
				'Sum is not yet available for grouped vector outputs. Use mean or another statistic.'))

		def groupedStatistic(values, weights):
			if statistic == '_count':
				return float(values.size)
			if statistic == '_mean':
				return float(np.average(values, weights=weights))
			if statistic == '_median':
				return float(np.median(values))
			if statistic == '_stdev':
				mean = np.average(values, weights=weights)
				return float(np.sqrt(np.average((values - mean) ** 2, weights=weights)))
			if statistic == '_variance':
				mean = np.average(values, weights=weights)
				return float(np.average((values - mean) ** 2, weights=weights))
			if statistic == '_min':
				return float(np.min(values))
			if statistic == '_max':
				return float(np.max(values))
			if statistic == '_range':
				return float(np.ptp(values))
			raise RuntimeError(self.tr('Unsupported vector statistic: %s') % statistic)

		feedback.pushInfo(self.tr('Gathering %s for each time step...') % self.STEPNAME[variable])
		for fileIndex, period in enumerate(periods):
			timestamp = period['timestamp']
			filePath = period.get('path') or self.tr('aggregated period')
			values = store.period_values(period).reshape(-1)
			if values.size != len(domainFeatures):
				raise RuntimeError(self.tr(
					'Output %s contains %s values, but the domain contains %s features. '
					'The positional feature mapping cannot be guaranteed.') %
					(filePath, values.size, len(domainFeatures)))

			qgisDate = QDate(timestamp.year, timestamp.month, timestamp.day)
			for groupValue, group in groups.items():
				indices = np.asarray(group['indices'], dtype=int)
				groupValues = values[indices]
				groupAreas = np.asarray(group['areas'], dtype=float)
				valid = np.logical_and(groupValues != -9999, np.isfinite(groupValues))
				if not np.any(valid):
					continue
				validValues = groupValues[valid]
				validAreas = groupAreas[valid]
				if groupSource == 'feature':
					statValue = float(validValues[0])
				else:
					statValue = groupedStatistic(validValues, validAreas)
				attributes = [qgisDate, groupValue, group['label'], float(np.sum(groupAreas)),
							  statValue, int(validValues.size)]
				tableFeature = QgsFeature(fields)
				tableFeature.setAttributes(attributes)
				tableSink.addFeature(tableFeature, QgsFeatureSink.FastInsert)
				if mapSink is not None:
					mapFeature = QgsFeature(fields)
					mapFeature.setAttributes(attributes)
					mapFeature.setGeometry(group['geometry'])
					mapSink.addFeature(mapFeature, QgsFeatureSink.FastInsert)

			feedback.setProgress(100.0 * (fileIndex + 1) / len(periods))

		return {'OUTPUT_TABLE': tableId, 'OUTPUT_MAP': mapId,
				self.OUTPUTRASTERMAPS: [],
				self.OUTPUTRASTERMETADATA: json.dumps({
					'__periods__': self._periodMetadata(periods)})}
