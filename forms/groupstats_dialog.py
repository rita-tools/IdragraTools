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

from qgis.PyQt.QtCore import *
from qgis.PyQt.QtGui import *
from qgis.PyQt import uic
from qgis.PyQt.QtWidgets import QDialog, QLabel, QSizePolicy, QSpinBox
import os
from qgis.core import QgsMapLayerProxyModel

class GroupstatsDialog(QDialog):
	closed = pyqtSignal()
	
	FILELIST = {}
	VARLIST = {}
	FUNLIST = {}
	GROUP_SOURCES = {
		'cell': 'No grouping — individual grid cells',
		'soiluse': 'Land use',
		'irr_units': 'Irrigation unit',
		'soilid': 'Soil type',
		'irr_meth': 'Irrigation method',
		'custom': 'Custom polygon zones...',
	}
	
	def __init__(self, parent=None, varDict ={}, funDict = {}, vectorMode=False,
				 simulationSettings=None):
		QDialog.__init__(self, parent)
		# Set up the user interface from Designer.
		uiFilePath = os.path.abspath(os.path.join(os.path.dirname(__file__), 'groupstats_dialog.ui'))
		uic.loadUi(uiFilePath, self)
		self.setWindowTitle('IdragraTools')

		self.VARDICT = varDict
		self.FUNDICT = funDict
		self.vectorMode = vectorMode
		self.groupSources = ({
			'feature': self.tr('No grouping — individual simulation features'),
			'land_use': self.tr('Land use'),
			'irrunit_id': self.tr('Irrigation unit'),
			'soil_id': self.tr('Soil type'),
			'irrmeth_id': self.tr('Irrigation method'),
		} if vectorMode else self.GROUP_SOURCES)

		# populate list of variable
		self.VAR_CB.addItems(list(self.VARDICT.values()))
		self.GROUPBY_FUN_CB.addItems(list(self.FUNDICT.values()))
		self.GROUPBY_SOURCE_CB.addItems([self.tr(label) for label in self.groupSources.values()])
		settings = simulationSettings or {}
		monthly = bool(settings.get('monthlyflag', False))
		nativeDelta = max(1, int(settings.get('deltadate', 1)))
		nativeLabel = (self.tr('Monthly (native)') if monthly else
					   (self.tr('Every day (native)') if nativeDelta == 1 else
						self.tr('Every %s days (native)') % nativeDelta))
		self.temporalOptions = [
			('native', nativeLabel),
			('total', self.tr('Simulation total')),
			('yearly', self.tr('Yearly')),
			('weekly', self.tr('Weekly')),
			('days', self.tr('Every X days')),
		]
		if not monthly:
			self.temporalOptions.insert(3, ('monthly', self.tr('Monthly')))
		for key, label in self.temporalOptions:
			self.TEMPORAL_CB.addItem(label, key)
		self.TEMPORAL_DAYS_SB = QSpinBox(self)
		self.TEMPORAL_DAYS_SB.setRange(1, 3660)
		self.TEMPORAL_DAYS_SB.setValue(30)
		self.TEMPORAL_DAYS_SB.setSuffix(self.tr(' days'))
		self.TEMPORAL_DAYS_SB.setVisible(False)
		self.formLayout.insertRow(4, '', self.TEMPORAL_DAYS_SB)
		self.TEMPORAL_INFO_LB = QLabel(
			self.tr('Note: during temporal aggregation, values spanning two periods are split between them; '
					'non-native resolutions should not be treated as scientifically-sound model output.'), self)
		self.TEMPORAL_INFO_LB.setWordWrap(True)
		self.TEMPORAL_INFO_LB.setFixedHeight(76)
		self.TEMPORAL_INFO_LB.setSizePolicy(
			QSizePolicy.Preferred, QSizePolicy.Fixed)
		self.TEMPORAL_INFO_LB.setAlignment(Qt.AlignLeft | Qt.AlignTop)
		self.TEMPORAL_INFO_LB.setStyleSheet('''QLabel {
  background-color: palette(alternate-base);
  border: 1px solid palette(mid);
  border-radius: 3px;
  padding: 8px;
}''')
		self.formLayout.insertRow(5, '', self.TEMPORAL_INFO_LB)
		self.formLayout.setVerticalSpacing(6)
		self._configureTemporalOptions(settings)
		# populate list of layer
		self.GROUPBY_LAY_CB.setFilters(QgsMapLayerProxyModel.PolygonLayer)
		self.GROUPBY_LAY_CB.setCurrentIndex(-1)

		# connect combobox
		self.GROUPBY_LAY_CB.layerChanged.connect(self.GROUPBY_FLD_CB.setLayer)  # setLayer is a native slot function
		self.GROUPBY_SOURCE_CB.currentIndexChanged.connect(self.updateGroupingControls)
		self.TEMPORAL_CB.currentIndexChanged.connect(self.updateTemporalControls)
		self.updateGroupingControls()
		if self.vectorMode:
			self.CREATE_MAP_CB.setVisible(True)
			self.CREATE_MAP_CB.setChecked(True)
			if '_mean' in self.FUNDICT:
				self.GROUPBY_FUN_CB.setCurrentIndex(list(self.FUNDICT.keys()).index('_mean'))
			if '_sum' in self.FUNDICT:
				sumItem = self.GROUPBY_FUN_CB.model().item(list(self.FUNDICT.keys()).index('_sum'))
				if sumItem:
					sumItem.setEnabled(False)

		self.buttonBox.accepted.connect(self.accept)
		self.buttonBox.rejected.connect(self.reject)
		#QObject.connect(self.buttonBox, SIGNAL("accepted()"), self.accept)
		#QObject.connect(self.buttonBox, SIGNAL("rejected()"), self.reject)
		QMetaObject.connectSlotsByName(self)
		
	def closeEvent(self, event):
		self.closed.emit()
		

	def getData(self):
		# get selected vars
		selVarName = self.VAR_CB.currentText()
		selVarIdx = list(self.VARDICT.values()).index(selVarName)
		selVar = list(self.VARDICT.keys())[selVarIdx]

		selFunName = self.GROUPBY_FUN_CB.currentText()
		selFunIdx = list(self.FUNDICT.values()).index(selFunName)
		selFun = list(self.FUNDICT.keys())[selFunIdx]


		groupSource = list(self.groupSources.keys())[self.GROUPBY_SOURCE_CB.currentIndex()]
		if groupSource == 'custom':
			selGroupLay = self.GROUPBY_LAY_CB.currentLayer().source()
			selGroupName = self.GROUPBY_LAY_CB.currentLayer().name()
			selGroupField = self.GROUPBY_FLD_CB.currentText()
		else:
			selGroupLay = None
			selGroupName = self.tr(self.groupSources[groupSource])
			selGroupField = None


		temporalKeys = ('native', 'total', 'yearly', 'monthly', 'weekly', 'days')
		return {'selVarIdx':selVarIdx,
				'groupSource':groupSource,
				'selGroupLay':selGroupLay,
				'selGroupField':selGroupField,
				'selGroupName':selGroupName,
				'selFunIdx':selFunIdx,
				'temporalAggregation':temporalKeys.index(self.TEMPORAL_CB.currentData()),
				'temporalDays':self.TEMPORAL_DAYS_SB.value(),
				'selMerge':self.MERGE_CB.isChecked(),
				'createMap':self.CREATE_MAP_CB.isChecked()}

	def updateGroupingControls(self):
		groupSource = list(self.groupSources.keys())[self.GROUPBY_SOURCE_CB.currentIndex()]
		isCustom = groupSource == 'custom'
		for widget in (self.GROUPBY_LAY_CB, self.GROUPBY_FLD_CB, self.CUSTOM_INFO_LB,
					   self.MERGE_CB):
			widget.setVisible(isCustom)
		self.CREATE_MAP_CB.setVisible(True)
		isIndividual = groupSource == ('feature' if self.vectorMode else 'cell')
		self.GROUPBY_FUN_LB.setVisible(not isIndividual)
		self.GROUPBY_FUN_CB.setVisible(not isIndividual)
		if not self.vectorMode:
			self.CREATE_MAP_CB.setEnabled(not isIndividual)
			if isIndividual:
				self.CREATE_MAP_CB.setChecked(True)

	def updateTemporalControls(self):
		selection = self.TEMPORAL_CB.currentData()
		showDays = selection == 'days'
		showInfo = selection != 'native'
		if hasattr(self.formLayout, 'setRowVisible'):
			self.formLayout.setRowVisible(self.TEMPORAL_DAYS_SB, showDays)
			self.formLayout.setRowVisible(self.TEMPORAL_INFO_LB, showInfo)
		else:
			self.TEMPORAL_DAYS_SB.setVisible(showDays)
			self.TEMPORAL_INFO_LB.setVisible(showInfo)
		QTimer.singleShot(0, self._resizeToContents)

	def _resizeToContents(self):
		self.layout().activate()
		self.resize(self.width(), self.sizeHint().height())

	def _configureTemporalOptions(self, settings):
		monthly = bool(settings.get('monthlyflag', False))
		nativeDays = 31 if monthly else max(1, int(settings.get('deltadate', 1)))
		self.TEMPORAL_DAYS_SB.setMinimum(nativeDays)
		self.TEMPORAL_DAYS_SB.setValue(max(nativeDays, 30))
		for index, (key, unusedLabel) in enumerate(self.temporalOptions):
			enabled = not ((key == 'weekly' and nativeDays > 7) or
						   (key == 'monthly' and nativeDays > 31))
			item = self.TEMPORAL_CB.model().item(index)
			if item is not None:
				item.setEnabled(enabled)
		self.updateTemporalControls()
