"""Versioned canvases and named templates with explicit replacement."""

from dataclasses import dataclass
import json
from pathlib import Path
import re
import uuid
import tempfile

from ax206_dashboard.session import clean_widgets
from ax206_dashboard.screen_overlay import valid_canvas_size
from ax206_dashboard.state_json import write_json

TEMPLATES = Path(__file__).with_name('templates')


def canvas_document(raw):
    if (not isinstance(raw, dict) or raw.get('format') != 'ax206-canvas'
            or type(raw.get('version')) is not int or raw['version'] != 1):
        raise ValueError('Unsupported canvas file.')
    name = raw.get('name')
    if not isinstance(name, str) or not name.strip() or len(name) > 120:
        raise ValueError('Canvas name must contain 1–120 characters.')
    size = raw.get('size')
    if not valid_canvas_size(size):
        raise ValueError('Choose valid canvas dimensions.')
    widgets = clean_widgets(raw.get('widgets'))
    zoom = raw.get('zoom', 125)
    if isinstance(zoom, bool) or zoom not in (0, 25, 50, 75, 100, 125, 150, 200):
        raise ValueError('Invalid canvas zoom.')
    for key in ('grid', 'snap', 'guides'):
        if not isinstance(raw.get(key, True), bool):
            raise ValueError('Invalid canvas editor preferences.')
    selected = raw.get('selected')
    if not isinstance(selected, str) or selected not in {item['id'] for item in widgets}:
        selected = widgets[0]['id'] if widgets else None
    return {'format': 'ax206-canvas', 'version': 1, 'name': name.strip(), 'size': list(size),
            'widgets': widgets, 'zoom': zoom, 'grid': raw.get('grid', True),
            'snap': raw.get('snap', True), 'guides': raw.get('guides', True), 'selected': selected}


@dataclass(frozen=True)
class CanvasEntry:
    path: Path
    name: str
    template: bool = False


class CanvasLibrary:
    def __init__(self, folder):
        self.saved = Path(folder).expanduser().resolve() / 'canvases'
        self.errors = []

    def entries(self, templates=False):
        self.errors = []
        folder = TEMPLATES if templates else self.saved
        result = []
        if not folder.exists():
            return result
        try:
            paths = sorted(folder.glob('*.canvas.json'))
        except OSError as exc:
            self.errors.append(str(exc))
            return result
        for path in paths:
            try:
                document = self.read(CanvasEntry(path, '', templates))
                result.append(CanvasEntry(path, document['name'], templates))
            except (OSError, ValueError) as exc:
                self.errors.append(f'{path.name}: {exc}')
        if templates:
            # Older development exports gave every save a new filename. Keep
            # those files intact, but expose one current version per name.
            latest = {}
            for entry in result:
                try:
                    rank = (entry.path.stat().st_mtime_ns, entry.path.name)
                except OSError as exc:
                    self.errors.append(f'{entry.path.name}: {exc}')
                    continue
                key = entry.name.casefold()
                if key not in latest or rank > latest[key][0]:
                    latest[key] = (rank, entry)
            result = [entry for _rank, entry in latest.values()]
        return sorted(result, key=lambda entry: entry.name.casefold())

    def read(self, entry):
        return canvas_document(json.loads(entry.path.read_text(encoding='utf-8')))

    def template_named(self, name):
        key = name.strip().casefold()
        return next((entry for entry in self.entries(templates=True) if entry.name.casefold() == key), None)

    def save_template(self, document, entry=None):
        """Create a named template, or replace an explicitly confirmed entry."""
        document = canvas_document(document)
        existing = self.template_named(document['name'])
        if entry is None:
            if existing is not None:
                raise FileExistsError(f'A template named "{existing.name}" already exists.')
            slug = re.sub(r'[^a-z0-9]+', '-', document['name'].lower()).strip('-')[:48] or 'template'
            path = TEMPLATES / f'{slug}-{uuid.uuid4().hex[:12]}.canvas.json'
        else:
            if not entry.template or entry.path.resolve().parent != TEMPLATES.resolve():
                raise ValueError('Only a confirmed template in the template folder can be replaced.')
            if existing is None or existing.path.resolve() != entry.path.resolve():
                raise ValueError('The template changed. Save again to review the current version.')
            path = entry.path
        TEMPLATES.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=TEMPLATES, suffix='.tmp', delete=False) as output:
                temporary = Path(output.name)
                output.write(json.dumps(document, indent=2, allow_nan=False) + '\n')
            if entry is None:
                path.hardlink_to(temporary)  # Atomic publication; fails if the target exists.
            else:
                temporary.replace(path)  # The old file survives a failed replacement.
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        return CanvasEntry(path, document['name'], True)

    def save(self, document, entry=None):
        document = canvas_document(document)
        if entry is not None:
            if entry.template or entry.path.resolve().parent != self.saved:
                raise ValueError('Templates cannot be overwritten. Save a new canvas in your library.')
            path = entry.path
        else:
            slug = re.sub(r'[^a-z0-9]+', '-', document['name'].lower()).strip('-')[:48] or 'canvas'
            path = self.saved / f'{slug}-{uuid.uuid4().hex[:12]}.canvas.json'
        self.saved.mkdir(parents=True, exist_ok=True)
        write_json(path, document)
        return CanvasEntry(path, document['name'])
