# -*- coding: utf-8 -*-
"""Display metadata derived from raster simulation-result series."""

import numpy as np
from osgeo import gdal


# Computes the minimum and maximum values across a stack of rasters, to properly set the color ramp
def raster_value_range(dated_paths):
    minimum = None
    maximum = None
    for unused_timestamp, path in dated_paths:
        dataset = gdal.Open(path, gdal.GA_ReadOnly)
        if dataset is None:
            raise RuntimeError('Unable to open raster: %s' % path)
        band = dataset.GetRasterBand(1)
        values = band.ReadAsArray()
        nodata = band.GetNoDataValue()
        dataset = None
        valid_mask = np.isfinite(values)
        if nodata is not None:
            valid_mask = np.logical_and(valid_mask, values != nodata)
        valid = values[valid_mask]
        if not valid.size:
            continue
        current_minimum = float(np.min(valid))
        current_maximum = float(np.max(valid))
        minimum = current_minimum if minimum is None else min(minimum, current_minimum)
        maximum = current_maximum if maximum is None else max(maximum, current_maximum)
    if minimum is None:
        raise ValueError('No finite raster values were found.')
    return minimum, maximum
