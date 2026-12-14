# -*- coding: utf-8 -*-

import glob
import os
from datetime import datetime, timedelta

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
	QgsProcessingParameterString,
	QgsProcessingOutputMultipleLayers,
	QgsProcessingUtils,
	QgsWkbTypes,
)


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
	CREATEMAP = 'CREATE_MAP'
	OUTPUTTABLE = 'OUTPUT_TABLE'
	OUTPUTMAP = 'OUTPUT_MAP'
	OUTPUTRASTERMAPS = 'OUTPUT_RASTER_MAPS'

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
			[self.tr('As simulated')]))
		self.addParameter(QgsProcessingParameterBoolean(
			self.CREATEMAP, self.tr('Also create a temporal map layer'), False))
		self.addParameter(QgsProcessingParameterFeatureSink(
			self.OUTPUTTABLE, self.tr('Output statistics table'), QgsProcessing.TypeVector))
		self.addParameter(QgsProcessingParameterFeatureSink(
			self.OUTPUTMAP, self.tr('Output temporal map'), QgsProcessing.TypeVectorPolygon,
			optional=True, createByDefault=False))
		self.addOutput(QgsProcessingOutputMultipleLayers(
			self.OUTPUTRASTERMAPS, self.tr('Output temporal raster maps')))

	def processAlgorithm(self, parameters, context, feedback):
		vectorMode = self.parameterAsBoolean(parameters, self.VECTORMODE, context)
		if vectorMode:
			return self._analyzeVector(parameters, context, feedback)
		return self._analyzeGrid(parameters, context, feedback)

	def _analyzeGrid(self, parameters, context, feedback):
		groupSource = self.parameterAsString(parameters, self.GROUPSOURCE, context)
		common = {
			'IDRAGRA_FILE': self.parameterAsFile(parameters, self.IDRAGRAFILE, context),
			'AGGR_VAR': self.parameterAsEnum(parameters, self.RESVAR, context),
			'AGGR_FUN': self.parameterAsEnum(parameters, self.AGGRFUN, context),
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
			return result

		common['AGGR_LAY'] = groupSource
		result = processing.run(
			'idragratools:IdragraGroupStatsByRaster', common, context=context,
			feedback=feedback, is_child_algorithm=True)
		result['OUTPUT_MAP'] = None
		result[self.OUTPUTRASTERMAPS] = []
		if self.parameterAsBoolean(parameters, self.CREATEMAP, context):
			result[self.OUTPUTRASTERMAPS] = self._createGridMaps(
				parameters, context, feedback, result['OUTPUT_TABLE'], groupSource)
		return result

	def _createGridMaps(self, parameters, context, feedback, tableReference, groupSource):
		idragraFile = self.parameterAsFile(parameters, self.IDRAGRAFILE, context)
		settings = self._readSettings(idragraFile)
		root = os.path.dirname(idragraFile)
		inputFolder = os.path.normpath(os.path.join(root, settings.get('inputpath', 'geodata')))
		variable = list(self.STEPNAME.keys())[
			self.parameterAsEnum(parameters, self.RESVAR, context)][4:]
		periodFiles = self._discoverPeriodFiles(
			os.path.normpath(os.path.join(root, settings['outputpath'])), variable, settings)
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

		staticFiles = {'irr_units': 'irr_units.asc', 'soilid': 'soilid.asc'}
		temporalFiles = {'irr_meth': 'irr_meth_%s.asc', 'soiluse': 'soiluse_%s.asc'}
		outputs = []
		for index, (timestamp, unusedResultPath) in enumerate(periodFiles):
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

			outputPath = QgsProcessingUtils.generateTempFilename(
				'%s_%s_%s.tif' % (variable, groupSource, dateKey))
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
			outputs.append(outputPath)
			feedback.setProgress(100.0 * (index + 1) / len(periodFiles))
		return outputs

	def _analyzeVector(self, parameters, context, feedback):
		idragraFile = self.parameterAsFile(parameters, self.IDRAGRAFILE, context)
		domainLayer = self.parameterAsVectorLayer(parameters, self.DOMAINLAY, context)
		if domainLayer is None:
			raise RuntimeError(self.tr('A simulation domain layer is required in vector mode.'))

		varIndex = self.parameterAsEnum(parameters, self.RESVAR, context)
		variable = list(self.STEPNAME.keys())[varIndex][4:]
		settings = self._readSettings(idragraFile)
		root = os.path.dirname(idragraFile)
		outputFolder = os.path.normpath(os.path.join(root, settings['outputpath']))
		files = self._discoverPeriodFiles(outputFolder, variable, settings)
		if not files:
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

		for fileIndex, (timestamp, filePath) in enumerate(files):
			feedback.pushInfo(self.tr('Reading %s') % filePath)
			values = np.loadtxt(filePath, dtype=float, skiprows=6).reshape(-1)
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
					mapFeature.setGeometry(QgsGeometry.collectGeometry(group['geometries']))
					mapSink.addFeature(mapFeature, QgsFeatureSink.FastInsert)

			feedback.setProgress(100.0 * (fileIndex + 1) / len(files))

		return {'OUTPUT_TABLE': tableId, 'OUTPUT_MAP': mapId, self.OUTPUTRASTERMAPS: []}

	def _readSettings(self, filename):
		settings = {
			'inputpath': 'geodata', 'outputpath': 'simout', 'monthlyflag': True,
			'startdate': 1, 'deltadate': 366,
		}
		with open(filename, 'r') as stream:
			for line in stream:
				parts = line.replace(' ', '').strip().split('=', 1)
				if len(parts) != 2:
					continue
				key, value = parts[0].lower(), parts[1]
				if key in ('inputpath', 'outputpath'):
					settings[key] = value
				elif key == 'monthlyflag':
					settings[key] = value.upper() != 'F'
				elif key in ('startdate', 'deltadate'):
					settings[key] = int(value)
		return settings

	def _discoverPeriodFiles(self, folder, variable, settings):
		result = []
		for filePath in glob.glob(os.path.join(folder, '*_%s.asc' % variable)):
			name = os.path.basename(filePath)
			try:
				year = int(name[:4])
				if '_month' in name:
					start = name.index('_month') + len('_month')
					month = int(name[start:name.index('_', start)])
					if month == 12:
						timestamp = datetime(year + 1, 1, 1) - timedelta(days=1)
					else:
						timestamp = datetime(year, month + 1, 1) - timedelta(days=1)
				elif '_step' in name:
					start = name.index('_step') + len('_step')
					step = int(name[start:name.index('_', start)])
					timestamp = datetime(year, 1, 1) + timedelta(
						days=settings['startdate'] + step * settings['deltadate'] - 2)
					timestamp = min(timestamp, datetime(year, 12, 31))
				else:
					continue
			except (ValueError, IndexError):
				continue
			result.append((timestamp, filePath))
		return sorted(result, key=lambda item: item[0])
