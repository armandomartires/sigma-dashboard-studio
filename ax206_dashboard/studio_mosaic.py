"""Browser Mosaic geometry and the service's saved calibration library."""

from dataclasses import asdict
from threading import Lock

from ax206_dashboard.mosaic import LAYOUT_GRIDS, MAX_BEZEL, MosaicArrangement
from ax206_dashboard.protocol_error import StudioError
from ax206_dashboard.settings import AppSettings
from ax206_dashboard.studio_library import require_revision, revision


def geometry(arrangement):
    return {'size': list(arrangement.size),
            'boxes': [list(arrangement.tile_box(index)) for index in range(len(arrangement.slots))]}


def _draft_arrangement(layout, **options):
    if not isinstance(layout, str) or layout not in LAYOUT_GRIDS:
        raise ValueError('Unknown mosaic layout.')
    columns, rows = LAYOUT_GRIDS[layout]
    return MosaicArrangement(layout, ('',) * (columns * rows), **options)


class StudioMosaic:
    def __init__(self, api, state):
        self.api = api
        self.state = state
        self.lock = Lock()

    @staticmethod
    def layouts():
        merge = {2: '2x1', 3: '3x1', 4: '2x2'}
        default = _draft_arrangement(merge[2])
        return {
            'layouts': [{'id': key, 'label': f'{columns} × {rows}', 'tile_count': columns * rows}
                        for key, (columns, rows) in LAYOUT_GRIDS.items()],
            'merge_layouts': merge,
            'defaults': {'layout_id': default.layout, 'compensate': default.compensate,
                         'bezel_gap': default.bezel_gap},
            'bezel_limits': [0, MAX_BEZEL],
        }

    @staticmethod
    def draft_geometry(data):
        if set(data) != {'layout_id', 'compensate', 'bezel_gap'}:
            raise StudioError(400, 'invalid_mosaic', 'Provide a layout and bezel settings.')
        try:
            arrangement = _draft_arrangement(data['layout_id'], compensate=data['compensate'],
                                             bezel_gap=data['bezel_gap'])
        except ValueError as exc:
            raise StudioError(400, 'invalid_mosaic', str(exc)) from exc
        return {**geometry(arrangement), 'gap': arrangement.gap}

    def arrangement(self, data):
        if (not isinstance(data, dict) or set(data) != {'layout_id', 'slots', 'compensate', 'bezel_gap'} or
                not isinstance(data['layout_id'], str) or not isinstance(data['slots'], list) or
                len(data['slots']) > 4):
            raise StudioError(400, 'invalid_mosaic', 'Choose a supported layout, tile assignments and bezel settings.')
        slots = tuple(self.api.panel(reference)['name'] if reference is not None else '' for reference in data['slots'])
        try:
            return MosaicArrangement(data['layout_id'], slots, data['compensate'], data['bezel_gap'])
        except ValueError as exc:
            raise StudioError(400, 'invalid_mosaic', str(exc)) from exc

    def output(self, mosaic):
        if mosaic is None:
            return None
        arrangement = MosaicArrangement.from_record(mosaic['arrangement'])
        slots = []
        for name in arrangement.slots:
            panel = mosaic['panels'].get(name)
            reference = asdict(self.api.agent.display_ref(panel['key'])) if panel else None
            if not name:
                status = 'empty'
            elif panel is None:
                status = 'unavailable'
            elif name in mosaic['pending']:
                status = 'retrying'
            elif mosaic['results'].get(name):
                status = 'failed'
            elif name in mosaic['excluded']:
                status = 'superseded'
            elif self.api.writes.get(name, {}).get('last_write'):
                status = 'delivered'
            else:
                status = 'scheduled'
            slots.append({'name': name, 'display_ref': reference, 'status': status})
        return {'name': mosaic['arrangement']['name'], 'revision': mosaic['revision'],
                'slots': slots, **geometry(arrangement)}

    def snapshot(self):
        with self.lock:
            return self._snapshot(self.settings().mosaics)

    def settings(self):
        settings = AppSettings(self.state / 'settings.json')
        if settings.load_error:
            raise StudioError(503, 'calibrations_unavailable', 'Studio could not read the saved calibrations.')
        return settings

    def _snapshot(self, records):
        rows = []
        for record in records:
            arrangement = MosaicArrangement.from_record(record)
            refs = [asdict(self.api.agent.display_ref(panel['key'])) if panel else None
                    for name in arrangement.slots for panel in (self.api.panels.get(name),)]
            rows.append({'name': record['name'],
                         'arrangement': {'layout_id': arrangement.layout, 'slots': refs,
                                         'bezel_gap': arrangement.bezel_gap, 'compensate': arrangement.compensate},
                         'slot_names': list(arrangement.slots), **geometry(arrangement)})
        return {'revision': revision(records), 'arrangements': rows}

    def save(self, request):
        name = request.get('name')
        if (set(request) != {'revision', 'name', 'arrangement', 'replace'} or
                not isinstance(name, str) or not 1 <= len(name.strip()) <= 120 or
                type(request['replace']) is not bool):
            raise StudioError(400, 'invalid_mosaic', 'Provide a calibration name and arrangement.')
        name = name.strip()
        arrangement = self.arrangement(request['arrangement'])
        if len(arrangement.displays) < 2:
            raise StudioError(400, 'invalid_mosaic', 'Assign at least two displays to save a calibration.')
        with self.lock:
            settings = self.settings()
            rows = list(settings.mosaics)
            require_revision(request, revision(rows))
            index = next((i for i, row in enumerate(rows) if row['name'].casefold() == name.casefold()), None)
            if index is None:
                rows.append(arrangement.record(name))
            elif request['replace']:
                rows[index] = arrangement.record(name)
            else:
                raise StudioError(409, 'calibration_exists', 'Confirm replacement of the existing calibration.')
            if settings.save_mosaics(rows):
                raise StudioError(503, 'calibration_save_failed', 'Studio could not save this calibration.')
            return self._snapshot(rows)
