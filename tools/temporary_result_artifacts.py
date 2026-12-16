# -*- coding: utf-8 -*-
import os
import re
import tempfile

from osgeo import gdal
from qgis.core import QgsProcessingUtils

# Deals with temporary artifacts created for visualization of simulation results
class TemporaryResultArtifacts:
    """Create visualization artifacts which live until the QGIS process exits.

    This class deliberately does not cache or deduplicate artifacts. Numerical
    result reuse belongs to ``SimulationResultStore``; these files merely keep
    already-created QGIS layers readable for the remainder of the session.
    """

    # Creates a subdirectory of QGIS's temporary folder for storing IdrAgraTools results artifacts
    def __init__(self):
        self.root = tempfile.mkdtemp(prefix='idragratools_results_', dir=QgsProcessingUtils.tempFolder())

    # Uses "name" and "suffix" to create a path, verify it's available, and returns it so that GDAL can place its artifact there
    def new_path(self, name, suffix):
        safe_name = re.sub(r'[^A-Za-z0-9_.-]+', '_', str(name)).strip('_.')
        handle, path = tempfile.mkstemp(prefix=(safe_name or 'result') + '_', suffix=suffix, dir=self.root)
        os.close(handle)
        os.remove(path)
        return path

    # Takes several IdrAgra's .asc outputs and loads them as a multiband virtual raster (done through a small .vrt file)
    def build_temporal_raster_stack(self, variable, dated_paths):
        series = list(dated_paths)
        if not series:
            raise ValueError('No raster outputs were supplied for %s.' % variable)
        vrt_path = self.new_path(variable, '.vrt')
        dataset = gdal.BuildVRT(vrt_path, [path for unusedTimestamp, path in series], separate=True)
        if dataset is None:
            raise RuntimeError('Unable to build temporal raster stack for %s.' % variable)
        for band_number, (timestamp, unusedPath) in enumerate(series, 1):
            dataset.GetRasterBand(band_number).SetDescription(timestamp.strftime('%Y-%m-%d')) # Just a description; not actually used by the visualizer
        dataset.FlushCache()
        dataset = None
        return vrt_path

    # Writes a calculated array while preserving the grid definition of a model output
    def write_raster_array(self, reference_path, array, name):
        source = gdal.Open(reference_path)
        if source is None:
            raise RuntimeError('Unable to open reference raster: %s' % reference_path)
        output_path = self.new_path(name, '.tif')
        destination = gdal.GetDriverByName('GTiff').Create(
            output_path, source.RasterXSize, source.RasterYSize, 1,
            gdal.GDT_Float32, options=['COMPRESS=DEFLATE'])
        destination.SetGeoTransform(source.GetGeoTransform())
        destination.SetProjection(source.GetProjection())
        band = destination.GetRasterBand(1)
        band.SetNoDataValue(-9999)
        band.WriteArray(array)
        band.FlushCache()
        destination = None
        source = None
        return output_path

