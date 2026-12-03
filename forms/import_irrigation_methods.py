import os

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QApplication, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout,
    QLabel, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from .configure_landuse import NoWheelComboBox, reload_layers
from ..tools.irrigation_library import (
    import_irrigation_methods, map_irrigation_methods, read_irrigation_file,
)


class ImportIrrigationMethods(QDialog):
    """Assign parameter files directly to the irrigation IDs used by the maps."""

    EXCLUDED_FILES = {'irrmethods.txt'}  # Export manifest, not a method definition.

    def __init__(self, parent, database_path, preset_folder, layers, settings, required_ids):
        super().__init__(parent)
        self.database_path = database_path
        self.preset_folder = preset_folder
        self.layers = layers
        self.settings = settings
        self.required_ids = sorted(required_ids)
        self.setWindowTitle(self.tr('Import irrigation methods'))

        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        self.source = QComboBox(self)
        self.source.addItems([self.tr('Bundled presets'), self.tr('Folder of .txt files')])
        self.browse_button = QPushButton(self.tr('Choose folder…'), self)
        self.browse_button.setEnabled(False)
        controls.addWidget(self.source)
        controls.addWidget(self.browse_button)
        layout.addLayout(controls)

        self.path_label = QLabel(self)
        self.path_label.setWordWrap(True)
        layout.addWidget(self.path_label)
        note = QLabel(self.tr(
            'Choose a parameter file for each irrigation method ID used by the maps. '
            'Map IDs stay unchanged; IDs and names declared inside the files are ignored.'), self)
        note.setWordWrap(True)
        layout.addWidget(note)

        self.table = QTableWidget(len(self.required_ids), 2, self)
        self.table.setHorizontalHeaderLabels([self.tr('Map ID'), self.tr('Parameter file')])
        self.table.verticalHeader().hide()
        self.table.setColumnWidth(0, 100)
        self.table.horizontalHeader().setStretchLastSection(True)
        for row, map_id in enumerate(self.required_ids):
            item = QTableWidgetItem(str(map_id))
            item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(row, 0, item)
            selector = NoWheelComboBox(self.table)
            selector.currentIndexChanged.connect(self.validate)
            self.table.setCellWidget(row, 1, selector)
        layout.addWidget(self.table)

        self.status = QLabel(self)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Close, self)
        self.import_button = self.buttons.addButton(
            self.tr('Replace irrigation methods'), QDialogButtonBox.ActionRole)
        layout.addWidget(self.buttons)

        self.source.currentIndexChanged.connect(self.change_source)
        self.browse_button.clicked.connect(self.choose_folder)
        self.import_button.clicked.connect(self.import_methods)
        self.buttons.rejected.connect(self.reject)
        self.load_folder(self.preset_folder)
        height = min(650, QApplication.primaryScreen().availableGeometry().height() - 70)
        self.resize(760, min(height, 260 + 36 * len(self.required_ids)))

    def change_source(self):
        custom_folder = self.source.currentIndex() == 1
        self.browse_button.setEnabled(custom_folder)
        if custom_folder:
            self.choose_folder()
        else:
            self.load_folder(self.preset_folder)

    def choose_folder(self):
        path = QFileDialog.getExistingDirectory(
            self, self.tr('Irrigation parameter folder'),
            self.settings.value('lastPath') if self.settings else '')
        if path:
            if self.settings:
                self.settings.setValue('lastPath', path)
            self.load_folder(path)

    def load_folder(self, path):
        self.path_label.setText(path)
        try:
            files = sorted(
                (os.path.join(path, name) for name in os.listdir(path)
                 if name.lower().endswith('.txt') and name.lower() not in self.EXCLUDED_FILES),
                key=lambda filename: os.path.basename(filename).casefold())
        except Exception as error:
            files = []
            QMessageBox.warning(self, self.tr('Unable to list parameter files'), str(error))

        for row in range(self.table.rowCount()):
            selector = self.table.cellWidget(row, 1)
            previous = selector.currentData()
            selector.blockSignals(True)
            selector.clear()
            selector.addItem(self.tr('Select parameter file'), None)
            for filename in files:
                selector.addItem(os.path.basename(filename), filename)
            index = selector.findData(previous)
            selector.setCurrentIndex(max(0, index))
            selector.blockSignals(False)
        self.validate()

    def assignments(self):
        return {map_id: self.table.cellWidget(row, 1).currentData()
                for row, map_id in enumerate(self.required_ids)}

    def validate(self):
        missing = sum(filename is None for filename in self.assignments().values())
        self.import_button.setEnabled(not missing)
        self.status.setText(
            self.tr('%s map IDs still need a parameter file.') % missing if missing
            else self.tr('All map IDs are assigned.'))

    def import_methods(self):
        if any(layer.isModified() for layer in self.layers):
            QMessageBox.warning(
                self, self.tr('Pending edits'),
                self.tr('Save or discard pending irrigation-method edits first.'))
            return

        assignments = self.assignments()
        filenames = list(dict.fromkeys(assignments.values()))
        try:
            records = [read_irrigation_file(filename) for filename in filenames]
            indexes = {filename: index for index, filename in enumerate(filenames)}
            mapped = map_irrigation_methods(
                records, {map_id: indexes[filename] for map_id, filename in assignments.items()})
            answer = QMessageBox.question(
                self, self.tr('Replace irrigation methods'),
                self.tr('Replace all irrigation method parameters with this mapping?'),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer != QMessageBox.Yes:
                return
            import_irrigation_methods(self.database_path, mapped, self.required_ids)
        except Exception as error:
            QMessageBox.warning(self, self.tr('Import failed'), str(error))
            return

        reload_layers(self.layers)
        self.accept()
