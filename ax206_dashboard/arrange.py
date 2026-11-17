"""Integer canvas geometry; groups behave as single arrangement units."""


def expand_selection(widgets, selected):
    groups = {item.get('group') for item in widgets if item['id'] in selected and item.get('group')}
    return {item['id'] for item in widgets if item['id'] in selected or item.get('group') in groups}


def units(widgets, selected):
    found = {}
    for item in widgets:
        if item['id'] in selected:
            key = ('group', item['group']) if item.get('group') else ('widget', item['id'])
            found.setdefault(key, []).append(item)
    return list(found.values())


def bounds(items):
    x, y = min(item['x'] for item in items), min(item['y'] for item in items)
    return x, y, max(item['x'] + item['w'] for item in items) - x, max(item['y'] + item['h'] for item in items) - y


def move(items, dx, dy):
    for item in items:
        item['x'] += dx
        item['y'] += dy


def align(widgets, selected, edge, reference='canvas', size=(480, 320)):
    items = [item for item in widgets if item['id'] in selected]
    if not items:
        return
    target = (0, 0, *size) if reference == 'canvas' else bounds(items)
    for unit in units(widgets, selected):
        x, y, w, h = bounds(unit)
        dx = dy = 0
        if edge == 'left': dx = target[0] - x
        elif edge == 'center': dx = round(target[0] + (target[2] - w) / 2) - x
        elif edge == 'right': dx = target[0] + target[2] - w - x
        elif edge == 'top': dy = target[1] - y
        elif edge == 'middle': dy = round(target[1] + (target[3] - h) / 2) - y
        elif edge == 'bottom': dy = target[1] + target[3] - h - y
        else: raise ValueError('Unknown alignment')
        move(unit, dx, dy)


def distribute(widgets, selected, axis):
    index, size = (0, 2) if axis == 'horizontal' else (1, 3)
    ordered = sorted(units(widgets, selected), key=lambda unit: bounds(unit)[index])
    if len(ordered) < 3:
        return
    boxes = [bounds(unit) for unit in ordered]
    start = boxes[0][index]
    end = boxes[-1][index] + boxes[-1][size]
    gap = (end - start - sum(box[size] for box in boxes)) / (len(boxes) - 1)
    cursor = start
    for unit, box in zip(ordered, boxes):
        delta = round(cursor) - box[index]
        move(unit, delta if axis == 'horizontal' else 0, delta if axis == 'vertical' else 0)
        cursor += box[size] + gap
