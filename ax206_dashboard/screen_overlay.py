"""Shared Browser Studio and Windows overlay settings."""

from ax206_dashboard.desktop_monitors import DRAWER_EDGES, MAX_SCREEN_DIMENSION, MAX_SIZE, MIN_OPACITY, MIN_SIZE, POSITIONS


DRIVER = 'windows-overlay'
DEFAULT_SETTINGS = {'enabled': True, 'corner': 'Top right', 'size': 100, 'transparency': 0,
                    'drawer_mode': True, 'drawer_full_edge': False, 'drawer_depth': None}
OVERLAY_VERSION = 5
MAX_OVERLAY_PIXELS = 4_194_304
MAX_OVERLAY_PNG = 13_000_000
EDGE_FALLBACK = {'Top center': 'Top right', 'Left center': 'Top left',
                 'Right center': 'Top right', 'Bottom center': 'Bottom right'}


def valid_screen_dimension(value):
    return type(value) is int and 1 <= value <= MAX_SCREEN_DIMENSION


def valid_canvas_size(size):
    return isinstance(size, (list, tuple)) and len(size) == 2 and all(map(valid_screen_dimension, size))


def overlay_settings(monitor, policy):
    settings = {**DEFAULT_SETTINGS, **monitor, **policy}
    if 'screen' in monitor and settings['corner'] != monitor.get('corner'):
        settings['screen'] = {**monitor['screen'], 'drawer_edge': None}
    return settings


def overlay_canvas_size(settings):
    screen = settings.get('screen')
    if (settings.get('controls_version', 0) < 5 or not screen
            or not settings['drawer_mode'] or not settings['drawer_full_edge']):
        return None
    edge = screen['drawer_edge'] or settings['corner'].split()[0].lower()
    width, height = screen['width'], screen['height']
    if edge in ('left', 'right'):
        return min(width, settings['drawer_depth'] or round(480 * settings['size'] / 100)), height
    return width, min(height, settings['drawer_depth'] or round(320 * settings['size'] / 100))


def valid_overlay_raster(size):
    return valid_canvas_size(size) and size[0] * size[1] <= MAX_OVERLAY_PIXELS


def valid_overlay_settings(changes):
    return (isinstance(changes, dict) and bool(changes) and changes.keys() <= DEFAULT_SETTINGS.keys()
            and type(changes.get('enabled', True)) is bool
            and type(changes.get('drawer_mode', True)) is bool
            and type(changes.get('drawer_full_edge', False)) is bool
            and (changes.get('drawer_depth') is None or valid_screen_dimension(changes['drawer_depth']))
            and isinstance(changes.get('corner', DEFAULT_SETTINGS['corner']), str)
            and changes.get('corner', DEFAULT_SETTINGS['corner']) in POSITIONS
            and type(changes.get('size', 100)) is int and MIN_SIZE <= changes.get('size', 100) <= MAX_SIZE
            and type(changes.get('transparency', 0)) is int
            and 0 <= changes.get('transparency', 0) <= 100 - MIN_OPACITY)


def valid_overlay_inventory(settings):
    if not isinstance(settings, dict):
        return False
    geometry = settings.get('screen')
    return (valid_overlay_settings({key: value for key, value in settings.items() if key != 'screen'})
            and ('screen' not in settings or (isinstance(geometry, dict)
                 and geometry.keys() == {'width', 'height', 'drawer_edge'}
                 and valid_screen_dimension(geometry['width']) and valid_screen_dimension(geometry['height'])
                 and geometry['drawer_edge'] in (*DRAWER_EDGES, None))))


def overlay_settings_for_version(settings, version):
    compatible = settings.copy()
    if version < 4:
        compatible.pop('drawer_depth', None)
        compatible.pop('screen', None)
    if version < 3:
        compatible.pop('drawer_full_edge', None)
    if version < 2:
        compatible.pop('drawer_mode', None)
        if compatible.get('corner') in EDGE_FALLBACK:
            compatible['corner'] = EDGE_FALLBACK[compatible['corner']]
    return compatible


def saved_overlays(value):
    from ax206_dashboard.remote_output import output_ref

    if not isinstance(value, dict):
        raise ValueError('Invalid saved screen overlays.')
    for key, settings in value.items():
        ref = output_ref(key) if isinstance(key, str) else None
        if ref is None or ref.driver != DRIVER or not valid_overlay_settings(settings) or 'enabled' not in settings:
            raise ValueError('Invalid saved screen overlay.')
    return value
