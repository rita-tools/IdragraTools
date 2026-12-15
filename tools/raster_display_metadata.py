# -*- coding: utf-8 -*-
"""Display metadata derived from raster simulation-result series."""

import numpy as np


# Computes the minimum and maximum values across a stack of rasters, to properly set the color ramp
def raster_value_range(dated_paths):
    minimum = None
    maximum = None
    for unused_timestamp, path in dated_paths:
        values = np.loadtxt(path, dtype=float, skiprows=6)
        valid = values[np.logical_and(values != -9999, np.isfinite(values))]
        if not valid.size:
            continue
        current_minimum = float(np.min(valid))
        current_maximum = float(np.max(valid))
        minimum = current_minimum if minimum is None else min(minimum, current_minimum)
        maximum = current_maximum if maximum is None else max(maximum, current_maximum)
    if minimum is None:
        raise ValueError('No finite raster values were found.')
    return minimum, maximum
