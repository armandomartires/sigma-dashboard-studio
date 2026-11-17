"""The example board draws every widget and dims with the backlight."""

from ax206_dashboard.dashboard_art import default_widgets, paint_single


def test_paint_single_hits_every_widget_and_dims(tk_root) -> None:
    canvas = __import__("tkinter").Canvas(tk_root, width=480, height=320)
    widgets = default_widgets()
    boxes = paint_single(canvas, 0, 0, 480, 320, widgets, selected="w1", grid=True, backlight=50)
    assert [box["id"] for box in boxes] == [item["id"] for item in widgets]
    assert canvas.find_withtag("art")
    assert canvas.find_withtag("handle")
    bright = paint_single(canvas, 0, 0, 240, 160, widgets, backlight=100)
    dim = paint_single(canvas, 0, 0, 240, 160, widgets, backlight=0, tag="dim")
    assert bright[0]["w"] == dim[0]["w"]
    assert canvas.find_withtag("dim")


def test_sparkline_reference_lines_match_fixed_usage_scale(tk_root):
    import pytest
    canvas = __import__('tkinter').Canvas(tk_root)
    widget = dict(default_widgets()[4], unit='%', history=[0, 25, 50, 75, 100])
    for width, height in ((480, 320), (240, 160), (320, 480)):
        box = paint_single(canvas, 0, 0, width, height, [widget])[0]
        left, top = box['x'] + 6, box['y'] + box['h'] * .38
        w, h = box['w'] - 12, box['h'] * .5
        references = canvas.find_withtag('spark-reference')
        assert len(references) == 5
        for index, reference in enumerate(references):
            y = top + h * (1 - index / 4)
            assert canvas.coords(reference) == pytest.approx([left, y, left + w, y])
        points = canvas.coords(canvas.find_withtag('spark-series')[0])
        assert points[1::2] == pytest.approx([top + h * (1 - index / 4) for index in range(5)])
    # A low usage history still uses the same full 0–100 scale.
    widget['history'] = [25, 50]
    paint_single(canvas, 0, 0, 480, 320, [widget])
    points = canvas.coords(canvas.find_withtag('spark-series')[0])
    assert points[1::2] == pytest.approx([widget['y'] + widget['h'] * fraction for fraction in (.755, .63)])
    widget['history'] = []
    paint_single(canvas, 0, 0, 480, 320, [widget])
    assert len(canvas.find_withtag('spark-reference')) == 5
    assert not canvas.find_withtag('spark-series')


def test_network_in_out_draws_two_coloured_traces_on_one_scale(tk_root):
    import pytest
    canvas = __import__('tkinter').Canvas(tk_root)
    widget = dict(default_widgets()[4], x=0, y=0, w=240, h=96, label='NET IN / OUT',
                  value='10.0', secondary_value='5.0', secondary_source='NET UP',
                  history=[0, 10, 5], secondary_history=[5, 5, 0])
    paint_single(canvas, 0, 0, 480, 320, [widget])
    lines = canvas.find_withtag('spark-series')
    assert len(lines) == 2
    assert [canvas.itemcget(line, 'fill') for line in lines] == ['#7fe7ff', '#ffc857']
    incoming, outgoing = [canvas.coords(line) for line in lines]
    # Both 5 MB/s points sit at the same vertical midpoint despite different peaks.
    assert incoming[-1] == pytest.approx(outgoing[1])
    labels = [canvas.itemcget(item, 'text') for item in canvas.find_all() if canvas.type(item) == 'text']
    assert 'IN 10.0 MB/S' in labels and 'OUT 5.0 MB/S' in labels
    assert len(canvas.find_withtag('spark-reference')) == 5
    widget['secondary_history'] = [5, 0]
    paint_single(canvas, 0, 0, 480, 320, [widget])
    incoming, outgoing = [canvas.coords(line) for line in canvas.find_withtag('spark-series')]
    assert outgoing[-2] == incoming[-2]
    assert outgoing[0] == incoming[2]
    widget.update(secondary_history=[], secondary_value='—')
    paint_single(canvas, 0, 0, 480, 320, [widget])
    assert len(canvas.find_withtag('spark-series')) == 1
