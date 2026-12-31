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

from math import ceil, floor, isclose

from qgis.core import QgsRectangle

def returnExtent(extStr):
    ext = None
    try:
        ll,ur = extStr.split(' : ')
        xll,yll = ll.split(',')
        xur, yur = ur.split(',')
        ext = QgsRectangle(float(xll), float(yll), float(xur), float(yur))
    except Exception as e:
        print('In returnExtent, error:',str(e))

    return ext

# Fit whole cells to the domain's extent, making sure the domain's grid is respected
def alignedGridExtent(extent, cell_size, clip=None):
    left, top = extent.xMinimum(), extent.yMaximum()
    cols, rows = round(extent.width() / cell_size), round(extent.height() / cell_size)
    if cols <= 0 or rows <= 0:
        return QgsRectangle()
    grid = QgsRectangle(left, top - rows * cell_size, left + cols * cell_size, top)
    if clip is None:
        return grid

    overlap = grid.intersect(clip)
    if overlap.isEmpty():
        return QgsRectangle()

    def boundary_index(distance, rounding):
        index = distance / cell_size
        nearest = round(index)
        return nearest if isclose(index, nearest, rel_tol=0, abs_tol=1e-8) else rounding(index)

    first_col = max(0, boundary_index(overlap.xMinimum() - left, floor))
    last_col = min(cols, boundary_index(overlap.xMaximum() - left, ceil))
    first_row = max(0, boundary_index(top - overlap.yMaximum(), floor))
    last_row = min(rows, boundary_index(top - overlap.yMinimum(), ceil))
    if first_col >= last_col or first_row >= last_row:
        return QgsRectangle()
    return QgsRectangle(left + first_col * cell_size, top - last_row * cell_size,
                        left + last_col * cell_size, top - first_row * cell_size)

def isLeap(year):
    res = False
    if (((year % 400 == 0) and (year % 100 == 0)) or ((year % 4 == 0) and (year % 100 != 0))):
        res = True

    return res
