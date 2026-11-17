"""A compact frame must not silently override a fixed text size."""

from copy import deepcopy

import pytest

from ax206_dashboard.dashboard_art import default_widgets, paint_single
from ax206_dashboard.render import _RasterCanvas, render_dashboard, frame_image
from ax206_dashboard.session import clean_widgets
from ax206_dashboard.widget_style import WidgetDefaults
from tests.test_widget_styling import page_for, enter


class RecordingCanvas(_RasterCanvas):
    def __init__(self):
        super().__init__(480, 320)
        self.text = []

    def create_text(self, *coords, **options):
        self.text.append((coords, options))
        return super().create_text(*coords, **options)


def widget_for(kind='TEXT', size=24, fit=False, **overrides):
    widget = dict(default_widgets()[2], kind=kind, x=20, y=20, w=160, h=32,
                  value='sigwstwin1', unit='', label='HOST',
                  style={'version': 1, 'padding': dict.fromkeys(('top', 'right', 'bottom', 'left'), 4),
                         'elements': {'label': {'visible': False},
                                      'value': {'font': {'mode': 'px', 'size': size}, 'autofit': fit}}})
    widget.update(overrides)
    return widget


def value_size(widget):
    canvas = RecordingCanvas()
    paint_single(canvas, 0, 0, 480, 320, [widget])
    return next(options['font'][1] for _coords, options in canvas.text if 'widget-value' in options['tags'])


@pytest.mark.parametrize('width,height', [(160, 32), (80, 24), (80, 16)])
def test_fixed_font_size_does_not_change_with_frame(width, height):
    assert value_size(widget_for(w=width, h=height)) == 24


def test_autofit_shrinks_requested_size_in_both_dimensions():
    fixed = widget_for(w=80, h=24)
    fitted = deepcopy(fixed)
    fitted['style']['elements']['value']['autofit'] = True
    assert value_size(fixed) == 24
    size = value_size(fitted)
    assert size < 24
    width, height = RecordingCanvas().text_size('sigwstwin1', ('Rajdhani', size))
    assert width <= 72 and height <= 16


def test_auto_text_uses_available_height_without_oversized_frame():
    widget = widget_for(w=180, h=32)
    widget['style']['elements']['value'] = {'autofit': True}
    assert value_size(widget) >= 20


@pytest.mark.parametrize('kind', ['TEXT', 'READOUT', 'GAUGE', 'METER', 'CLOCK', 'SPARKLINE'])
def test_all_widget_types_honor_fixed_size(kind):
    assert value_size(widget_for(kind, size=32, w=240, h=96, value='42')) == 32


def test_fixed_text_overflow_is_clipped_without_covering_adjacent_widgets():
    widget = widget_for(size=72, w=80, h=16, value='MMMMMMMM')
    image = frame_image(render_dashboard([widget]))
    background = image.getpixel((0, 0))
    content = image.crop((24, 24, 96, 32))
    assert content.tobytes() != bytes(background) * (content.width * content.height)
    assert all(image.getpixel((x, y)) == background for x in (16, 103) for y in range(320))
    assert all(image.getpixel((x, y)) == background for y in (16, 39) for x in range(480))
    # Clipping belongs to the content slot, so padding is not painted either.
    assert all(image.getpixel((x, 36)) == background for x in range(480))


def test_autofit_switch_is_persisted_in_canvas_session_and_creation_defaults(tmp_path):
    from ax206_dashboard.canvas_library import CanvasLibrary
    from ax206_dashboard.session import SessionStore
    widget = widget_for()
    clean = clean_widgets([widget])[0]
    assert clean['style']['elements']['value']['autofit'] is False
    library = CanvasLibrary(tmp_path)
    document = dict(format='ax206-canvas', version=1, name='Fixed', size=[480, 320], widgets=[widget])
    assert library.read(library.save(document))['widgets'][0] == clean
    store = SessionStore(tmp_path)
    store.save(dict(version=1, widgets=[widget], active={'Left': [widget]}, zoom=100))
    assert store.load()['active']['Left'][0] == clean
    defaults = WidgetDefaults(tmp_path)
    defaults.save('TEXT', dict(w=160, h=32, style=widget['style']))
    added = widget_for()
    defaults.apply(added)
    assert added['style']['elements']['value']['autofit'] is False


def test_percentage_size_is_relative_to_height_without_extra_shrinking():
    widget = widget_for(w=120, h=104)
    widget['style']['elements']['value']['font'] = {'mode': 'percent', 'size': 25}
    assert value_size(widget) == 24
    widget['w'] = 48
    assert value_size(widget) == 24
    widget['h'] = 72
    assert value_size(widget) == 16


def test_autofit_is_independent_for_label_and_value():
    widget = widget_for(w=180, h=64)
    widget['style']['elements']['label'] = {'visible': True, 'font': {'mode': 'px', 'size': 32}, 'autofit': True}
    canvas = RecordingCanvas()
    paint_single(canvas, 0, 0, 480, 320, [widget])
    sizes = {options['tags'][1]: options['font'][1] for _coords, options in canvas.text}
    assert sizes['widget-label'] < 32
    assert sizes['widget-value'] == 24


@pytest.mark.parametrize('bad', ['false', 0, None])
def test_saved_autofit_requires_boolean(bad):
    widget = widget_for()
    widget['style']['elements']['value']['autofit'] = bad
    with pytest.raises(ValueError, match='autofit'):
        clean_widgets([widget])


def test_inspector_autofit_is_independent_undoable_and_preserves_live_drafts(tk_root, tmp_path):
    page = page_for(tk_root, tmp_path)
    page._select('w8')
    controls = page.style_controls
    controls.autofit_rows['value']._activate()
    widget = page._selected_widget()
    assert widget['style']['elements']['value']['autofit'] is False
    _row, mode, entry = controls.elements['value']
    assert mode.get() == 'PX' and str(entry.cget('state')) == 'normal'
    enter(entry, 24)
    controls._font('value')
    controls.autofit_rows['value']._activate()
    assert page._selected_widget()['style']['elements']['value']['autofit'] is True
    page.undo()
    assert controls.autofit_vars['value'].get() is False
    assert page._selected_widget()['style']['elements']['value']['font']['size'] == 24
    page.redo()
    assert controls.autofit_vars['value'].get() is True
    enter(entry, 'draft')
    page.apply_sensor_values({'HOST NAME': 'updated-host'})
    assert entry.get() == 'draft'
    assert page._selected_widget()['value'] == 'updated-host'


def test_selecting_pixel_size_turns_automatic_size_into_fixed(tk_root, tmp_path):
    page = page_for(tk_root, tmp_path)
    controls = page.style_controls
    _row, mode, _entry = controls.elements['value']
    mode.set('PX')
    controls._font_mode('value')
    assert page._selected_widget()['style']['elements']['value']['autofit'] is False
    mode.set('AUTO')
    controls._font_mode('value')
    assert page._selected_widget()['style']['elements']['value']['autofit'] is True
