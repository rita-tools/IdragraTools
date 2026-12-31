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

import os

from qgis.PyQt import uic
from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import QDialog, QMessageBox
from qgis.core import (
    QgsCoordinateTransform, QgsCsException, QgsFeatureRequest, QgsGeometry, QgsMapLayerProxyModel,
    QgsPointXY, QgsProject, QgsRectangle, QgsWkbTypes,
)
from qgis.gui import QgsRubberBand

from .help_box import style_help_box
from ..tools.utils import alignedGridExtent


def configure_domain_note(label):
    label.setText(QCoreApplication.translate('DomainNote',
        'Note that the simulation may cover a smaller area if input maps do not cover this domain fully.'))
    style_help_box(label)


class CreateGridDialog(QDialog):
    def __init__(self, iface, extent, crs, cell_size, mask):
        super().__init__(iface.mainWindow())
        uic.loadUi(os.path.join(os.path.dirname(__file__), 'create_grid_dialog.ui'), self)
        configure_domain_note(self.DOMAIN_NOTE)
        self.canvas = iface.mapCanvas()
        self.EXTENT_GRP.setMapCanvas(self.canvas)
        self.EXTENT_GRP.setOutputCrs(crs)
        self.EXTENT_GRP.setOriginalExtent(extent, crs)
        self.EXTENT_GRP.setOutputExtentFromUser(extent, crs)
        self.CELLSIZE_SB.setValue(cell_size)
        self.MASK_LAYER.setFilters(QgsMapLayerProxyModel.PolygonLayer)
        self.MASK_LAYER.setAllowEmptyLayer(True, self.tr('No mask'))
        self.MASK_LAYER.setLayer(mask)
        self.preview = QgsRubberBand(self.canvas, QgsWkbTypes.LineGeometry)
        self.preview.setStrokeColor(QColor(30, 106, 165))
        self.preview.setWidth(2)

        self.PREVIEW_CB.toggled.connect(self.drawGrid)
        self.EXTENT_GRP.extentChanged.connect(self.drawGrid)
        self.CELLSIZE_SB.valueChanged.connect(self.drawGrid)
        self.MASK_LAYER.layerChanged.connect(self.drawGrid)
        self.buttonBox.accepted.connect(self.accept)
        self.buttonBox.rejected.connect(self.reject)
        self.finished.connect(lambda: self.canvas.scene().removeItem(self.preview))
        self.drawGrid()

    def getData(self):
        extent = self.EXTENT_GRP.outputExtent()
        return extent, self.EXTENT_GRP.outputCrs(), self.CELLSIZE_SB.value(), self.MASK_LAYER.currentLayer()

    def accept(self):
        extent, crs, size, _ = self.getData()
        if not crs.isValid() or alignedGridExtent(extent, size).isEmpty():
            QMessageBox.warning(self, self.windowTitle(), self.tr('Choose an extent that fits at least one grid cell.'))
            return
        super().accept()

    def drawGrid(self):
        self.preview.reset(QgsWkbTypes.LineGeometry)
        if not self.PREVIEW_CB.isChecked():
            return
        extent, crs, size, mask = self.getData()
        if not crs.isValid() or extent.isEmpty():
            return

        mask_geometry = None
        if mask is not None:
            if not mask.crs().isValid():
                return
            context = QgsProject.instance().transformContext()
            try:
                transform = QgsCoordinateTransform(mask.crs(), crs, context)
                extent = alignedGridExtent(extent, size, transform.transformBoundingBox(mask.extent()))
            except QgsCsException:
                return
            if extent.isEmpty():
                return
            request = QgsFeatureRequest().setDestinationCrs(crs, context).setFilterRect(extent)
            request.setNoAttributes()
            mask_geometry = QgsGeometry.unaryUnion([feature.geometry() for feature in mask.getFeatures(request)])
            if mask_geometry.isEmpty():
                return
        else:
            extent = alignedGridExtent(extent, size)

        rows = round(extent.height() / size)
        cols = round(extent.width() / size)
        if min(rows, cols) < 1:
            return

        left, top = extent.xMinimum(), extent.yMaximum()
        right, bottom = left + cols * size, top - rows * size
        if rows + cols > 500:
            footprint = QgsGeometry.fromRect(QgsRectangle(left, bottom, right, top))
            if mask_geometry is not None:
                footprint = footprint.intersection(mask_geometry)
            grid = footprint.convertToType(QgsWkbTypes.LineGeometry, True)
        else:
            lines = [[QgsPointXY(left + col * size, top), QgsPointXY(left + col * size, bottom)]
                     for col in range(cols + 1)]
            lines.extend([QgsPointXY(left, top - row * size), QgsPointXY(right, top - row * size)]
                         for row in range(rows + 1))
            grid = QgsGeometry.fromMultiPolylineXY(lines)
            if mask_geometry is not None:
                grid = grid.intersection(mask_geometry)
                grid.convertGeometryCollectionToSubclass(QgsWkbTypes.LineGeometry)
        self.preview.setToGeometry(grid, crs)
