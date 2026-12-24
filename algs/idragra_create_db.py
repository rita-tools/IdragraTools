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

from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtCore import QCoreApplication,QVariant,QDate
from qgis.core import QgsProcessingParameterCrs
from qgis.core import (QgsProcessingFeedback,
					   QgsProcessingAlgorithm,
					   QgsProcessingParameterFileDestination,
					   QgsProcessingParameterBoolean,
					   QgsVectorLayer,
					   QgsFeature, QgsGeometry)
import csv
import os
import sqlite3
from contextlib import closing

from tools.parse_par_file import parseParFile
from tools.sqlite_driver import SQLiteDriver

class IdragraCreateDB(QgsProcessingAlgorithm):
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
	
	DB_FILENAME= 'DB_FILENAME'
	LOAD_SAMPLE_PAR = 'LOAD_SAMPLE_PAR'
	LOAD_SAMPLE_DATA = 'LOAD_SAMPLE_DATA'
	CRS = 'CRS'
	FEEDBACK: QgsProcessingFeedback
	DBM = None

	def tr(self, string):
		"""
		Returns a translatable string with the self.tr() function.
		"""
		return QCoreApplication.translate('Processing', string)

	def createInstance(self):
		return IdragraCreateDB()

	def name(self):
		"""
		Returns the algorithm name, used for identifying the algorithm. This
		string should be fixed for the algorithm, and must not be localised.
		The name should be unique within each provider. Names should contain
		lowercase alphanumeric characters only and no spaces or other
		formatting characters.
		"""
		return 'IdragraCreateDB'

	def displayName(self):
		"""
		Returns the translated algorithm name, which should be used for any
		user-visible display of the algorithm name.
		"""
		return self.tr('Data base')

	def group(self):
		"""
		Returns the name of the group this algorithm belongs to. This string
		should be localised.
		"""
		return self.tr('Create')

	def groupId(self):
		"""
		Returns the unique ID of the group this algorithm belongs to. This
		string should be fixed for the algorithm, and must not be localised.
		The group id should be unique within each provider. Group id should
		contain lowercase alphanumeric characters only and no spaces or other
		formatting characters.
		"""
		return 'IdragraCreate'

	def shortHelpString(self):
		"""
		Returns a localised short helper string for the algorithm. This string
		should provide a basic description about what the algorithm does and the
		parameters and outputs associated with it..
		"""
		
		helpStr = """
						The algorithm create a new database as support for the simulation. 
						<b>Parameters:</b>
						Load sample parameters: create a new database file with sample parameters in it [LOAD_SAMPLE_PAR]
						Load sample data: create a new database file with sample data in it [LOAD_SAMPLE_DATA]
						Coordinates Reference System: the CRS to use [CRS]
						DB filename: the file path to the database [DB_FILENAME]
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
		self.addParameter(QgsProcessingParameterFileDestination(self.DB_FILENAME, self.tr('DB filename'),
																self.tr('Geopackage (*.gpkg)')))#'Idragra db (*.idb)'

		self.addParameter(QgsProcessingParameterCrs (self.CRS, self.tr('Coordinates Reference System'),None, False))
				
		self.addParameter(QgsProcessingParameterBoolean(self.LOAD_SAMPLE_PAR, self.tr('Load sample parameter'),True))

		self.addParameter(QgsProcessingParameterBoolean(self.LOAD_SAMPLE_DATA, self.tr('Load sample data'), True))
		
	def processAlgorithm(self, parameters, context, feedback):
		"""
		Here is where the processing itself takes place.
		"""
		self.FEEDBACK = feedback
		# get params
		dbfilename = self.parameterAsFileOutput(parameters,	self.DB_FILENAME,	context)
		crs = self.parameterAsCrs(parameters,self.CRS,context)
		loadsamplePars = self.parameterAsBoolean(parameters,self.LOAD_SAMPLE_PAR,context)
		loadsampleData = self.parameterAsBoolean(parameters, self.LOAD_SAMPLE_DATA, context)

		self.FEEDBACK.setProgress(25.0)
		self.DBM = SQLiteDriver(dbfilename, True, crs,self.FEEDBACK,self.tr)

		self.plugin_dir = os.path.join(os.path.dirname(__file__), os.pardir)

		# TODO: divide load sample and load geodata
		if loadsamplePars:
			self.FEEDBACK.pushInfo(self.tr('Loading sample parameters ...'))

			#print('loading data')
			self.loadDemoData(loadsampleData)

		self.FEEDBACK.setProgress(100.0)
		return {self.DB_FILENAME:dbfilename}


	def loadDemoData(self, fGeodata=True):
		# load crop types
		self.FEEDBACK.setProgress(10.0)
		self.FEEDBACK.pushInfo(self.tr('Import crop types'))
		path2crop = os.path.join(self.plugin_dir, 'sample', 'crop')
		from ..tools.landuse_library import import_crops, read_crop_file
		fileList = [os.path.join(path2crop, f) for f in os.listdir(path2crop) if f.lower().endswith('.txt')]
		import_crops(self.DBM.DBName, [read_crop_file(filename) for filename in fileList])

		self.FEEDBACK.pushInfo(self.tr('Import irrigation methods'))
		from ..tools.irrigation_library import import_irrigation_methods, read_irrigation_file
		method_dir = os.path.join(self.plugin_dir, 'sample', 'irr_method')
		methods = []
		for filename in sorted(os.listdir(method_dir)):
			if filename.lower().endswith('.txt'):
				method = read_irrigation_file(os.path.join(method_dir, filename))
				method['id'] = int(filename.split('-', 1)[0])
				methods.append(method)
		import_irrigation_methods(self.DBM.DBName, methods)

		self.FEEDBACK.pushInfo(self.tr('Import soil types and profiles'))
		soil_dir = os.path.join(self.plugin_dir, 'sample', 'soil')
		with closing(sqlite3.connect(self.DBM.DBName)) as connection, connection:
			with open(os.path.join(soil_dir, 'soiltypes.csv'), encoding='utf-8-sig', newline='') as source:
				connection.executemany(
					'INSERT INTO idr_soil_types (id, name, descr) VALUES (?, ?, ?)',
					((row['id'], row['name'], row['descr']) for row in csv.DictReader(source, delimiter=';')))
			with open(os.path.join(soil_dir, 'soilprofiles.csv'), encoding='utf-8-sig', newline='') as source:
				fields = ('soilid', 'maxdepth', 'ksat', 'theta_fc', 'theta_wp',
						  'theta_r', 'theta_sat', 'txtr_code')
				connection.executemany(
					'INSERT INTO idr_soil_profiles '
					'(soilid, maxdepth, ksat, theta_fc, theta_wp, theta_r, theta_sat, txtr_code) '
					'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
					(tuple(row[field] for field in fields) for row in csv.DictReader(source, delimiter=';')))

		# Configure the two land-use classes used by the bundled demo map.
		self.FEEDBACK.setProgress(50.0)
		self.FEEDBACK.pushInfo(self.tr('Configure demo land uses'))
		from ..tools.landuse_library import save_assignments
		save_assignments(self.DBM.DBName, {
			1: {'name': 'corn monoculture', 'crops': [3]},
			2: {'name': 'wheat and corn alternate', 'crops': [4, 2]},
		})

		if (fGeodata == True):
			# load geometries
			self.FEEDBACK.pushInfo(self.tr('Loading sample data ...'))
			self.FEEDBACK.setProgress(60.0)
			path2geodata = os.path.join(self.plugin_dir, 'sample', 'geodata')
			listOfFile = ['idr_weather_stations', 'idr_nodes', 'idr_links','idr_soilmap','idr_usemap',
						  'idr_irrmap','idr_distrmap','idr_control_points','idr_domainmap']
			for f in listOfFile:
				# load crop field
				gpkg_layer = self.DBM.DBName + '|layername=' + f
				#print('in loadDemoData', gpkg_layer)

				self.FEEDBACK.pushInfo(self.tr('Import %s in %s') % (f, gpkg_layer))
				csvFile = os.path.join(path2geodata, f + '.csv')
				try:
					self.addFeaturesFromCSV(gpkg_layer, csvFile,self.FEEDBACK) # use embedded version to prevent(hopefully) memory leaks
				except Exception as e:
					self.FEEDBACK.reportError(self.tr('Error in addFeaturesFromCSV %s') % str(e),False)

			self.FEEDBACK.setProgress(70.0)
			self.FEEDBACK.pushInfo(self.tr('Import weather and discharge data'))
			from ..tools.timeseries_importer import csv_files_in_folder, import_jobs, read_header
			jobs = []
			for folder, separator, time_format, tables in (
				('weather', ',', '%Y/%m/%d',
				 ('ws_tmax', 'ws_tmin', 'ws_ptot', 'ws_umax', 'ws_umin', 'ws_vmed', 'ws_rgcorr')),
				('discharge', ';', '%d/%m/%Y', ('node_act_disc',)),
			):
				for filename in csv_files_in_folder(os.path.join(self.plugin_dir, 'sample', folder)):
					columns = read_header(filename, separator)
					if len(columns) != len(tables) + 1:
						raise ValueError(self.tr('Unexpected columns in demo file %s.') % filename)
					jobs.append({
						'filename': filename, 'separator': separator, 'rows_before_header': 0,
						'timestamp_column': columns[0], 'mappings': dict(zip(tables, columns[1:])),
						'time_format': time_format, 'station_id': int(os.path.splitext(os.path.basename(filename))[0]),
					})
			import_jobs(self.DBM.DBName, jobs)
			self.FEEDBACK.setProgress(100.0)

	def addFeaturesFromCSV(self,laySource, csvSource, feedback=None):
		# if feedback: feedback.pushInfo('in addFeaturesFromCSV, processing: %s'%laySource)
		# print('in addFeaturesFromCSV, processing: %s'%laySource)

		self.vlayer = QgsVectorLayer(laySource, 'dummy', "ogr")
		self.vlayer.startEditing()
		pr = self.vlayer.dataProvider()
		field_names = [field.name() for field in pr.fields()]
		dataDict = parseParFile(filename=csvSource, parSep='=', colSep=';', feedback=feedback, tr=None)

		dataDict = dataDict['table']
		nOfRec = len(dataDict['geometry'])

		for i in range(nOfRec):
			feat = QgsFeature()
			feat.setGeometry(QgsGeometry.fromWkt(dataDict['geometry'][i]))
			feat.setFields(pr.fields())
			for k in list(dataDict.keys()):
				if k in field_names:
					idx = field_names.index(k)
					# ~ print('%s --> %s'%(k,idx))
					# ~ print('value: %s'%dataDict[k][i])
					value = dataDict[k][i]
					# Empty numeric CSV cells represent missing values, not strings.
					if not value.strip() and pr.fields().at(idx).isNumeric():
						value = None
					if pr.fields().at(idx).type() == QVariant.Date:
						if not value.strip() or value.strip().upper() == 'NULL':
							value = None
						else:
							value = QDate.fromString(value.strip(), 'yyyy-MM-dd')
							if not value.isValid():
								raise ValueError('Invalid date in feature %s, field %s' % (i + 1, k))
					feat.setAttribute(idx, value)

			f = pr.addFeatures([feat])
			if not f[0]:
				raise RuntimeError('Unable to import feature %s: %s' % (i + 1, pr.lastError()))

		self.vlayer.commitChanges()
