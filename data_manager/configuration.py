import copy
import os
from qgis.core import QgsFeatureRequest
from .color_utils import unique_color

# Builds the timeseries explorer tree
class TimeseriesConfigurationBuilder:

    def __init__(self, database, layer_resolver, cell_resolver, layer_labels,
                 weather_labels, water_source_labels, control_labels,
                 phenology_labels, simulation, translate):
        self.database = database
        self.layer_resolver = layer_resolver
        self.cell_resolver = cell_resolver
        self.layer_labels = layer_labels
        self.weather_labels = weather_labels
        self.water_source_labels = water_source_labels
        self.control_labels = control_labels
        self.phenology_labels = phenology_labels
        self.simulation = simulation
        self.tr = translate
        self.generated_colors = set()

    def build(self, focus_control_point_id=None):
        self.generated_colors.clear()
        minimum, maximum = self._database_range()
        configuration = {}
        tables = ('idr_weather_stations', 'idr_nodes', 'idr_control_points')

        for table in tables:
            templates = self._templates(table)
            layer = self.layer_resolver(table)
            if not templates or layer is None or not layer.isValid():
                continue
            features = self._features(layer, table, focus_control_point_id)
            configured_features = self._configure_features(table, features, templates)
            if configured_features:
                configuration[self.layer_labels[table]] = configured_features

        years = [int(year) for year in self.simulation.get('YEARS', [])]
        control_label = self.layer_labels['idr_control_points']
        if years and control_label in configuration:
            simulation_start = '%s-01-01' % min(years)
            simulation_end = '%s-12-31' % max(years)
            minimum = min(filter(None, (minimum, simulation_start)))
            maximum = max(filter(None, (maximum, simulation_end)))
        return configuration, minimum, maximum

    def _database_range(self):
        minimum = ''
        maximum = ''
        for table in list(self.weather_labels) + list(self.water_source_labels):
            limits = self.database.getMinMax(table, 'timestamp')[0]
            if limits[0]:
                minimum = limits[0] if not minimum else min(minimum, limits[0])
            if limits[1]:
                maximum = limits[1] if not maximum else max(maximum, limits[1])
        return minimum, maximum

    def _templates(self, table):
        # Weather station time series
        if table == 'idr_weather_stations':
            styles = {
                'ws_tmax': ('#ff0000ff', '-'), 'ws_tmin': ('#00ffffff', '-'),
                'ws_ptot': ('#0000ffff', 's'), 'ws_umin': ('#00ffff54', '-'),
                'ws_umax': ('#0000ff54', '-'), 'ws_vmed': ('#ff660054', '-'),
                'ws_rgcorr': ('#80800054', '-'), 'ws_co2': ('#606060ff', '-'),
            }
            return [self._database_template(name, label, *styles[name])
                    for name, label in self.weather_labels.items() if name in styles]

        # Water source time series
        if table == 'idr_nodes':
            return [self._database_template(name, label, '', '-') for name, label in self.water_source_labels.items()]

        # Control point time series
        if table == 'idr_control_points':
            templates = [
                {'name': label, 'plot': 'False', 'color': '',
                 'style': '-', 'axes': 'y', 'source': 'control_point',
                 'field': key[3:], 'file_kind': 'cell'}
                for key, label in self.control_labels.items()
            ]
            templates.extend([ # "Phenology" is a subset of the main series
                {'name': self.tr('Phenology: %s') % label, 'plot': 'False',
                 'color': '', 'style': '-', 'axes': 'y',
                 'source': 'control_point', 'field': column,
                 'file_kind': 'phenology'}
                for label, column in self.phenology_labels.values()
            ])
            return templates
        return []

    @staticmethod
    def _database_template(table, label, color, style):
        return {'name': label, 'plot': 'False', 'color': color, 'style': style, 'axes': 'y', 'table': table, 'id': -1}

    @staticmethod
    def _features(layer, table, focus_control_point_id):
        request = QgsFeatureRequest()
        request.setOrderBy(QgsFeatureRequest.OrderBy([QgsFeatureRequest.OrderByClause('id', ascending=True)]))
        if focus_control_point_id is not None and table == 'idr_control_points':
            return list(layer.getFeatures(request))
        if layer.selectedFeatureCount() > 0:
            return list(layer.getSelectedFeatures(request))
        return list(layer.getFeatures(request))

    def _configure_features(self, table, features, templates):
        result = {}
        output_folder = os.path.join(self.simulation.get('OUTPUTPATH', ''), self.simulation.get('OUTPUTFOLDER', ''))
        years = list(self.simulation.get('YEARS', []))
        for feature in features:
            control_cell = None
            if table == 'idr_control_points':
                try:
                    control_cell = self.cell_resolver(feature)
                except (OSError, TypeError, ValueError):
                    continue
            items = copy.deepcopy(templates)
            for index, item in enumerate(items):
                item['name'] = '%s [%s]' % (item['name'], feature['id'])
                item['id'] = feature['id']
                if not item['color']:
                    # Generate a unique color for features that don't have a predefined color
                    variable = item.get('table') or item.get('field') or index
                    key = '%s:%s:%s' % (table, feature['id'], variable)
                    item['color'] = unique_color(key, self.generated_colors)
                if control_cell is not None:
                    item.update({
                        'row': control_cell[0], 'column': control_cell[1], 'years': years, 'output_folder': output_folder,
                    })
            result['%s [%s]' % (feature['name'], feature['id'])] = items
        return result
