"""Configure and resolve the project's computational domain."""

import os

from qgis.core import (
    QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsCsException, QgsDistanceArea,
    QgsFeature, QgsFeatureRequest, QgsGeometry, QgsMapLayerProxyModel, QgsPointXY, QgsProject,
    QgsRasterLayer, QgsRectangle, QgsSpatialIndex, QgsVectorLayer, QgsWkbTypes,
)
from qgis.gui import QgsMapLayerComboBox
from qgis.PyQt.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QMessageBox, QToolButton,
)

from ..forms.create_grid_dialog import CreateGridDialog, configure_domain_note
from .utils import alignedGridExtent, returnExtent


class Domain:
    def __init__(self, plugin):
        self.plugin = plugin

    @property
    def SIMDIC(self):
        return self.plugin.SIMDIC

    @property
    def iface(self):
        return self.plugin.iface

    def tr(self, text):
        return self.plugin.tr(text)

    def importDomainMap(self):
        title = self.tr('Define domain (polygons)')
        window = self.iface.mainWindow()
        target = self.plugin.getVectorLayerByName('idr_domainmap')
        dialog = QDialog(window)
        dialog.setWindowTitle(title)
        layout = QFormLayout(dialog)
        layers = QgsMapLayerComboBox(dialog)
        layers.setFilters(QgsMapLayerProxyModel.PolygonLayer)
        layers.setExceptedLayerList([target])
        browse = QToolButton(dialog)
        browse.setText('…')
        browse.setToolTip(self.tr('Browse for a shapefile'))
        browse.setAccessibleName(browse.toolTip())
        source_row = QHBoxLayout()
        source_row.addWidget(layers, 1)
        source_row.addWidget(browse)
        layout.addRow(self.tr('Polygons source'), source_row)
        note = QLabel()
        configure_domain_note(note)
        layout.addRow(note)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addRow(buttons)
        shapefile = ''

        def update_ok():
            buttons.button(QDialogButtonBox.Ok).setEnabled(layers.currentLayer() is not None or bool(shapefile))

        def browse_shapefile():
            nonlocal shapefile
            path, _ = QFileDialog.getOpenFileName(dialog, title, '', self.tr('Shapefiles (*.shp)'))
            if path:
                shapefile = path
                layers.setAdditionalItems([os.path.basename(path)])
                layers.setCurrentIndex(layers.count() - 1)
                update_ok()

        browse.clicked.connect(browse_shapefile)
        layers.currentIndexChanged.connect(update_ok)
        update_ok()
        if not dialog.exec():
            return

        source = layers.currentLayer()
        if source is None:
            source = QgsVectorLayer(shapefile, os.path.basename(shapefile), 'ogr')
        if (not source.isValid() or source.geometryType() != QgsWkbTypes.PolygonGeometry
                or not source.crs().isValid()):
            QMessageBox.warning(window, title, self.tr('Choose a polygon shapefile with a valid CRS.'))
            return
        if not target.isValid() or not target.crs().isValid() or target.isEditable():
            QMessageBox.warning(window, title, self.tr('The domain layer must be valid and out of edit mode.'))
            return

        project = QgsProject.instance()
        transform = QgsCoordinateTransform(source.crs(), target.crs(), project)
        area = QgsDistanceArea()
        area.setSourceCrs(target.crs(), project.transformContext())
        area.setEllipsoid('WGS84')
        features = []
        invalid = []
        for element_id, feature in enumerate(source.getFeatures(), 1):
            geometry = feature.geometry()
            try:
                if not geometry.isEmpty() and geometry.isGeosValid():
                    geometry.transform(transform)
                    if geometry.isGeosValid():
                        if QgsWkbTypes.isMultiType(target.wkbType()):
                            geometry.convertToMultiType()
                        new_feature = QgsFeature(target.fields())
                        new_feature.setGeometry(geometry)
                        new_feature['id'] = element_id
                        new_feature['area_m2'] = area.measureArea(geometry)
                        features.append(new_feature)
                        continue
            except QgsCsException:
                pass
            invalid.append(str(feature.id()))

        if invalid:
            QMessageBox.warning(window, title,
                                self.tr('Invalid geometry or CRS transform in %d feature(s). Feature IDs: %s')
                                % (len(invalid), ', '.join(invalid[:10])))
            return
        if not features:
            QMessageBox.warning(window, title, self.tr('The shapefile has no polygon features.'))
            return

        if self.replaceDomainFeatures(target, features, title):
            self.SIMDIC.update(VECTOR_MODE=1, DOMAIN_GRID_EXTENT='', DOMAIN_GRID_CRS='', DOMAIN_USE_MASK=False,
                               DOMAIN_MASK_LAYER='')
            self.plugin.updatePars()

    def replaceDomainFeatures(self, target, features, title):
        window = self.iface.mainWindow()
        request = QgsFeatureRequest().setNoAttributes()
        request.setFlags(QgsFeatureRequest.NoGeometry)
        old_ids = [feature.id() for feature in target.getFeatures(request)]
        if old_ids and QMessageBox.question(window, title, self.tr('Replace the existing domain polygons?'),
                                              QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return False
        if not target.startEditing():
            QMessageBox.warning(window, title, self.tr('Unable to edit the domain layer.'))
            return False
        if ((old_ids and not target.deleteFeatures(old_ids))
                or not target.addFeatures(features) or not target.commitChanges()):
            errors = '; '.join(target.commitErrors())
            target.rollBack()
            QMessageBox.warning(window, title, errors or self.tr('Unable to replace the domain polygons.'))
            return False

        target.updateExtents()
        target.triggerRepaint()
        node = QgsProject.instance().layerTreeRoot().findLayer(target.id())
        if node is not None:
            node.setItemVisibilityChecked(True)
        return True

    def domainGridExtent(self):
        extent = self.SIMDIC['DOMAIN_GRID_EXTENT']
        if extent is None and not self.SIMDIC['VECTOR_MODE']:
            extent = self.SIMDIC['EXTENT']
        return returnExtent(extent) if extent else None

    def gridMaskLayer(self):
        if self.SIMDIC['VECTOR_MODE']:
            return None
        layer_id = self.SIMDIC['DOMAIN_MASK_LAYER']
        if layer_id is not None:
            if not layer_id:
                return None
            layer = QgsProject.instance().mapLayer(layer_id)
            if layer is None or not layer.isValid() or layer.featureCount() <= 0:
                raise RuntimeError(self.tr('The selected grid mask is missing or empty. Choose a mask in Define domain (regular grid).'))
            return layer
        if self.SIMDIC['DOMAIN_USE_MASK']:
            layer = self.plugin.getVectorLayerByName('idr_domainmap')
            if layer.isValid() and layer.featureCount() > 0:
                return layer
        return None

    def createDomainMap(self):
        title = self.tr('Define domain (regular grid)')
        window = self.iface.mainWindow()
        target = self.plugin.getVectorLayerByName('idr_domainmap')
        if not target.isValid() or not target.crs().isValid() or target.isEditable():
            QMessageBox.warning(window, title, self.tr('The domain layer must be valid and out of edit mode.'))
            return
        extent = self.domainGridExtent()
        project = QgsProject.instance()
        stored_crs = self.SIMDIC['DOMAIN_GRID_CRS']
        crs = QgsCoordinateReferenceSystem(stored_crs) if stored_crs else project.crs()
        try:
            suggested, input_crs = self.gridReferenceGeometry()
            if extent is not None and crs.isValid() and crs != input_crs:
                extent = QgsCoordinateTransform(crs, input_crs, project).transformBoundingBox(extent)
            extent, crs = extent if extent is not None else suggested, input_crs
        except RuntimeError:
            if extent is None or not crs.isValid():
                canvas = self.iface.mapCanvas()
                extent, crs = canvas.extent(), canvas.mapSettings().destinationCrs()
        except QgsCsException as error:
            QMessageBox.warning(window, title, str(error))
            return

        try:
            mask = self.gridMaskLayer()
        except RuntimeError:
            mask = None
        excluded = [layer for layer in project.mapLayers().values() if layer.source() == target.source()]
        if mask is not None and mask.source() == target.source():
            mask = None
        dlg = CreateGridDialog(self.iface, extent, crs, self.SIMDIC['CELLSIZE'], mask)
        dlg.MASK_LAYER.setExceptedLayerList(excluded)
        if dlg.exec():
            extent, crs, size, mask = dlg.getData()
            try:
                features = self.createGridFeatures(target, extent, crs, size, mask)
            except (QgsCsException, RuntimeError) as error:
                QMessageBox.warning(window, title, str(error))
                return
            if not features:
                QMessageBox.warning(window, title, self.tr('The extent and mask contain no grid cells.'))
                return
            if not self.replaceDomainFeatures(target, features, title):
                return
            self.SIMDIC.update(VECTOR_MODE=0, DOMAIN_GRID_EXTENT=extent.toString(16),
                               DOMAIN_GRID_CRS=crs.authid() or crs.toWkt(), DOMAIN_MASK_LAYER=mask.id() if mask else '',
                               CELLSIZE=size)
            self.plugin.updatePars()
            message = self.tr('Grid saved with boundary mask: %s') % mask.name() if mask else self.tr('Grid saved without a boundary mask.')
            self.iface.messageBar().pushSuccess(self.tr('Regular grid'), message)

    def createGridFeatures(self, target, extent, crs, size, mask):
        project = QgsProject.instance()
        mask_index = None
        if mask is not None:
            if not mask.crs().isValid():
                raise RuntimeError(self.tr('The mask layer must have a valid CRS.'))
            transform = QgsCoordinateTransform(mask.crs(), crs, project)
            extent = alignedGridExtent(extent, size, transform.transformBoundingBox(mask.extent()))
            if extent.isEmpty():
                return []
            request = QgsFeatureRequest().setDestinationCrs(crs, project.transformContext()).setFilterRect(extent)
            request.setNoAttributes()
            mask_index = QgsSpatialIndex(mask.getFeatures(request), flags=QgsSpatialIndex.FlagStoreFeatureGeometries)
        else:
            extent = alignedGridExtent(extent, size)

        transform = QgsCoordinateTransform(crs, target.crs(), project)
        area = QgsDistanceArea()
        area.setSourceCrs(target.crs(), project.transformContext())
        area.setEllipsoid('WGS84')
        fields = target.fields()
        multipart = QgsWkbTypes.isMultiType(target.wkbType())
        features = []
        for row in range(round(extent.height() / size)):
            top = extent.yMaximum() - row * size
            for col in range(round(extent.width() / size)):
                left = extent.xMinimum() + col * size
                if mask_index is not None:
                    center = QgsGeometry.fromPointXY(QgsPointXY(left + size / 2, top - size / 2))
                    if not any(mask_index.geometry(fid).intersects(center)
                               for fid in mask_index.intersects(center.boundingBox())):
                        continue
                geometry = QgsGeometry.fromRect(QgsRectangle(left, top - size, left + size, top))
                geometry.transform(transform)
                if multipart:
                    geometry.convertToMultiType()
                feature = QgsFeature(fields)
                feature.setGeometry(geometry)
                feature['id'] = len(features) + 1
                feature['area_m2'] = area.measureArea(geometry)
                features.append(feature)
        return features

    def simulationUsesPolygons(self):
        return bool(self.SIMDIC['VECTOR_MODE'] and not self.SIMDIC['SIM_AUTO_GRID'])

    def simulationCellSize(self):
        return self.SIMDIC['SIM_AUTO_CELL_SIZE'] if self.SIMDIC['SIM_AUTO_GRID'] else self.SIMDIC['CELLSIZE']

    def gridReferenceGeometry(self, mode=None, capillaryFlag=None, *, include_mask=True):
        """Return the common extent and CRS of inputs required by grid mode."""
        mode = int(self.SIMDIC['MODE'] if mode is None else mode)
        capillaryFlag = self.SIMDIC['CAPILLARYFLAG'] if capillaryFlag is None else capillaryFlag
        capillaryRise = str(capillaryFlag).upper() in ('1', 'T', 'TRUE')

        inputs = [
            (self.tr('Soils map'), self.plugin.getVectorLayerByName('idr_soilmap')),
            (self.tr('Land-use map'), self.plugin.getVectorLayerByName('idr_usemap')),
        ]
        if mode > 0:
            inputs.append((self.tr('Irrigation methods map'), self.plugin.getVectorLayerByName('idr_irrmap')))
        if mode == 1:
            inputs.append((self.tr('Irrigation units map'), self.plugin.getVectorLayerByName('idr_distrmap')))

        elevationSource = 'GPKG:' + self.SIMDIC['DBFILE'] + ':elevation'
        elevationLayer = QgsRasterLayer(elevationSource, 'elevation', 'gdal')
        if capillaryRise or elevationLayer.isValid() or 'elevation' in self.SIMDIC['ELEVMAP']:
            inputs.append((self.tr('Elevation'), elevationLayer))
        if capillaryRise:
            if not self.SIMDIC['WATERTABLEMAP']:
                raise RuntimeError(self.tr('Capillary rise is enabled, but no water-table map is available.'))
            for name in self.SIMDIC['WATERTABLEMAP']:
                source = 'GPKG:' + self.SIMDIC['DBFILE'] + ':' + name
                inputs.append((self.tr('Water table %s') % name,
                               QgsRasterLayer(source, name, 'gdal')))

        mask = self.gridMaskLayer() if include_mask else None
        if mask is not None:
            inputs.append((self.tr('Boundary mask'), mask))

        commonExtent = None
        referenceCrs = None
        referenceName = ''
        for name, layer in inputs:
            if layer is None or not layer.isValid():
                raise RuntimeError(self.tr('Unable to load required grid input: %s.') % name)
            if isinstance(layer, QgsVectorLayer) and layer.featureCount() == 0:
                raise RuntimeError(self.tr('Required grid input has no features: %s.') % name)
            crs = layer.crs()
            if not crs.isValid():
                raise RuntimeError(self.tr('Required grid input has no valid CRS: %s.') % name)
            if referenceCrs is None:
                referenceCrs = crs
                referenceName = name
            elif crs != referenceCrs:
                raise RuntimeError(self.tr(
                    'Grid input CRS mismatch: %s uses %s, while %s uses %s.') %
                    (name, crs.authid() or crs.description(), referenceName,
                     referenceCrs.authid() or referenceCrs.description()))

            layerExtent = layer.extent()
            if layerExtent.width() <= 0 or layerExtent.height() <= 0:
                raise RuntimeError(self.tr('Required grid input has no valid extent: %s.') % name)
            commonExtent = QgsRectangle(layerExtent) if commonExtent is None else commonExtent.intersect(layerExtent)
            if commonExtent.width() <= 0 or commonExtent.height() <= 0:
                raise RuntimeError(self.tr('The required grid inputs do not overlap.'))

        return commonExtent, referenceCrs

    def simulationGridGeometry(self, mode=None, capillaryFlag=None, *, automatic=None):
        if automatic is None:
            automatic = self.SIMDIC['SIM_AUTO_GRID']
        extent, crs = self.gridReferenceGeometry(mode, capillaryFlag, include_mask=not automatic)
        if automatic:
            return extent, crs
        requested = self.domainGridExtent()
        if requested is not None:
            configured_crs = self.SIMDIC['DOMAIN_GRID_CRS']
            if configured_crs and QgsCoordinateReferenceSystem(configured_crs) != crs:
                raise RuntimeError(self.tr('The grid CRS differs from the simulation inputs. Redefine the grid in the input CRS.'))
            extent = alignedGridExtent(requested, self.SIMDIC['CELLSIZE'], extent)
            if extent.isEmpty():
                raise RuntimeError(self.tr('The selected grid extent does not overlap the required inputs.'))
        return extent, crs
