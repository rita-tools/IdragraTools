# -*- coding: utf-8 -*-
# Add and delete rasters from the project database (used by manage_rasters_dialog.py)

import os
import sqlite3
import processing
from contextlib import closing
from qgis.core import (
    QgsCoordinateTransform, QgsCsException, QgsProcessingException, QgsProject, QgsRasterLayer,
    QgsRasterBlockFeedback, QgsRasterFileWriter, QgsRasterPipe, QgsRasterProjector,
)
from .sql_utils import quote_identifier


def deleteRasterFromDB(tableName, DBM):
    """Remove a registered raster and its metadata in one transaction."""
    try:
        if not os.path.isfile(DBM.DBName):
            return 'The project database does not exist.'
        with closing(sqlite3.connect(DBM.DBName)) as connection, connection:
            connection.execute('BEGIN IMMEDIATE')
            exists = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type IN ('table', 'view') AND name = ? COLLATE NOCASE",
                (tableName,),
            ).fetchone()
            if not exists:
                return ''

            raster = connection.execute(
                "SELECT c.table_name FROM gpkg_contents AS c "
                "JOIN gpkg_tile_matrix_set AS m ON m.table_name = c.table_name "
                "WHERE c.table_name = ? COLLATE NOCASE AND c.data_type IN ('tiles', '2d-gridded-coverage')",
                (tableName,),
            ).fetchone()
            if not raster:
                return 'The selected table is not a registered GeoPackage raster: %s' % tableName
            name, = raster

            metadata = (
                ('gpkg_2d_gridded_tile_ancillary',
                 'DELETE FROM gpkg_2d_gridded_tile_ancillary WHERE tpudt_name = ?'),
                ('gpkg_2d_gridded_coverage_ancillary',
                 'DELETE FROM gpkg_2d_gridded_coverage_ancillary WHERE tile_matrix_set_name = ?'),
                ('gpkg_metadata_reference', 'DELETE FROM gpkg_metadata_reference WHERE table_name = ?'),
                ('gpkg_extensions', 'DELETE FROM gpkg_extensions WHERE table_name = ?'),
            )
            for table, statement in metadata:
                if connection.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
                ).fetchone():
                    connection.execute(statement, (name,))
            connection.execute('DELETE FROM gpkg_tile_matrix WHERE table_name = ?', (name,))
            connection.execute('DELETE FROM gpkg_tile_matrix_set WHERE table_name = ?', (name,))
            connection.execute('DELETE FROM gpkg_contents WHERE table_name = ?', (name,))
            # SQLite removes the table's triggers and sequence entry with the table.
            connection.execute('DROP TABLE main.' + quote_identifier(name))
    except (sqlite3.Error, ValueError) as error:
        return str(error)
    return ''


