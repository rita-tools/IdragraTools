from osgeo import gdal
from qgis.core import QgsProcessingUtils


def translateRaster(source, crs, extent, cellSize):
	"""Clip/resample a raster without losing GDAL subdataset information."""
	output = QgsProcessingUtils.generateTempFilename('OUTPUT.tif')
	options = gdal.TranslateOptions(
		format='GTiff',
		outputType=gdal.GDT_Float32,
		outputSRS=crs.toWkt(),
		projWin=[extent.xMinimum(), extent.yMaximum(), extent.xMaximum(), extent.yMinimum()],
		xRes=cellSize,
		yRes=cellSize,
	)
	dataset = gdal.Translate(output, source, options=options)
	if dataset is None:
		raise RuntimeError('Unable to translate raster source: %s' % source)
	dataset.FlushCache()
	dataset = None
	return output
