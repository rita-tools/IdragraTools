import os

from qgis.core import (QgsMapLayer, QgsProviderRegistry, QgsRasterLayer, QgsVectorLayer, QgsWkbTypes)
from qgis.PyQt.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel,
                                 QMessageBox, QPushButton, QHeaderView, QTableWidget, QToolButton, QVBoxLayout, QWidget)


#%PS%: importer dialog for yearly maps used for landuse and irrigation methods. It supports both vectors and rasters.
class ImportTemporalMapsDialog(QDialog):

    def __init__(self, parent, layers, years, title, settings=None, existingYears=()):
        super().__init__(parent)
        self.layers = dict(layers)
        self.years = sorted({int(year) for year in years if str(year).strip()})
        self.settings = settings
        self.existingYears = set(existingYears)
        self.overwriteYears = set()
        self.sourceType = None
        self.setWindowTitle(title)
        self.resize(760, 360)

        layout = QVBoxLayout(self)
        self.table = QTableWidget(0, 5, self)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        layout.addWidget(self.table)
        self.note = QLabel()
        layout.addWidget(self.note)
        self.updateModeLabels()

        actions = QHBoxLayout()
        addButton = QPushButton(self.tr('Add map'))
        addButton.clicked.connect(self.addRow)
        actions.addWidget(addButton)
        actions.addStretch()
        layout.addLayout(actions)

        buttons = QDialogButtonBox(QDialogButtonBox.Cancel | QDialogButtonBox.Ok)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.addRow()

    def layerType(self, layer):
        if layer and layer.type() == QgsMapLayer.RasterLayer:
            return 'raster'
        if (layer and layer.type() == QgsMapLayer.VectorLayer
                and layer.geometryType() == QgsWkbTypes.PolygonGeometry):
            return 'vector'
        return None

    def updateModeLabels(self):
        if self.sourceType == 'raster':
            labels = [self.tr('Source layer (vector/raster)'), self.tr('Value band'), '',
                      self.tr('Applies from'), '']
            self.note.setText(self.tr('Raster values are used as class IDs.'))
            self.table.setColumnHidden(2, True)
        else:
            labels = [self.tr('Source layer (vector/raster)'), self.tr('ID column *'),
                      self.tr('Name column *'), self.tr('Applies from'), '']
            self.note.setText(self.tr(
                '*: either ID or name must be provided; the other column is optional.'))
            self.table.setColumnHidden(2, False)
        self.table.setHorizontalHeaderLabels(labels)

    def setSourceType(self, sourceType):
        if self.sourceType and self.sourceType != sourceType:
            raise ValueError(self.tr('Use either vector maps or raster maps, not both.'))
        if sourceType and not self.sourceType:
            self.sourceType = sourceType
            self.updateModeLabels()

    def addRow(self, sourceName=None):
        row = self.table.rowCount()
        self.table.insertRow(row)

        sourceWidget = QWidget()
        sourceLayout = QHBoxLayout(sourceWidget)
        sourceLayout.setContentsMargins(0, 0, 0, 0)
        sourceLayout.setSpacing(2)
        source = QComboBox()
        source.addItem(self.tr('Select a source'), None)
        for name in self.layers:
            source.addItem(name, name)
        if sourceName in self.layers:
            source.setCurrentIndex(source.findData(sourceName))
        source.currentTextChanged.connect(lambda _text, widget=source: self.updateSourceFields(widget))
        sourceLayout.addWidget(source)
        browse = QToolButton()
        browse.setText('...')
        browse.setToolTip(self.tr('Load a polygon or raster layer from file'))
        browse.clicked.connect(lambda _checked=False, combo=source: self.loadSourceFromFile(combo))
        sourceLayout.addWidget(browse)
        sourceWidget.sourceCombo = source
        self.table.setCellWidget(row, 0, sourceWidget)

        self.table.setCellWidget(row, 1, QComboBox())
        self.table.setCellWidget(row, 2, QComboBox())

        year = QComboBox()
        year.setEditable(True)
        year.addItem(self.tr('Baseline'), None)
        for value in self.years:
            year.addItem(str(value), value)
        self.table.setCellWidget(row, 3, year)

        remove = QToolButton()
        remove.setText('\u00d7')
        remove.setToolTip(self.tr('Remove map'))
        remove.setAccessibleName(self.tr('Remove map'))
        remove.setStyleSheet(
            'QToolButton { color: #a51d1d; background-color: #f9dddd; '
            'border: 1px solid #e6aaaa; border-radius: 3px; font-weight: bold; } '
            'QToolButton:hover { background-color: #f3c4c4; }')
        remove.clicked.connect(lambda _checked=False, button=remove: self.removeRow(button))
        self.table.setCellWidget(row, 4, remove)
        self.updateFields(row)

    def loadSourceFromFile(self, targetCombo):
        directory = self.settings.value('lastPath', '') if self.settings else ''
        providerRegistry = QgsProviderRegistry.instance()
        if providerRegistry is None:
            QMessageBox.warning(self, self.tr('Unable to add map'),
                                self.tr('QGIS data providers are not available.'))
            return
        filters = '%s;;%s' % (providerRegistry.fileVectorFilters(),
                              providerRegistry.fileRasterFilters())
        filePath, _filter = QFileDialog.getOpenFileName(
            self, self.tr('Select source map'), directory, filters)
        if not filePath:
            return
        layer = QgsVectorLayer(filePath, os.path.splitext(os.path.basename(filePath))[0], 'ogr')
        if not layer.isValid() or layer.geometryType() != QgsWkbTypes.PolygonGeometry:
            layer = QgsRasterLayer(filePath, os.path.splitext(os.path.basename(filePath))[0], 'gdal')
        sourceType = self.layerType(layer)
        if not sourceType:
            QMessageBox.warning(self, self.tr('Unable to add map'),
                                self.tr('The selected file is not a valid polygon or raster layer.'))
            return
        try:
            if not self.selectedSourceTypes(exclude=targetCombo):
                self.sourceType = None
            self.setSourceType(sourceType)
        except ValueError as error:
            QMessageBox.warning(self, self.tr('Unable to add map'), str(error))
            return
        if self.settings:
            self.settings.setValue('lastPath', os.path.dirname(filePath))
        name = layer.name()
        baseName = name
        suffix = 2
        while name in self.layers:
            name = '%s (%s)' % (baseName, suffix)
            suffix += 1
        self.layers[name] = layer
        for row in range(self.table.rowCount()):
            source = self.sourceCombo(row)
            if source.findData(name) < 0:
                source.addItem(name, name)
        targetCombo.setCurrentIndex(targetCombo.findData(name))

    def sourceCombo(self, row):
        return self.table.cellWidget(row, 0).sourceCombo

    def updateSourceFields(self, source):
        for row in range(self.table.rowCount()):
            if self.sourceCombo(row) is source:
                name = source.currentData()
                if name in self.layers:
                    sourceType = self.layerType(self.layers[name])
                    try:
                        if not self.selectedSourceTypes(exclude=source):
                            self.sourceType = None
                        self.setSourceType(sourceType)
                    except ValueError as error:
                        QMessageBox.warning(self, self.tr('Unable to add map'), str(error))
                        source.setCurrentIndex(0)
                        return
                self.updateFields(row)
                break

    def removeRow(self, button):
        for row in range(self.table.rowCount()):
            if self.table.cellWidget(row, 4) is button:
                self.table.removeRow(row)
                self.refreshSourceType()
                break

    def refreshSourceType(self):
        sourceTypes = self.selectedSourceTypes()
        self.sourceType = next(iter(sourceTypes)) if len(sourceTypes) == 1 else None
        self.updateModeLabels()

    def selectedSourceTypes(self, exclude=None):
        sourceTypes = set()
        for row in range(self.table.rowCount()):
            source = self.sourceCombo(row)
            if source is exclude:
                continue
            sourceName = source.currentData()
            if sourceName in self.layers:
                sourceTypes.add(self.layerType(self.layers[sourceName]))
        return sourceTypes

    def updateFields(self, row):
        source = self.sourceCombo(row)
        sourceName = source.currentData() if source else None
        idCombo = self.table.cellWidget(row, 1)
        nameCombo = self.table.cellWidget(row, 2)
        if sourceName not in self.layers:
            idCombo.clear()
            nameCombo.clear()
            return
        layer = self.layers[sourceName]
        if self.layerType(layer) == 'raster':
            idCombo.clear()
            for band in range(1, layer.bandCount() + 1):
                idCombo.addItem(str(band), band)
            nameCombo.clear()
            nameCombo.setEnabled(False)
            return
        nameCombo.setEnabled(True)
        fields = layer.fields().names()
        for column, preferred in ((1, ('extid', 'id')), (2, ('name',))):
            combo = self.table.cellWidget(row, column)
            current = combo.currentData() if combo.count() else None
            combo.clear()
            combo.addItem(self.tr('Not provided'), None)
            for field in fields:
                combo.addItem(field, field)
            suffix = '_id' if column == 1 else '_name'
            candidate = current if current in fields else next((name for name in preferred if name in fields), None)
            if candidate is None:
                candidate = next((name for name in fields if name.casefold().endswith(suffix)), None)
            combo.setCurrentIndex(max(0, combo.findData(candidate)))

    def accept(self):
        try:
            data = self.getData()
        except ValueError as error:
            QMessageBox.warning(self, self.tr('Unable to import maps'), str(error))
            return
        duplicates = self.existingYears.intersection(item['year'] for item in data['maps'])
        if duplicates:
            labels = [self.tr('Baseline') if year is None else str(year)
                      for year in sorted(duplicates, key=lambda value: -1 if value is None else value)]
            answer = QMessageBox.question(
                self, self.tr('Maps already exist'),
                self.tr('Maps already exist for: %s. Do you want to overwrite them?') % ', '.join(labels),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer != QMessageBox.Yes:
                return
        self.overwriteYears = duplicates
        super().accept()

    def getData(self):
        if not self.table.rowCount():
            raise ValueError(self.tr('Add at least one map.'))
        result = []
        usedYears = set()
        for row in range(self.table.rowCount()):
            sourceName = self.sourceCombo(row).currentData()
            if sourceName not in self.layers:
                raise ValueError(self.tr('Map %s needs a source.') % (row + 1))
            idField = self.table.cellWidget(row, 1).currentData()
            nameField = self.table.cellWidget(row, 2).currentData()
            yearWidget = self.table.cellWidget(row, 3)
            yearText = yearWidget.currentText().strip()
            if self.sourceType == 'vector' and not idField and not nameField:
                raise ValueError(self.tr('Map %s needs an ID column or a name column.') % (row + 1))
            if yearText.casefold() == self.tr('Baseline').casefold():
                year = None
            else:
                try:
                    year = int(yearText)
                except ValueError:
                    raise ValueError(self.tr('Map %s has an invalid year.') % (row + 1))
            if year in usedYears:
                label = self.tr('Baseline') if year is None else str(year)
                raise ValueError(self.tr('More than one map applies from %s.') % label)
            usedYears.add(year)
            result.append({'lay': self.layers[sourceName], 'idField': idField,
                           'nameField': nameField, 'band': idField if self.sourceType == 'raster' else None,
                           'year': year})
        return {'maps': result, 'overwriteYears': set(self.overwriteYears),
                'sourceType': self.sourceType}
