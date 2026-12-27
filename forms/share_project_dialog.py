"""Dialog for sharing a project GeoPackage as a ZIP archive."""

import os
from qgis.PyQt.QtCore import QThread
from qgis.PyQt.QtWidgets import QDialog, QDialogButtonBox, QFileDialog, QLabel, QLineEdit, QMessageBox, QVBoxLayout
from ..tools.project_archive import export_project_archive
from .help_box import style_help_box


def show_share_project_dialog(parent, database_path):
    class ExportThread(QThread):
        def __init__(self, destination, parent):
            super().__init__(parent)
            self.destination = destination
            self.error = None

        def run(self):
            try:
                export_project_archive(database_path, self.destination)
            except Exception as error:
                self.error = str(error) or type(error).__name__

    class ShareDialog(QDialog):
        exporting = False

        def reject(self):
            if not self.exporting:
                super().reject()

    dialog = ShareDialog(parent)
    tr = dialog.tr
    title = tr('Share project')
    dialog.setWindowTitle(title)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel(tr('Project GeoPackage:')))
    path_field = QLineEdit(database_path)
    path_field.setReadOnly(True)
    layout.addWidget(path_field)
    note = QLabel(tr('This GeoPackage database contains all of your IdrAgra data.\n'
                          'Compressing and sharing it is the best way to distribute the simulation with other users.\n'
                          'They can unzip it and use IdrAgraTools → Start → Open existing project to reopen it.'))
    style_help_box(note)
    layout.addWidget(note)
    busy_label = QLabel(tr('Exporting project ZIP…'))
    layout.addWidget(busy_label)
    busy_label.hide()
    buttons = QDialogButtonBox(QDialogButtonBox.Close)
    export_button = buttons.addButton(tr('Export as ZIP…'), QDialogButtonBox.ActionRole)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)

    def export_zip():
        chooser = QFileDialog(dialog, tr('Export project ZIP'))
        chooser.setAcceptMode(QFileDialog.AcceptSave)
        chooser.setNameFilter(tr('ZIP archives (*.zip)'))
        chooser.setDefaultSuffix('zip')
        chooser.selectFile(os.path.splitext(database_path)[0] + '.zip')
        if not chooser.exec():
            return
        destination = chooser.selectedFiles()[0]
        if not destination.lower().endswith('.zip'):
            QMessageBox.warning(dialog, title, tr('Choose a filename ending in .zip.'))
            return
        worker = ExportThread(destination, dialog)

        def export_finished():
            dialog.exporting = False
            buttons.setEnabled(True)
            busy_label.hide()
            error = worker.error
            worker.deleteLater()
            if error is not None:
                QMessageBox.warning(dialog, title, tr('Could not export the project: %s') % error)
            else:
                QMessageBox.information(dialog, title, tr('Project ZIP saved to:\n%s') % destination)

        worker.finished.connect(export_finished)
        dialog.exporting = True
        buttons.setEnabled(False)
        busy_label.show()
        worker.start()

    export_button.clicked.connect(export_zip)
    dialog.resize(540, dialog.sizeHint().height())
    dialog.exec()