def importRasterInDB(DBM, rasterFileName, tableName, crs=None, extension=None):
    rasterFilePath = rasterFileName

    if DBM is not None:
        source = QgsRasterLayer(rasterFileName, tableName, 'gdal')
        if not source.isValid():
            raise RuntimeError('Unable to open the selected raster.')
        sExtent = source.extent()
        if extension is None or extension.isNull():
            extension = sExtent
        else:
            if crs is None or not crs.isValid() or not source.crs().isValid():
                raise RuntimeError('A valid CRS is required for both the clipping extent and the source raster.')
            if crs != source.crs():
                transform = QgsCoordinateTransform(crs, source.crs(), QgsProject.instance())
                try:
                    extension = transform.transformBoundingBox(extension)
                except QgsCsException as error:
                    raise RuntimeError('Unable to transform the clipping extent to the raster CRS: %s' % error) from error
            extension = sExtent.intersect(extension)
            if extension.isEmpty():
                raise RuntimeError('The selected clipping extent does not overlap the source raster. '
                                   'Choose another extent or use the full raster extent.')

        ulx = extension.xMinimum()
        uly = extension.yMaximum()
        lrx = extension.xMaximum()
        lry = extension.yMinimum()
        extraString = '-projwin %s %s %s %s ' % (ulx, uly, lrx, lry)

        # ds = ogr.Open(gpkgFile, True)
        # gdal.GetDriverByName('GPKG').Create(gpkgFile, 1, 1, 1)
        # print('gpkgFile', gpkgFile)
        # first convert file format
        algresult = processing.run("gdal:translate",
                                   {'INPUT': rasterFileName, 'TARGET_CRS': None, 'NODATA': None,
                                    'COPY_SUBDATASETS': False, 'OPTIONS': '', 'EXTRA': extraString, 'DATA_TYPE': 6,
                                    'OUTPUT': 'TEMPORARY_OUTPUT'},
                                   context=None,
                                   feedback=None,
                                   is_child_algorithm=False)

        source = QgsRasterLayer(algresult['OUTPUT'], tableName, 'gdal')
        if not source.isValid():
            raise RuntimeError('Unable to open the clipped raster.')

        soil_map = DBM.getTableAsLayer('idr_soilmap')
        if soil_map is None or not soil_map.isValid():
            raise RuntimeError('Unable to read the IdrAgra soil map to determine the grid CRS.')
        target_crs = soil_map.crs()
        if not target_crs.isValid() or not source.crs().isValid():
            raise RuntimeError('A valid CRS is required for the IdrAgra soil map and the source raster.')
        if source.crs() != target_crs:
            try:
                warped = processing.run('gdal:warpreproject', {
                    'INPUT': source,
                    'TARGET_CRS': target_crs,
                    'RESAMPLING': 1,  # Bilinear interpolation for continuous elevation values.
                    'OUTPUT': 'TEMPORARY_OUTPUT',
                })
            except QgsProcessingException as error:
                raise RuntimeError('Unable to reproject the raster to the IdrAgra grid CRS: %s' % error) from error
            source = QgsRasterLayer(warped['OUTPUT'], tableName, 'gdal')
            if not source.isValid() or source.crs() != target_crs:
                raise RuntimeError('Unable to load the reprojected raster in the IdrAgra grid CRS.')

        rfeedback = QgsRasterBlockFeedback()
        gpkgFile = DBM.DBName
        if source.isValid():
            provider = source.dataProvider()
            fw = QgsRasterFileWriter(gpkgFile)
            fw.setOutputFormat('gpkg')
            fw.setCreateOptions(["RASTER_TABLE=" + str(tableName), 'APPEND_SUBDATASET=YES'])

            pipe = QgsRasterPipe()

            if pipe.set(provider.clone()) is True:
                projector = QgsRasterProjector()
                projector.setCrs(provider.crs(), provider.crs())
                if pipe.insert(2, projector) is True:
                    msg = deleteRasterFromDB(tableName, DBM)
                    if msg:
                        raise RuntimeError(msg)
                    # print('provider',provider.xSize(),provider.ySize(),provider.extent(),provider.crs())
                    error = fw.writeRaster(pipe, provider.xSize(), provider.ySize(), provider.extent(),
                                           provider.crs(), rfeedback)
                    if error > 0:
                        details = '\n'.join(rfeedback.errors())
                        raise RuntimeError(details or 'Unable to write the raster to the GeoPackage.')
                    else:
                        #gpkgFile = relpath(gpkgFile, QgsProject.instance().absolutePath())
                        gpkgFile = os.path.basename(gpkgFile)
                        #rasterFilePath = 'GPKG:' + gpkgFile + ':' + tableName
                        rasterFilePath =os.path.join('.',gpkgFile) + ':' + tableName
                # rasterFilePath = rasterFilePath.replace('\\', '/')
                # if layName:
                #    self.loadRaster(rasterFilePath, layName, layGroup)
    # if QgsProject.instance().filePathStorage()==1:
    #     # get relative path to the project
    #     rasterFilePath = relpath(rasterFilePath, QgsProject.instance().absolutePath())

    return rasterFilePath.replace('\\', '/')
