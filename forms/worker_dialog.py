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

import html
import time
from qgis.PyQt.QtCore import *
from qgis.PyQt.QtGui import *
from qgis.PyQt.QtGui import QTextCursor
from qgis.PyQt import uic
from qgis.PyQt.QtWidgets import QDialog,QApplication
	
#qgis import
from qgis.core import *
from qgis.gui import *
#other
import os
from .custom_input import *

class WorkerDialog(QDialog):
	closed = pyqtSignal()
	
	def __init__(self, parent=None):
		QDialog.__init__(self, parent)
		# Set up the user interface from Designer.
		uiFilePath = os.path.abspath(os.path.join(os.path.dirname(__file__), 'worker_dialog.ui'))
		uic.loadUi(uiFilePath, self)
		self.setWindowTitle('IdrAgraTools')
		
		self.PROGBAR.destroyed.connect(self.closeEvent)
		self.OK_BTN.clicked.connect(self.close)
		
	def closeEvent(self,event):
		#~ print('closeEvent')
		self.closed.emit()
	
	@QtCore.pyqtSlot(object)
	def setPercentage(self,val):
		self.PROGBAR.setValue(int(val))
	
	@QtCore.pyqtSlot(str,str)
	def setText(self, text,col= None):
		if text == '':
			text = '<br>'
		else:
			text = html.escape(text).replace('\n', '<br>')
			if col is None:
				text = '%s<br>'%text
			elif col == 'section': #%PS%: Section header written in bold
				execTime = time.strftime("%H:%M:%S")
				text = '<b>%s - %s</b><br>' % (execTime, text)
			else:
				execTime = time.strftime("%H:%M:%S")
				text = '<font color="%s">%s - %s</font><br>' %(col,execTime,text)

		sb = self.REP_TB.verticalScrollBar()

		#%PS%: Only make the screen follow new output lines if we are already at the bottom and not selecting anything
		scrollPosition = sb.value()
		visibleCursor = self.REP_TB.textCursor()
		followOutput = scrollPosition >= sb.maximum() and not visibleCursor.hasSelection()

		appendCursor = QTextCursor(self.REP_TB.document())
		appendCursor.movePosition(QTextCursor.End)
		appendCursor.insertHtml(text)

		self.REP_TB.setTextCursor(visibleCursor)
		if followOutput:
			sb.setValue(sb.maximum())
		else:
			sb.setValue(scrollPosition) #%PS%: keep the current scroll position otherwise
	
	@QtCore.pyqtSlot()
	def enableOK(self):
		self.OK_BTN.setEnabled(True)
		
	def keyPressEvent(self,event):
		itemList = []
		if (event==QKeySequence.Copy):
			repText = self.REP_TB.toHtml()
			QApplication.clipboard().setText(repText)

