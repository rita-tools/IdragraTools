# -*- coding: utf-8 -*-

"""
/***************************************************************************
 IdrAgraTools
 A QGIS plugin to manage water demand simulation with IdrAgra model
 The plugin shares user interfaces and tools to manage water in irrigation districts
-------------------
		begin				: 2020-12-01
		copyright			: (C) 2020 by Enrico A. Chiaradia
		email				    : enrico.chiaradia@unimi.it
 ***************************************************************************/

/***************************************************************************
 *																		   *
 *   This program is free software; you can redistribute it and/or modify  *
 *   it under the terms of the GNU General Public License as published by  *
 *   the Free Software Foundation; either version 2 of the License, or	   *
 *   (at your option) any later version.								   *
 *																		   *
 ***************************************************************************/
"""
__author__ = 'Enrico A. Chiaradia'
__date__ = '2020-12-01'
__copyright__ = '(C) 2020 by Enrico A. Chiaradia'

# This will get replaced with a git SHA1 when you do a git archive

__revision__ = '$Format:%H$'

import glob
import qgis
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtCore import QCoreApplication, QDate, QVariant
from qgis.core import (QgsProcessing,
					   QgsProcessingFeedback,
					   QgsFeatureSink,
					   QgsProcessingAlgorithm,
					   QgsProcessingParameterFeatureSource,
					   QgsProcessingParameterFeatureSink,
					   QgsProcessingParameterEnum,
					   QgsProcessingParameterNumber,
					   QgsProcessingParameterFile,
					   QgsProcessingParameterBoolean,
					   QgsProcessingParameterField,
					   QgsFields,
					   QgsField,
					   QgsVectorLayer, QgsProcessingMultiStepFeedback, QgsFeatureRequest,
					   QgsFeature, QgsProcessingUtils, QgsWkbTypes,
					   QgsCoordinateReferenceSystem)
import processing
from datetime import datetime,timedelta
import os

