# -*- coding: utf-8 -*-

import os
from functools import partial
from qgis.core import QgsApplication, QgsGeometry, QgsVectorLayer
from .gis_grid import GisGrid
from .write_pars_to_template import writeParsToTemplate

# Control-point exporter for both grid and vector modes
def exportControlPoints(DBM, simdic, progress):
    """Map control points to active model cells and export ``cells.txt``."""
    progress.setSection(tr('Export control points'))
    cellListFile = os.path.join(simdic['OUTPUTPATH'], 'cells.txt')
    controlPoints = QgsVectorLayer(DBM.DBName + '|layername=idr_control_points', 'Control points', 'ogr')
    if not controlPoints.isValid():
        raise RuntimeError(tr('Unable to load the control-point layer.'))

    if simdic['VECTOR_MODE']:
        domainFile = os.path.join(simdic['OUTPUTPATH'], simdic['SPATIALFOLDER'], 'domain.gpkg')
        if not os.path.isfile(domainFile):
            raise RuntimeError(tr('Export spatial data before exporting control points.'))
        vectorDomain = QgsVectorLayer(domainFile, 'Domain', 'ogr')
        if not vectorDomain.isValid() or 'row_count' not in vectorDomain.fields().names():
            raise RuntimeError(tr('The exported vector domain is invalid.'))
        locateCell = partial(_locateVectorCell, domainFeatures=list(vectorDomain.getFeatures()))
    else:
        domainFile = os.path.join(simdic['OUTPUTPATH'], simdic['SPATIALFOLDER'], 'domain.asc')
        if not os.path.isfile(domainFile):
            raise RuntimeError(tr('Export spatial data before exporting control points.'))
        gridDomain = GisGrid()
        gridDomain.openASC(domainFile)
        if getattr(gridDomain.data, 'size', 0) != gridDomain.nrows * gridDomain.ncols:
            raise RuntimeError(tr('The exported grid domain is invalid.'))
        locateCell = partial(_locateGridCell, domain=gridDomain)

    result = writeControlPointCells(controlPoints, 'id', locateCell, cellListFile, progress)
    progress.setPercentage(100.)
    return result

# Writes the cells.txt file listing control points coordinates
def writeControlPointCells(layer, idField, locateCell, filename, feedback):
    records = ['ID\tX\tY']
    exportedCells = set()
    featureCount = layer.featureCount()
    hasName = 'name' in layer.fields().names()

    for index, feature in enumerate(layer.getFeatures(), 1):
        point = _controlPoint(feature)
        cell = locateCell(point) if point is not None else None
        name = feature['name'] if hasName else feature[idField]
        if cell is None:
            feedback.reportError(tr('Control point %s is outside the computational domain.') % name)
        elif cell in exportedCells:
            feedback.reportError(tr(
                'More than one control point falls in one computational cell. Only the first one will be exported.'
                ))
        else:
            exportedCells.add(cell)
            records.append('%s\t%s\t%s' % (feature[idField], cell[0], cell[1]))

        if featureCount:
            feedback.setProgress(100. * index / featureCount)

    result = {'NUMCELL': len(exportedCells), 'CELLTABLE': '\n'.join(records)}
    writeParsToTemplate(filename, result, 'cells.txt')
    return result

def _locateVectorCell(point, domainFeatures):
    pointGeometry = QgsGeometry.fromPointXY(point)
    for domainFeature in domainFeatures:
        if pointGeometry.intersects(domainFeature.geometry()):
            return domainFeature['row_count'], 1
    return None

def _locateGridCell(point, domain):
    column, row = domain.coordToCell(point.x(), point.y())
    if not (0 <= column < domain.ncols and 0 <= row < domain.nrows):
        return None
    if domain.data[row][column] == domain.nodata:
        return None
    return row + 1, column + 1

def _controlPoint(feature):
    geometry = feature.geometry()
    if not geometry or geometry.isEmpty() or not geometry.isMultipart():
        return None
    points = geometry.asMultiPoint()
    return points[0] if points else None

def tr(sourceText):
    return QgsApplication.translate('IdrAgraTools', sourceText)
