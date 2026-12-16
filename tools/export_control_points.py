# -*- coding: utf-8 -*-
"""Simulation-level control-point export for grid and vector modes."""

import os

from qgis import processing

from .utils import returnExtent


def exportControlPoints(DBM, simdic, progress, tr=None):
    """Export ``cells.txt`` using the processing algorithm for the active mode."""
    if tr is None:
        tr = lambda text: text

    progress.setSection(tr('Export control points'))
    cellListFile = os.path.join(simdic['OUTPUTPATH'], 'cells.txt')
    controlPointMap = DBM.DBName + '|layername=idr_control_points'

    if simdic['VECTOR_MODE']:
        domainFile = os.path.join(
            simdic['OUTPUTPATH'], simdic['SPATIALFOLDER'], 'domain.gpkg')
        if not os.path.isfile(domainFile):
            raise RuntimeError(tr('Export spatial data before exporting control points.'))
        algorithm = 'idragratools:IdragraExportControlPointsVector'
        parameters = {
            'DOMAIN_LAY': domainFile,
            'ROW_COL': 'row_count',
            'CP_LAY': controlPointMap,
            'ID_COL': 'id',
            'DEST_FILE': cellListFile,
        }
    else:
        extent = returnExtent(simdic['EXTENT'])
        if extent is None:
            raise RuntimeError(tr('Set the simulation extent before exporting control points.'))
        algorithm = 'idragratools:IdragraExportControlPointsGrid'
        parameters = {
            'VECTOR_LAY': controlPointMap,
            'RASTER_EXT': extent,
            'CELL_DIM': simdic['CELLSIZE'],
            'DEST_FILE': cellListFile,
        }

    result = processing.run(
        algorithm, parameters, context=None, feedback=progress,
        is_child_algorithm=False)
    progress.setPercentage(100.)
    return result