class IdragraGroupStats(QgsProcessingAlgorithm):
	"""
	This is an example algorithm that takes a vector layer and
	creates a new identical one.

	It is meant to be used as an example of how to create your own
	algorithms and explain methods and variables used to do it. An
	algorithm like this will be available in all elements, and there
	is not need for additional work.

	All Processing algorithms should extend the QgsProcessingAlgorithm
	class.
	"""

	# Constants used to refer to parameters and outputs. They will be
	# used when calling the algorithm from another algorithm, or when
	# calling from the QGIS console.
	
	IDRAGRAFILE= 'IDRAGRA_FILE'
	AGGRLAY = 'AGGR_LAY'
	MERGE = 'MERGE'
	AGGRFLD = 'AGGR_FLD'
	AGGRVAR = 'AGGR_VAR'
	AGGRFUN = 'AGGR_FUN'
	TEMPORALAGGR = 'TEMPORAL_AGGR'
	TEMPORALDAYS = 'TEMPORAL_DAYS'
	OUTPUTTABLE = 'OUTPUT_TABLE'
	CREATEMAP = 'CREATE_MAP'
	OUTPUTMAP = 'OUTPUT_MAP'
	FEEDBACK: QgsProcessingFeedback

	def __init__(self):
		super().__init__()


	def tr(self, string):
		"""
		Returns a translatable string with the self.tr() function.
		"""
		return QCoreApplication.translate('Processing', string)

	def createInstance(self):
		return IdragraGroupStats()

	def name(self):
		"""
		Returns the algorithm name, used for identifying the algorithm. This
		string should be fixed for the algorithm, and must not be localised.
		The name should be unique within each provider. Names should contain
		lowercase alphanumeric characters only and no spaces or other
		formatting characters.
		"""
		return 'IdragraGroupStats'

	def displayName(self):
		"""
		Returns the translated algorithm name, which should be used for any
		user-visible display of the algorithm name.
		"""
		return self.tr('Make statistics by group')

	def flags(self):
		return super().flags() | QgsProcessingAlgorithm.FlagHideFromToolbox

	def group(self):
		"""
		Returns the name of the group this algorithm belongs to. This string
		should be localised.
		"""
		return self.tr('Analysis')

	def groupId(self):
		"""
		Returns the unique ID of the group this algorithm belongs to. This
		string should be fixed for the algorithm, and must not be localised.
		The group id should be unique within each provider. Group id should
		contain lowercase alphanumeric characters only and no spaces or other
		formatting characters.
		"""
		return 'IdragraAnalysis'

	def shortHelpString(self):
		"""
		Returns a localised short helper string for the algorithm. This string
		should provide a basic description about what the algorithm does and the
		parameters and outputs associated with it..
		"""

		helpStr = """
						The algorithm calculate the selected statistic function of the selected variable. 
						<b>Parameters:</b>
						IdrAgra file: the parameters file used for the IdrAgra simulation (*.txt) [IDRAGRA_FILE]
						Aggregation map: the vector layer that define aggregation areas [AGGR_LAY]
						Aggregate polygons: collect shapes by field value [MERGE]
						Aggregation field: the field that define aggregation groups [AGGR_FLD]
						Aggregation variable: the variable to be aggregated [AGGR_VAR]
						Aggregation function: the function to be used for aggregation [AGGR_FUN]
						Distribution function: the function to be used for daily distribution over the perod [DISTR_FUN]
						Output table: the resultant non-spatial table [OUTPUT_TABLE]
						Create temporal map: duplicate group geometries for every output date [CREATE_MAP]
						Output temporal map: optional spatial result [OUTPUT_MAP]
						"""
		
		return self.tr(helpStr)

	def icon(self):
		self.alg_dir = os.path.dirname(__file__)
		icon = QIcon(os.path.join(self.alg_dir, 'idragra_tool.png'))
		return icon

	def initAlgorithm(self, config=None):
		"""
		Here we define the inputs and output of the algorithm, along
		with some other properties.
		"""
		self.STEPNAME = qgis.utils.plugins['IdrAgraTools'].STEPNAME
		self.GROUPBY =  qgis.utils.plugins['IdrAgraTools'].GROUPBY

		self.AGGRFUNCTIONS = qgis.utils.plugins['IdrAgraTools'].AGGRFUNCTIONS

		self.TIMESTEP = qgis.utils.plugins['IdrAgraTools'].TIMESTEP

		#### PARAMETERS ####

		self.addParameter(QgsProcessingParameterFile(self.IDRAGRAFILE, self.tr('IdrAgra file'),
													  QgsProcessingParameterFile.Behavior.File,'*.*','',False,
													  'IdrAgra pars file (*.txt);;All files (*.*)'))
	
		self.addParameter(QgsProcessingParameterFeatureSource(self.AGGRLAY, self.tr('Aggregation map'),
															  [], None, True))

		self.addParameter(QgsProcessingParameterBoolean(self.MERGE, self.tr('Merge'),
														True, True))

		self.addParameter(QgsProcessingParameterField(self.AGGRFLD, self.tr('Aggregation field'), 'fid', self.AGGRLAY,
													  QgsProcessingParameterField.Any))

		self.addParameter(QgsProcessingParameterEnum(self.AGGRVAR, self.tr('Aggregation variable'),
													 list(self.STEPNAME.values())))

		self.addParameter(QgsProcessingParameterEnum(self.AGGRFUN, self.tr('Aggregation function'),
													 list(self.AGGRFUNCTIONS.values())))
		self.addParameter(QgsProcessingParameterEnum(
			self.TEMPORALAGGR, self.tr('Temporal aggregation'),
			[self.tr('Native output timestep'), self.tr('Simulation total'), self.tr('Yearly'),
			 self.tr('Monthly'), self.tr('Weekly'), self.tr('Every X days')]))
		self.addParameter(QgsProcessingParameterNumber(
			self.TEMPORALDAYS, self.tr('Number of days'),
			QgsProcessingParameterNumber.Integer, 30, False, 1, 3660))


		self.addParameter(QgsProcessingParameterFeatureSink(
			self.OUTPUTTABLE, self.tr('Output statistics table'), QgsProcessing.TypeVector))
		self.addParameter(QgsProcessingParameterBoolean(
			self.CREATEMAP, self.tr('Also create a temporal map layer'), False))
		self.addParameter(QgsProcessingParameterFeatureSink(
			self.OUTPUTMAP, self.tr('Output temporal map'), QgsProcessing.TypeVectorPolygon,
			optional=True, createByDefault=False))

	def processAlgorithm(self, parameters, context, feedback):
		"""
		Here is where the processing itself takes place.
		"""
		self.FEEDBACK = feedback
		# get params
		idragraFile = self.parameterAsFile(parameters, self.IDRAGRAFILE, context)
		store = qgis.utils.plugins['IdrAgraTools'].simulationResultStore(idragraFile)

		aggrLay = self.parameterAsVectorLayer(parameters, self.AGGRLAY, context)

		merge = self.parameterAsBoolean(parameters, self.MERGE, context)
		createMap = self.parameterAsBoolean(parameters, self.CREATEMAP, context)

		aggrFld = self.parameterAsFields(parameters, self.AGGRFLD, context)[0]

		varIdx = self.parameterAsEnum(parameters, self.AGGRVAR, context)
		varToUse = list(self.STEPNAME.keys())[varIdx]

		aggrFunIdx = self.parameterAsEnum(parameters, self.AGGRFUN, context)
		aggrFun = list(self.AGGRFUNCTIONS.keys())[aggrFunIdx]
		temporalKeys = ('native', 'total', 'yearly', 'monthly', 'weekly', 'days')
		temporalAggregation = temporalKeys[
			self.parameterAsEnum(parameters, self.TEMPORALAGGR, context)]
		temporalDays = self.parameterAsInt(parameters, self.TEMPORALDAYS, context)
		zonalStatCodes = {
			'_count': 0,
			'_sum': 1,
			'_mean': 2,
			'_median': 3,
			'_stdev': 4,
			'_min': 5,
			'_max': 6,
			'_range': 7,
			'_variance': 11,
		}
		# Count is retained because it is included in the output table alongside the selected statistic
		requestedStatistics = sorted({0, zonalStatCodes[aggrFun]})

		# TODO: explode over days in period

		fldList = QgsFields()
		fldList.append(QgsField('timestamp', QVariant.Date))
		fldList.append(QgsField('group_value', QVariant.String))
		fldList.append(QgsField('group_label', QVariant.String))
		fldList.append(QgsField('group_area', QVariant.Double))
		fldList.append(QgsField('stat_value', QVariant.Double))
		fldList.append(QgsField('element_count', QVariant.Int))

		# get output file
		(tableSink, tableDestId) = self.parameterAsSink(
			parameters,
			self.OUTPUTTABLE,
			context,
			fldList,
			QgsWkbTypes.NoGeometry,
			QgsCoordinateReferenceSystem()
		)
		mapSink = None
		mapDestId = None
		if createMap:
			mapWkbType = QgsWkbTypes.multiType(aggrLay.wkbType()) if merge else aggrLay.wkbType()
			(mapSink, mapDestId) = self.parameterAsSink(
				parameters, self.OUTPUTMAP, context, fldList,
				mapWkbType, aggrLay.sourceCrs())

		# loop in the idragra project file

		# ... get path to geodata folder InputPath
		# ... get path to results folder OutputPath
		# ... get output settings MonthlyFlag, StartDate, EndDate, DeltaDate
		monthlyFlag = True
		startDate = 1
		endDate = 366
		deltaDate = 366

		try:
			f = open(idragraFile,'r')
			for l in f:
				l = l.replace(' ','')
				l = l.rstrip('\n')  # remove return carriage
				l = l.split('=')
				if len(l)==2:
					parName = l[0].lower()
					#print(parName)
					if parName== 'inputpath':
						inputPath = l[1]
					elif parName== 'outputpath':
						outputPath = l[1]
					elif parName == 'monthlyflag':
						if l[1]=='F':
							monthlyFlag = False
					elif parName == 'startdate':
						startDate = int(l[1])
					elif parName == 'enddate':
						endDate = int(l[1])
					elif parName == 'deltadate':
						deltaDate = int(l[1])
					else:
						pass
		except Exception as e:
			self.FEEDBACK.reportError(self.tr('Cannot parse %s because %s') %
									  (idragraFile, str(e)),True)


		# get the list of the output for the selected variable

		periods = store.temporal_result_periods(
			varToUse, temporalAggregation, temporalDays, feedback)
		fileList = []
		referencePath = store.discover(varToUse)[0][1]
		artifacts = qgis.utils.plugins['IdrAgraTools'].simulationResultArtifacts()
		for periodIndex, period in enumerate(periods):
			path = period.get('path')
			if path is None:
				path = artifacts.write_raster_array(
					referencePath, store.period_values(period),
					'%s_custom_%04d' % (varToUse, periodIndex + 1))
			fileList.append((period, path))
		#print('fileList',fileList)
		nOfFiles = len(fileList)
		stepFeedback = QgsProcessingMultiStepFeedback(nOfFiles + 1, feedback)
		stepFeedback.setCurrentStep(0)
		if merge:
			stepFeedback.pushInfo(self.tr('Collecting aggregation shapes by %s ...') % aggrFld)
			groupedFile = QgsProcessingUtils.generateTempFilename('grouped.gpkg')
			# Collect polygons into multipart features without the expensive
			# boundary union performed by dissolve.
			res = processing.run("native:collect", {'INPUT': aggrLay.source(),
													'FIELD': [aggrFld],
													 'OUTPUT': groupedFile},
								 context=context,
								 feedback=stepFeedback,
								 is_child_algorithm=True)
		else:
			stepFeedback.pushInfo(self.tr('Using aggregation shapes without merging.'))
			groupedFile = aggrLay.source()
			stepFeedback.setProgress(100.0)

		i = 0.
		for period, f in fileList:
			stepFeedback.setCurrentStep(int(i) + 1)
			# parse file name
			fname = os.path.basename(f)
			# extract date time
			periodDate = period['timestamp']
			parsedDate = QDate(periodDate.year, periodDate.month, periodDate.day)

			stepFeedback.pushInfo(self.tr('Processing raster %s --> %s'%(f,parsedDate)))
			if parsedDate:
				# apply zonal statistics
				#'TEMPORARY_OUTPUT'
				tempFile = QgsProcessingUtils.generateTempFilename('aggrOutput.gpkg')
				previousGeometryCheck = context.invalidGeometryCheck()
				if merge:
					# Touching polygons are valid individually but can form an invalid
					# multipart geometry when collected without a boundary union. Zonal
					# statistics can safely process the component polygons directly.
					context.setInvalidGeometryCheck(QgsFeatureRequest.GeometryNoCheck)
				try:
					res = processing.run("native:zonalstatisticsfb", {'INPUT': groupedFile,
														'INPUT_RASTER': f,
														'RASTER_BAND': 1, 'COLUMN_PREFIX': '_',
														'STATISTICS': requestedStatistics,
														'OUTPUT': tempFile},
										   context=context,
										   feedback=stepFeedback,
										   is_child_algorithm=True)
				finally:
					context.setInvalidGeometryCheck(previousGeometryCheck)

				# append results
				statLay = QgsVectorLayer(res['OUTPUT'],'temp','ogr')
				for k in statLay.getFeatures():
					groupValue = str(k[aggrFld])
					attributes = [parsedDate, groupValue, groupValue, k.geometry().area(),
								  k[aggrFun], k['_count']]
					tableFeat = QgsFeature(fldList)
					tableFeat.setAttributes(attributes)
					tableSink.addFeature(tableFeat, QgsFeatureSink.FastInsert)
					if mapSink is not None:
						mapFeat = QgsFeature(fldList)
						mapFeat.setAttributes(attributes)
						mapFeat.setGeometry(k.geometry())
						mapSink.addFeature(mapFeat, QgsFeatureSink.FastInsert)

			i+=1.

		return {'OUTPUT_TABLE':tableDestId, 'OUTPUT_MAP':mapDestId}
	# TODO: step is calculate from the first day of the year or the irrigation period? --> from the outputs dates
	# TODO: check if it works correctly with leap year
	def stepToDate(self, year, step, periodStart, periodDelta):
		# calculate the day of the year for the selected period
		# added -2 to clear starting point
		# if ((not isLeap(year)) and (periodStart >= 59)):
		# 	#print('not leap year',y)
		#  	offset = -2 - 1
		# else:
		# 	offset = -1 - 1

		# offset = -2 - 1
		#if (isLeap(year)): offset = -1-1
		offset = -1 - 1 #FIXED: IdrAgra does not aware for leap year

		selDate = datetime(year, 1, 1)+timedelta(periodStart+step*periodDelta+offset)
		lastDate = datetime(year, 12, 31)
		#print('lastDate:',lastDate)
		if selDate>lastDate: selDate =lastDate #limit to selected period
		return selDate.strftime('%Y-%m-%d')

	def monthToDate(self, year, month):
		if month == 12:
			month = 1
			year +=1
		else: month+=1

		selDate = datetime(year, month, 1)-timedelta(1)
		return selDate.strftime('%Y-%m-%d')
