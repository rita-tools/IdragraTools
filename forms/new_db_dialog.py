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
from qgis.PyQt.QtWidgets import QDialog, QVBoxLayout, QDialogButtonBox, \
    QLabel, QMessageBox

# qgis import
from qgis.core import *
from qgis.gui import *
# other


# ~ uiFilePath = os.path.abspath(os.path.join(os.path.dirname(__file__), 'project_dialog.ui'))
# ~ print('uiFilePath: %s'%uiFilePath)
# ~ FormClass = uic.loadUiType(uiFilePath)[0]
from forms.custom_input import FileOutput, CRSInput

class NewDbDialog(QDialog):
    closed = pyqtSignal()
    DEMO_CRS = 32632

    def __init__(self, parent=None, settings=None, fileext='gpkg', demo=False):
        QDialog.__init__(self, parent)
        self.fileext = fileext.lstrip('.')
        self.layout = QVBoxLayout()

        self.GPKG_FILE = FileOutput('GPKG_FILE', self.tr('Create database file'), settings['DBFILE'],
                                   type='*.' + fileext, descr=self.tr('Set database name'))
        self.layout.addWidget(self.GPKG_FILE)

        #%PS%: small info box explaining how project data is stored
        project_info = QLabel(self.tr(
            'This GeoPackage (.gpkg) file will store your IdrAgra project data: '
            'any layer uploaded through the IdrAgraTools menu will be written to this database.\n\n'
            'The project can then be re-opened by either:\n'
            '1. Relaunching the same QGIS project; or\n'
            '2. From a new QGIS project, choose IdrAgraTools → Start → Open existing project.'
        ), self)
        project_info.setWordWrap(True)
        project_info.setStyleSheet("""
            QLabel {
                background-color: palette(alternate-base);
                border: 1px solid palette(mid);
                border-radius: 3px;
                padding: 8px;
            }
        """)
        self.layout.addWidget(project_info)

        self.CRS = CRSInput('CRS', self.tr('Select CRS'), settings['CRS'], self.tr('Set database name'))
        self.layout.addWidget(self.CRS)
        if demo:
            self.CRS.setValue(self.DEMO_CRS)
            self.CRS.setEnabled(False)
            self.CRS.label.setText(self.tr('Demo CRS: EPSG:32632'))

        # add button box
        self.buttonBox = QDialogButtonBox(self)
        self.buttonBox.setGeometry(QtCore.QRect(30, 240, 341, 32))
        self.buttonBox.setOrientation(QtCore.Qt.Horizontal)
        self.buttonBox.setStandardButtons(QDialogButtonBox.Cancel | QDialogButtonBox.Ok)
        self.buttonBox.setObjectName("buttonBox")
        self.layout.addWidget(self.buttonBox)

        self.setLayout(self.layout)

        self.buttonBox.accepted.connect(self.accept)
        self.buttonBox.rejected.connect(self.reject)
        # QObject.connect(self.buttonBox, SIGNAL("accepted()"), self.accept)
        # QObject.connect(self.buttonBox, SIGNAL("rejected()"), self.reject)
        QMetaObject.connectSlotsByName(self)
        self.setWindowTitle(self.tr('Open demo project') if demo else self.tr('Create new project'))

    def closeEvent(self, event):
        self.closed.emit()

    def accept(self):
        if not self.outputFile():
            QMessageBox.warning(
                self,
                self.tr('Missing database filename'),
                self.tr('Select a filename for the new GeoPackage database.')
            )
            self.GPKG_FILE.setFocus()
            return

        super().accept()

    def outputFile(self):
        dbFile = self.GPKG_FILE.getValue().strip()
        if not dbFile:
            return ''
        expectedSuffix = '.' + self.fileext
        if not dbFile.lower().endswith(expectedSuffix.lower()):
            dbFile += expectedSuffix
        return dbFile

    def getData(self):
        # get output file
        dbFile = self.outputFile()
        crs = self.CRS.getValue()
        return {'dbFile': dbFile, 'crs': crs}
