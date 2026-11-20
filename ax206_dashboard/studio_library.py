"""Browser access to versioned canvas documents in the engine library."""

from hashlib import sha256
import json
from threading import Lock

from ax206_dashboard.canvas_library import CanvasLibrary, canvas_document
from ax206_dashboard.compound import WidgetLibrary, fresh_editor_ids
from ax206_dashboard.protocol_error import StudioError
from ax206_dashboard.widget_style import WidgetDefaults


def design_id(entry, document):
    data = json.dumps(document, sort_keys=True, ensure_ascii=True).encode()
    return sha256(entry.path.name.encode() + b'\0' + data).hexdigest()


def revision(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def require_revision(request, current):
    if request.get('revision') != current:
        raise StudioError(409, 'library_conflict', 'This entry changed. Reload it before saving again.')


class StudioLibrary:
    def __init__(self, folder):
        self.folder = folder
        self.write_lock = Lock()

    @staticmethod
    def snapshot(entry):
        kind = 'template' if entry.template else 'canvas'
        ident = sha256(f'{kind}\0{entry.path.name}'.encode()).hexdigest()
        raw = entry.path.read_bytes()
        document = canvas_document(json.loads(raw.decode('utf-8')))
        summary = {'id': ident, 'kind': kind, 'name': document['name'],
                   'revision': sha256(raw).hexdigest()}
        if not entry.template:
            summary['design_id'] = design_id(entry, document)
        return summary, document

    def records(self, library, templates=False):
        for entry in library.entries(templates):
            try:
                summary, document = self.snapshot(entry)
            except (OSError, ValueError):
                continue
            yield entry, summary, document

    def list(self):
        library = CanvasLibrary(self.folder)
        return [summary for templates in (False, True)
                for _, summary, _ in self.records(library, templates)]

    def read(self, ident):
        library = CanvasLibrary(self.folder)
        for templates in (False, True):
            for _, summary, document in self.records(library, templates):
                if summary['id'] == ident:
                    return {**summary, 'document': document}
        raise StudioError(404, 'canvas_not_found', 'Refresh the library to find an available canvas or template.')

    def save(self, request):
        fields = set(request)
        creating = fields == {'document'}
        if not creating and (fields != {'id', 'revision', 'document'} or
                             any(not isinstance(request[key], str) or len(request[key]) != 64
                                 for key in ('id', 'revision'))):
            raise StudioError(400, 'invalid_canvas_save', 'Provide a canvas document and, for updates, its ID and revision.')
        try:
            document = canvas_document(request['document'])
        except ValueError as exc:
            raise StudioError(400, 'invalid_canvas', str(exc)) from exc
        library = CanvasLibrary(self.folder)
        with self.write_lock:
            entry = None
            if creating:
                fresh_editor_ids(document['widgets'])
            else:
                for candidate, summary, _ in self.records(library):
                    if summary['id'] == request['id'] and summary['revision'] == request['revision']:
                        entry = candidate
                        break
                if entry is None:
                    raise StudioError(409, 'canvas_conflict',
                                      'The saved canvas changed or is unavailable. Reopen it or save your draft as a copy.')
            saved = library.save(document, entry)
            summary, document = self.snapshot(saved)
        return {**summary, 'document': document}

    def widgets(self):
        library = WidgetLibrary(self.folder)
        rows = []
        for entry in library.entries():
            try:
                name, widget = library.read(entry)
            except (OSError, ValueError):
                continue
            ident = sha256(entry.path.name.encode()).hexdigest()
            rows.append((entry, {'id': ident, 'name': name, 'widget': widget,
                                 'revision': revision([name, widget])}))
        return rows

    def save_widget(self, request):
        required = {'name', 'widget'}
        updating = 'id' in request
        if set(request) != required | ({'id', 'revision'} if updating else set()):
            raise StudioError(400, 'invalid_widget_save', 'Provide a name and compound widget.')
        with self.write_lock:
            entry = None
            if updating:
                match = next(((entry, row) for entry, row in self.widgets() if row['id'] == request['id']), None)
                entry, current = match if match else (None, {})
                if entry is None:
                    raise StudioError(409, 'library_conflict', 'The widget was removed. Reload the widget library.')
                require_revision(request, current['revision'])
            try:
                saved = WidgetLibrary(self.folder).save(request['name'], request['widget'], entry)
            except FileExistsError as exc:
                raise StudioError(409, 'widget_exists', str(exc)) from exc
            except ValueError as exc:
                raise StudioError(400, 'invalid_widget', str(exc)) from exc
            return next(row for entry, row in self.widgets() if entry.path == saved.path)

    def defaults(self):
        kinds = WidgetDefaults(self.folder).load()
        return {'kinds': kinds, 'revision': revision(kinds)}

    def save_defaults(self, request):
        if set(request) != {'revision', 'kind', 'preset'}:
            raise StudioError(400, 'invalid_defaults', 'Provide a display type and a preset or null.')
        with self.write_lock:
            require_revision(request, self.defaults()['revision'])
            try:
                WidgetDefaults(self.folder).save(request['kind'], request['preset'])
            except ValueError as exc:
                raise StudioError(400, 'invalid_defaults', str(exc)) from exc
            return self.defaults()
