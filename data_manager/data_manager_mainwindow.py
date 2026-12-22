import os

from qgis.PyQt import uic
from qgis.PyQt.QtCore import QSettings, Qt
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import (
    QDialog, QFileDialog, QInputDialog, QMainWindow, QMenu, QMessageBox,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..qt_compat import QAction
from .data_window import DataWindow
from .time_filter import TimeFilter
from .timeseries_data import combined_timeseries, read_comparison_csv


class DataManagerMainwindow(QMainWindow):
    """Read-only project timeseries explorer with temporary CSV comparisons."""

    def __init__(self, parent=None, title='', confDict=None, dbFile='',
                 initStartDate='2000-01-01', initEndDate='2005-12-31', settings=None,
                 focusControlPointId=None, preferredYear=None):
        super().__init__(parent)
        self.installation_dir = os.path.dirname(__file__)
        self.dbFile = dbFile
        self.s = settings
        self.CONF = confDict or {}
        self.nSubs = 0

        uic.loadUi(os.path.join(self.installation_dir, 'data_manager_mainwindow.ui'), self)
        self.setWindowTitle(title)
        self.initUI()
        self.setupTreeWidget()
        if focusControlPointId is not None:
            self.focusControlPoint(focusControlPointId)

        self.TF = TimeFilter(initStartDate, initEndDate, preferredYear)
        layout = QVBoxLayout()
        layout.addWidget(self.TF)
        widget = QWidget(self)
        widget.setLayout(layout)
        self.FILTER_DOCK.setWidget(widget)

    def _addmenuitem(self, parent, name, text, function):
        action = QAction(parent)
        action.setObjectName(name)
        action.setIcon(QIcon(os.path.join(self.installation_dir, 'icons', name + '.svg')))
        action.setText(text)
        action.triggered.connect(function)
        parent.addAction(action)

    def _addAction(self, parent, name, text, function):
        action = QAction(parent)
        action.setObjectName(name)
        action.setIcon(QIcon(os.path.join(self.installation_dir, 'icons', name + '.svg')))
        action.setText(text)
        action.triggered.connect(function)
        parent.addAction(action)

    def initUI(self):
        menubar = self.menuBar()
        fileMenu = QMenu(self.tr('File'), menubar)
        editMenu = QMenu(self.tr('Edit'), menubar)
        viewMenu = QMenu(self.tr('View'), menubar)
        self._addmenuitem(fileMenu, 'ExportData', self.tr('Export data'), self.exportAsCSV)
        self._addmenuitem(editMenu, 'AddData', self.tr('Add comparison series from CSV'),
                          self.addComparisonSeries)
        self._addmenuitem(viewMenu, 'VTileSubwindows', self.tr('Vertical tile'), self.verticalTile)
        self._addmenuitem(viewMenu, 'HTileSubwindows', self.tr('Horizontal tile'),
                          self.MDI_AREA.tileSubWindows)
        self._addmenuitem(viewMenu, 'CascadeSubwindows', self.tr('Cascade'),
                          self.MDI_AREA.cascadeSubWindows)
        menubar.addMenu(fileMenu)
        menubar.addMenu(editMenu)
        menubar.addMenu(viewMenu)

        toolbar = self.addToolBar('MainToolBar')
        self._addAction(toolbar, 'AddPlot', self.tr('Add plot'), self.addPlot)
        self._addAction(toolbar, 'AddTable', self.tr('Add table'), self.addTable)
        toolbar.addSeparator()
        self._addAction(toolbar, 'AddData', self.tr('Add comparison series from CSV'),
                        self.addComparisonSeries)
        self._addAction(toolbar, 'ExportData', self.tr('Export data'), self.exportAsCSV)
        toolbar.addSeparator()
        self._addAction(toolbar, 'VTileSubwindows', self.tr('Vertical tile'), self.verticalTile)
        self._addAction(toolbar, 'HTileSubwindows', self.tr('Horizontal tile'),
                        self.MDI_AREA.tileSubWindows)
        self._addAction(toolbar, 'CascadeSubwindows', self.tr('Cascade'),
                        self.MDI_AREA.cascadeSubWindows)
        self.MDI_AREA.subWindowActivated.connect(self.updateSubList)

    def updateSubList(self, subWindow):
        if not subWindow:
            return
        windows = [window.windowTitle() for window in self.MDI_AREA.subWindowList()
                   if window.isVisible() and window is not subWindow]
        subWindow.updateWinList([''] + windows)

    def manageSubConnection(self, subTitle):
        slave = self.MDI_AREA.currentSubWindow()
        if not slave or not slave.CHART:
            return
        for window in self.MDI_AREA.subWindowList():
            if window.CHART and window.windowTitle() == slave.CHART.cname and slave.CHART.cid is not None:
                window.CHART.ax.callbacks.disconnect(slave.CHART.cid)
                slave.CHART.cid = None
        master = next((window for window in self.MDI_AREA.subWindowList()
                       if window.windowTitle() == subTitle), None)
        if master and master.CHART:
            slave.CHART.cid = master.CHART.ax.callbacks.connect(
                'xlim_changed', slave.CHART.updateXLimits)
            slave.CHART.cname = subTitle
        else:
            slave.CHART.ax.set_xlim(slave.home_xlim)
            slave.CHART.ax.set_ylim(slave.home_ylim)
            slave.CHART.figure.canvas.draw()

    def verticalTile(self, event=None):
        windows = [window for window in self.MDI_AREA.subWindowList() if window.isVisible()]
        if not windows:
            return
        height = self.MDI_AREA.height() // len(windows)
        for index, window in enumerate(windows):
            window.setGeometry(0, index * height, self.MDI_AREA.width(), height)

    def selectedSeries(self):
        indexes = self.find_checked()
        self.updateSelection(indexes)
        return self.getConf(indexes)

    def createDataset(self):
        series = self.selectedSeries()
        if not series:
            QMessageBox.information(
                self, self.tr('Explore timeseries'),
                self.tr('Check at least one series to plot or tabulate.'))
            return [], [], []
        startDate, endDate = self.TF.getTimeLimits()
        try:
            headers, rows = combined_timeseries(self.dbFile, series, startDate, endDate)
        except Exception as error:
            QMessageBox.critical(self, self.tr('Unable to read timeseries'), str(error))
            return [], [], []
        return headers, rows, series

    def addPlot(self):
        headers, rows, series = self.createDataset()
        if not series:
            return
        self.nSubs += 1
        sub = DataWindow(self, self.tr('View %s: plot') % self.nSubs, headers, rows)
        sub.resize(self.MDI_AREA.width(), self.MDI_AREA.height())
        sub.createPlot(series)
        self.MDI_AREA.addSubWindow(sub)
        sub.show()

    def addTable(self):
        headers, rows, series = self.createDataset()
        if not series:
            return
        self.nSubs += 1
        sub = DataWindow(self, self.tr('View %s: table') % self.nSubs, headers, rows)
        sub.resize(self.MDI_AREA.width(), self.MDI_AREA.height())
        sub.createTable()
        self.MDI_AREA.addSubWindow(sub)
        sub.show()

    def setupTreeWidget(self):
        tree = self.TS_EXPLORER
        tree.clear()
        tree.setHeaderItem(QTreeWidgetItem([self.tr('Timeseries')]))
        for groupName, featureGroups in self.CONF.items():
            groupItem = QTreeWidgetItem(tree, [groupName])
            groupItem.setFlags(groupItem.flags() | Qt.ItemIsAutoTristate | Qt.ItemIsUserCheckable)
            for featureName, series in featureGroups.items():
                featureItem = QTreeWidgetItem(groupItem, [featureName])
                if series:
                    featureItem.setData(0, Qt.UserRole, (
                        series[0].get('source'), series[0].get('id')))
                featureItem.setFlags(
                    featureItem.flags() | Qt.ItemIsAutoTristate | Qt.ItemIsUserCheckable)
                for item in series:
                    leaf = QTreeWidgetItem(featureItem, [item['name']])
                    leaf.setFlags(leaf.flags() | Qt.ItemIsUserCheckable)
                    leaf.setCheckState(0, Qt.Checked if item.get('plot') == 'True' else Qt.Unchecked)

    def focusControlPoint(self, controlPointId):
        root = self.TS_EXPLORER.invisibleRootItem()
        for groupIndex in range(root.childCount()):
            group = root.child(groupIndex)
            group.setExpanded(False)
            for featureIndex in range(group.childCount()):
                feature = group.child(featureIndex)
                source, featureId = feature.data(0, Qt.UserRole) or (None, None)
                if source == 'control_point' and int(featureId) == int(controlPointId):
                    group.setExpanded(True)
                    feature.setExpanded(True)
                    self.TS_EXPLORER.setCurrentItem(feature)
                    self.TS_EXPLORER.scrollToItem(feature)
                    return

    def find_checked(self):
        checked = []
        root = self.TS_EXPLORER.invisibleRootItem()
        for groupIndex in range(root.childCount()):
            group = root.child(groupIndex)
            for featureIndex in range(group.childCount()):
                feature = group.child(featureIndex)
                for seriesIndex in range(feature.childCount()):
                    if feature.child(seriesIndex).checkState(0) == Qt.Checked:
                        checked.append([groupIndex, featureIndex, seriesIndex])
        return checked

    def getConf(self, indexes):
        result = []
        for groupIndex, featureIndex, seriesIndex in indexes:
            group = list(self.CONF.values())[groupIndex]
            feature = list(group.values())[featureIndex]
            result.append(feature[seriesIndex])
        return result

    def updateSelection(self, selected):
        for groupIndex, group in enumerate(self.CONF.values()):
            for featureIndex, feature in enumerate(group.values()):
                for seriesIndex, item in enumerate(feature):
                    item['plot'] = 'True' if [groupIndex, featureIndex, seriesIndex] in selected else 'False'

    def addComparisonSeries(self):
        from .dialogs.import_data import ComparisonSeriesDialog
        self.updateSelection(self.find_checked())
        dialog = ComparisonSeriesDialog(self, self.s)
        if dialog.exec() != QDialog.Accepted:
            return
        options = dialog.getData()
        try:
            values = read_comparison_csv(
                options['selFile'], options['timeFldIdx'], options['valueFldIdx'],
                options['skipLines'], options['timeFormat'], options['sep'])
        except Exception as error:
            QMessageBox.critical(self, self.tr('Unable to add comparison series'), str(error))
            return
        defaultName = os.path.splitext(os.path.basename(options['selFile']))[0]
        name, accepted = QInputDialog.getText(
            self, self.tr('Comparison series name'), self.tr('Display name:'), text=defaultName)
        if not accepted or not name.strip():
            return
        item = {
            'name': name.strip(), 'plot': 'True', 'color': '#7f3fbfff',
            'style': '--', 'axes': 'y', 'source': 'external', 'values': values,
        }
        group = self.CONF.setdefault(self.tr('External comparisons'), {})
        group.setdefault(self.tr('CSV series'), []).append(item)
        self.setupTreeWidget()
        firstDate, lastDate = min(values), max(values)
        self.TF.initStartDate = min(self.TF.initStartDate, firstDate)
        self.TF.initEndDate = max(self.TF.initEndDate, lastDate)

    def exportAsCSV(self):
        current = self.MDI_AREA.currentSubWindow()
        if not current:
            QMessageBox.information(
                self, 'IdrAgraTools', self.tr('Please add a table or plot to the view.'))
            return
        settings = QSettings('UNIMI-DISAA', 'IdrAgraTools')
        filename, _ = QFileDialog.getSaveFileName(
            self, self.tr('Save to:'), settings.value('lastPath'),
            self.tr('Comma Separated file (*.csv)'))
        if not filename:
            return
        error = current.exportData(filename)
        if error:
            QMessageBox.critical(
                self, 'IdrAgraTools', self.tr('An error occurred while exporting data: %s') % error)
        else:
            QMessageBox.information(
                self, 'IdrAgraTools', self.tr('Data are exported to: %s') % filename)
