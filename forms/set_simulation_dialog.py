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
from qgis.PyQt.QtWidgets import QSpinBox, \
	QCalendarWidget, QToolButton, QLabel, QCheckBox, QMainWindow
import os
from qgis.gui import QgsDateTimeEdit
from .help_box import style_help_box

class NoYearCalendar(QCalendarWidget):
	def __init__(self,parent):
		QCalendarWidget.__init__(self,parent)
		self.findChild(QToolButton,'qt_calendar_yearbutton').setHidden(True)

class NoYearDate(QgsDateTimeEdit):
	def __init__(self,parent):
		QgsDateTimeEdit.__init__(self,parent)
		newCal = NoYearCalendar(self)
		self.setCalendarWidget(newCal)
		self.setMinimumDate(QDate(2000, 1, 1))
		self.setMaximumDate(QDate(2000,12,31))
		self.setDisplayFormat('MMMM, dd')

	def value(self):
		# get date
		aTime = self.date()
		# transform to dayOfYear
		return aTime.dayOfYear()

	def setValue(self,dayOfYear):
		selDate = QDate(2000, 1, 1).addDays(dayOfYear-1)
		self.setDate(selDate)


class SetSimulationDialog(QMainWindow):
	closed = pyqtSignal()
	accepted = pyqtSignal()
	
	FILELIST = {}
	VARLIST = {}
	FUNLIST = {}
	
	def __init__(self, parent=None, yearList=[], modeList=[], simSettings={}, weatherDataGaps={}):
		QMainWindow.__init__(self, parent.mainWindow())
		# Set up the user interface from Designer.
		uiFilePath = os.path.abspath(os.path.join(os.path.dirname(__file__), 'set_simulation_dialog.ui'))
		uic.loadUi(uiFilePath, self)
		style_help_box(self.MODE_INFO_LB)

		self.yearList = yearList
		self.weatherDataGaps = weatherDataGaps
		self.plainTextEdit.setEnabled(True)

		# init irrigation page
		self.IRRSTART_LB = QLabel(self.tr('Irrigation season starts at'), self)
		self.IRREND_LB = QLabel(self.tr('Irrigation season ends at'), self)
		self.IRRSTART_TE = NoYearDate(self)
		self.IRREND_TE = NoYearDate(self)
		layout = self.IRRIGATION_PG.layout()
		layout.addRow(self.IRRSTART_LB, self.IRRSTART_TE)
		layout.addRow(self.IRREND_LB, self.IRREND_TE)

		# init output page
		self.USEMONTHS_CB = QCheckBox(self.tr('Output each month'),self)
		self.STARTDATE_LB = QLabel(self.tr('From day'),self)
		self.ENDDATE_LB = QLabel(self.tr('To day'),self)
		self.STEPDATE_LB = QLabel(self.tr('Time step (number of days)'),self)
		self.STARTDATE_TE = NoYearDate(self)
		self.ENDDATE_TE = NoYearDate(self)
		self.STEPDATE_SB = QSpinBox()
		self.STEPDATE_SB.setMinimum(1)
		self.STEPDATE_SB.setMaximum(366)
		self.STEPDATE_SB.setValue(10)
		layout = self.OUTPUT_PG.layout()
		layout.addRow(self.USEMONTHS_CB)
		layout.addRow(self.STARTDATE_LB,self.STARTDATE_TE)
		layout.addRow(self.ENDDATE_LB, self.ENDDATE_TE)
		layout.addRow(self.STEPDATE_LB, self.STEPDATE_SB)

		self.setWindowTitle('Idragra Tools')

		# simulation mode
		self.MODE_CB.addItems(modeList)  # populate list of simulation mode

		#%PS%: make scheduled irrigation mode unselectable
		if self.MODE_CB.count() > 4:
			scheduledItem = self.MODE_CB.model().item(4)
			if scheduledItem is not None:
				scheduledItem.setEnabled(False)

		self.MODE_CB.currentIndexChanged.connect(self.enableIrrPeriod)
		self.MODE_CB.currentIndexChanged.connect(self.updateModeInfo)
		if simSettings['MODE'] in range(0, len(modeList)):
			self.MODE_CB.setCurrentText(modeList[simSettings['MODE']])
			self.MODE_CB.currentIndexChanged.emit(simSettings['MODE'])

		# sowing window
		self.RANDWIND_SB.setValue(simSettings['RANDWIND'])

		# yearly maps
		if simSettings['SOILUSEVARFLAG'] == 'T':
			self.SOILUSEVARFLAG_CB.setChecked(True)
		else:
			self.SOILUSEVARFLAG_CB.setChecked(False)

		### set output path
		self.OUTFOLDER_FW.setFilePath(simSettings['OUTPUTPATH'])

		### set simulation period
		#yearList = self.allCaseYearList
		#if simSettings['MODE']==1: yearList=self.consumeYearList

		# self.PERIOD_CB.addItems(yearList)
		# if str(simSettings['PERIOD']) in yearList:
		# 	self.FROM_CB.setCurrentText(str(simSettings['PERIOD']))

		self.FROM_CB.addItems(yearList)
		self.styleWeatherYears(self.FROM_CB)
		if str(simSettings['STARTYEAR']) in yearList:
			self.FROM_CB.setCurrentText(str(simSettings['STARTYEAR']))

		self.TO_CB.addItems(yearList)
		if str(simSettings['ENDYEAR']) in yearList:
			self.TO_CB.setCurrentText(str(simSettings['ENDYEAR']))

		# Default simulation period selection: longest block of years that is complete at every weather station.
		if (str(simSettings['STARTYEAR']) not in yearList or
				str(simSettings['ENDYEAR']) not in yearList):
			completeYears = [int(year) for year in yearList if all(
				int(year) not in missingYears
				for missingYears in self.weatherDataGaps.values())]
			period = self.longestConsecutivePeriod(completeYears)
			if period:
				self.FROM_CB.setCurrentText(str(period[0]))
				self.TO_CB.setCurrentText(str(period[-1]))

		# update based on selection
		self.updateLastYear()

		self.CELLSIZE_SB.setValue(simSettings['SIM_AUTO_CELL_SIZE'])
		self.AUTO_GRID_RB.toggled.connect(self.AUTOMATIC_GRID.setVisible)

		### set hydrological model
		self.EVALAY_SB.setValue(simSettings['ZEVALAY'])
		self.TRANSLAY_SB.setValue(simSettings['ZTRANSLAY'])
		self.KSATII_SB.setValue(simSettings.get('KSATII', 0.06))
		# capillary rise
		if simSettings['CAPILLARYFLAG']=='T':
			self.CAPRISE_CB.setChecked(True)
		else:
			self.CAPRISE_CB.setChecked(False)

		# slope limits
		self.MINSLOPE_SB.setValue(simSettings['MINSLOPE'])
		self.MAXSLOPE_SB.setValue(simSettings['MAXSLOPE'])

		### set irrigation variable
		self.IRRSTART_TE.setValue(simSettings['STARTIRRSEASON'])
		self.IRREND_TE.setValue(simSettings['ENDIRRSEASON'])

		if simSettings['MODE']==0:
		 	self.IRRSTART_TE.setEnabled(False)
		 	self.IRREND_TE.setEnabled(False)

		### set output settings
		self.USEMONTHS_CB.stateChanged.connect(self.enableOutTime)
		if simSettings['MONTHOUTPUT']=='T':
			self.USEMONTHS_CB.setChecked(True)
			self.USEMONTHS_CB.stateChanged.emit(2)
		else:
			self.USEMONTHS_CB.setChecked(False)
			self.USEMONTHS_CB.stateChanged.emit(0)

		self.STARTDATE_TE.setValue(simSettings['STARTOUTPUT'])
		self.ENDDATE_TE.setValue(simSettings['ENDOUTPUT'])
		self.STEPDATE_SB.setValue(simSettings['STEPOUTPUT'])

		self.FROM_CB.currentTextChanged.connect(self.updateLastYear)
		self.FROM_CB.currentTextChanged.connect(self.updateWeatherWarning)
		self.TO_CB.currentTextChanged.connect(self.updateWeatherWarning)
		self.updateWeatherWarning()

		self.buttonBox.accepted.connect(self.accept)
		self.buttonBox.rejected.connect(self.reject)
		#QObject.connect(self.buttonBox, SIGNAL("accepted()"), self.accept)
		#QObject.connect(self.buttonBox, SIGNAL("rejected()"), self.reject)
		QMetaObject.connectSlotsByName(self)

	def accept(self):
		self.accepted.emit()

	def reject(self):
		self.close()
		return 0

	def updateLastYear(self):
		fromYear = int(self.FROM_CB.currentText())
		selYear = int(self.TO_CB.currentText())

		self.updateYearList(self.TO_CB, self.yearList, fromYear, selYear)

	def longestConsecutivePeriod(self, years):
		periods = []
		for year in years:
			if not periods or year != periods[-1][-1] + 1:
				periods.append([year])
			else:
				periods[-1].append(year)
		return max(periods, key=len) if periods else []

	def formatYearList(self, years):
		periods = self.longestConsecutivePeriods(years)
		return ', '.join(str(period[0]) if len(period) == 1 else
					'%s-%s' % (period[0], period[-1]) for period in periods)

	def longestConsecutivePeriods(self, years):
		periods = []
		for year in sorted(years):
			if not periods or year != periods[-1][-1] + 1:
				periods.append([year])
			else:
				periods[-1].append(year)
		return periods

	def updateWeatherWarning(self):
		if not self.FROM_CB.currentText() or not self.TO_CB.currentText():
			return
		fromYear = int(self.FROM_CB.currentText())
		toYear = int(self.TO_CB.currentText())
		messages = []
		for station, missingYears in self.weatherDataGaps.items():
			selectedMissingYears = [year for year in missingYears
									if fromYear <= year <= toYear]
			if selectedMissingYears:
				messages.append('%s: %s' %
							(station, self.formatYearList(selectedMissingYears)))
		if messages:
			self.plainTextEdit.setVisible(True)
			self.plainTextEdit.setStyleSheet('color: red;')
			self.plainTextEdit.setPlainText(
				self.tr('Incomplete weather data for:\n') + '\n'.join(messages))
		else:
			self.plainTextEdit.setPlainText('')
			self.plainTextEdit.setVisible(False)

	def styleWeatherYears(self, comboBox):
		for index in range(comboBox.count()):
			year = int(comboBox.itemText(index))
			stations = [station for station, missingYears in self.weatherDataGaps.items()
						if year in missingYears]
			if stations:
				item = comboBox.model().item(index)
				item.setForeground(QColor('gray'))
				item.setToolTip(self.tr('Incomplete weather data: ') + ', '.join(stations))

	def updateYearList(self,yearCB,yearList,minYear,selYear):
		minYearIdx = yearList.index(str(minYear))
		yearList=yearList[minYearIdx:]
		yearCB.clear()
		yearCB.addItems(yearList)
		self.styleWeatherYears(yearCB)
		if str(selYear) in yearList:
			yearCB.setCurrentText(str(selYear))

	def enableIrrPeriod(self,index):
		flag = True
		if index == 0:
			flag = False

		self.IRRSTART_TE.setEnabled(flag)
		self.IRREND_TE.setEnabled(flag)

	def updateModeInfo(self, index):
		modeInfo = {
			0: self.tr(
				'&#8226; Irrigation will not be applied.<br>'
				'&#8226; The following data are not required:<br>'
				'&nbsp;&nbsp;&nbsp;&#8211; Irrigation method<br>'
				'&nbsp;&nbsp;&nbsp;&#8211; Irrigation network (nodes, links, and units)'
			),
			1: self.tr(
				'&#8226; Irrigation is triggered by soil dryness, but requires source availability.<br>'
				'&#8226; Applied amount: the fixed amount defined by <b>Qadaq</b>, after subtracting losses '
				'(see the irrigation method parameters <b>losses_a</b>, <b>losses_b</b>, and <b>losses_c</b>).<br>'
				'&#8226; Water requirements at the source additionally account for the irrigation unit’s internal '
				'distribution efficiency (<b>distr_eff</b>) and conveyance losses along network links (<b>inf_losses</b>).'
			),
			2: self.tr(
				'&#8226; Irrigation is triggered by soil dryness; unlimited availability is assumed.<br>'
				'&#8226; Applied amount: field capacity deficit divided by <b>irr_eff</b>.'
			),
			3: self.tr(
				'&#8226; Irrigation is triggered by soil dryness; unlimited availability is assumed.<br>'
				'&#8226; Applied amount: the fixed amount defined by <b>Qadaq</b>, after subtracting losses '
				'(see the irrigation method parameters <b>losses_a</b>, <b>losses_b</b>, and <b>losses_c</b>).'
			),
			4: self.tr(
				'&#8226; Irrigation is triggered on user-selected dates.<br>'
			)
		}
		self.MODE_INFO_LB.setText(modeInfo.get(index, ''))

	def enableOutTime(self,state):
		flag = True
		if state == 2:
			flag = False

		self.STARTDATE_TE.setEnabled(flag)
		self.ENDDATE_TE.setEnabled(flag)
		self.STEPDATE_SB.setEnabled(flag)

	def closeEvent(self, event):
		self.closed.emit()

	def getData(self):
		### get output path
		outfolder = self.OUTFOLDER_FW.filePath()
		useYearlyMaps = ['F', 'T'][int(self.SOILUSEVARFLAG_CB.isChecked())]
		### get options
		randWind = self.RANDWIND_SB.value()
		### get simulation period
		fromYear = int(self.FROM_CB.currentText())
		toYear = int(self.TO_CB.currentText())
		cellsize = self.CELLSIZE_SB.value()
		### get hydrological model
		zevalay = self.EVALAY_SB.value()
		ztranslay = self.TRANSLAY_SB.value()
		ksatII = self.KSATII_SB.value()
		capRise = ['F','T'][int(self.CAPRISE_CB.isChecked())]
		minSlope = self.MINSLOPE_SB.value()
		maxSlope = self.MAXSLOPE_SB.value()
		### get irrigation variable
		simMode = self.MODE_CB.currentIndex()
		irrStart = self.IRRSTART_TE.value()
		irrEnd = self.IRREND_TE.value()
		### get output settings
		outMonth = ['F', 'T'][int(self.USEMONTHS_CB.isChecked())]
		outStartDate = self.STARTDATE_TE.value()
		outEndDate = self.ENDDATE_TE.value()
		outStep = self.STEPDATE_SB.value()

		return {'outfolder':outfolder,'simMode':simMode,'randWind':randWind,
				'useyearlymaps':useYearlyMaps, 'from':fromYear, 'to':toYear,
				'cellsize':cellsize, 'automaticGrid':self.AUTO_GRID_RB.isChecked(),
				'zevalay':zevalay,'ztranslay':ztranslay,'ksatII':ksatII,
				'capRise':capRise,'minSlope':minSlope, 'maxSlope':maxSlope,
				'irrStart':irrStart, 'irrEnd':irrEnd,
				'outMonth':outMonth, 'outStartDate': outStartDate, 'outEndDate': outEndDate, 'outStep': outStep
				}
