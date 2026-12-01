"""Portable case photographs and measured LED positions, separate from themes."""
import copy
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import tempfile
import uuid
from paths import MAP_DIR

DEFAULT_FOLDER = MAP_DIR
MAX_DOCUMENT = 512_000
MAX_IMAGE = 40_000_000


def zone_key(zone):
    if type(zone) is int and 0 <= zone <= 100:
        return str(zone)
    if isinstance(zone, str) and zone in {str(i) for i in range(101)}:
        return zone
    raise ValueError('Choose an LED number from 0 to 100')


def title(value):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 80:
        raise ValueError('Use a photo name of 1 to 80 characters')
    if any(ord(c) < 32 for c in value):
        raise ValueError('Photo names cannot contain control characters')
    return value.strip()


def normalize_map(value):
    if not isinstance(value, dict) or type(value.get('version')) is not int or value['version'] != 1:
        raise ValueError('This case map needs version 1')
    views = value.get('views')
    if not isinstance(views, list) or len(views) > 32:
        raise ValueError('A case map supports up to 32 photographs')
    result, ids = [], set()
    for view in views:
        if not isinstance(view, dict):
            raise ValueError('Invalid photo view')
        ident = view.get('id')
        if not isinstance(ident, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}', ident) or ident in ids:
            raise ValueError('Each photograph needs a unique ID')
        ids.add(ident)
        image = view.get('image')
        if not isinstance(image, str) or not re.fullmatch(r'images/[a-zA-Z0-9_-]{1,100}\.(png|jpg)', image):
            raise ValueError('Photographs must be stored inside the map images folder')
        points = view.get('points')
        if not isinstance(points, dict) or len(points) > 101:
            raise ValueError('Invalid LED positions')
        clean_points = {}
        for key, point in points.items():
            key = zone_key(key)
            if not isinstance(point, list) or len(point) != 2 or any(
                type(n) not in (int, float) or not 0 <= n <= 1 or not math.isfinite(n) for n in point
            ):
                raise ValueError('LED positions must be inside the photograph')
            clean_points[key] = [float(n) for n in point]
        result.append({'id': ident, 'name': title(view.get('name')), 'image': image, 'points': clean_points})
    active = value.get('active_view')
    if active is not None and not isinstance(active, str):
        raise ValueError('The selected photograph must have a text ID')
    if (result and active not in ids) or (not result and active is not None):
        raise ValueError('The selected photograph is missing')
    excluded = value.get('no_effect', [])
    if not isinstance(excluded, list) or any(type(n) is not int or not 0 <= n <= 100 for n in excluded):
        raise ValueError('Invalid no-visible-effect light numbers')
    return {'version': 1, 'views': result, 'active_view': active, 'no_effect': sorted(set(excluded))}


def image_metadata(path):
    """Bound both file size and decoded dimensions before accepting a photo."""
    path = Path(path)
    if not path.is_file() or not 0 < path.stat().st_size <= MAX_IMAGE:
        raise ValueError('Choose a PNG or JPEG photograph smaller than 40 MB')
    import gi
    gi.require_version('GdkPixbuf', '2.0')
    from gi.repository import GdkPixbuf, GLib
    try:
        info, width, height = GdkPixbuf.Pixbuf.get_file_info(str(path))
        if info is None or info.get_name() not in ('png', 'jpeg'):
            raise ValueError('Choose a PNG or JPEG photograph')
        if not 0 < width <= 16000 or not 0 < height <= 16000 or width * height > 40_000_000:
            raise ValueError('Photograph is too large; use an image below 40 megapixels')
        # Verify that it decodes; the mapper also loads a bounded display copy.
        GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), 2048, 2048, True)
        return 'jpg' if info.get_name() == 'jpeg' else 'png'
    except GLib.Error as error:
        raise ValueError('This photograph could not be decoded') from error


class MapStore:
    def __init__(self, folder=None):
        self.folder = Path(folder) if folder is not None else DEFAULT_FOLDER
        self.path = self.folder / 'map.json'
        self.history = []
        self._raw = self._read()
        if self._raw is None:
            self.data = {'version': 1, 'views': [], 'active_view': None, 'no_effect': []}
        else:
            try:
                self.data = normalize_map(json.loads(self._raw))
            except (RecursionError, UnicodeError) as error:
                raise ValueError('The saved case map is unreadable; the original file was kept') from error

    def _read(self):
        try:
            with self.path.open('rb') as stream:
                data = stream.read(MAX_DOCUMENT + 1)
            if len(data) > MAX_DOCUMENT:
                raise ValueError('The saved case map is too large')
            return data
        except FileNotFoundError:
            return None

    def _commit(self, data, remember=True):
        data = normalize_map(data)
        raw = (json.dumps(data, indent=2, ensure_ascii=False) + '\n').encode('utf-8')
        self.folder.mkdir(parents=True, exist_ok=True)
        with (self.folder / '.map.lock').open('a+b') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if self._read() != self._raw:
                raise ValueError('This map changed in another window. Reopen the app to reload it.')
            fd, temporary = tempfile.mkstemp(prefix='.saving-map-', suffix='.tmp', dir=self.folder)
            try:
                with os.fdopen(fd, 'wb') as stream:
                    stream.write(raw)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, self.path)
                directory = os.open(self.folder, os.O_DIRECTORY | os.O_RDONLY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
            finally:
                Path(temporary).unlink(missing_ok=True)
            if remember:
                self.history.append(copy.deepcopy(self.data))
                self.history = self.history[-100:]
            self.data, self._raw = data, raw

    def view(self):
        return next((view for view in self.data['views'] if view['id'] == self.data['active_view']), None)

    def image_path(self, view=None):
        view = self.view() if view is None else view
        if view is None:
            raise ValueError('Add a case photograph first')
        relative = PurePosixPath(view['image'])
        path = self.folder.joinpath(*relative.parts)
        if not path.resolve().is_relative_to(self.folder.resolve()):
            raise ValueError('The photograph path points outside this case map')
        return path

    def select_view(self, ident):
        data = copy.deepcopy(self.data)
        data['active_view'] = ident
        self._commit(data, remember=False)

    def add_image(self, source_path, name=None):
        source = Path(source_path)
        name = title(name if name is not None else source.stem[:80])
        # Work on a private snapshot so import cannot change underneath decoding.
        with source.open('rb') as stream:
            raw = stream.read(MAX_IMAGE + 1)
        if not 0 < len(raw) <= MAX_IMAGE:
            raise ValueError('Choose a PNG or JPEG photograph smaller than 40 MB')
        self.folder.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix='.importing-', dir=self.folder)
        try:
            with os.fdopen(fd, 'wb') as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            extension = image_metadata(temporary)
            digest = hashlib.sha256(raw).hexdigest()
            relative = f'images/{digest}.{extension}'
            if len(self.data['views']) >= 32:
                raise ValueError('This map already contains 32 photographs')
            images = self.folder / 'images'
            images.mkdir(exist_ok=True)
            if not images.resolve().is_relative_to(self.folder.resolve()):
                raise ValueError('The images folder points outside this case map')
            destination = self.folder / relative
            try:
                os.link(temporary, destination)
            except FileExistsError:
                if destination.is_symlink() or destination.read_bytes() != raw:
                    raise ValueError('An existing image file conflicts with this photograph')
            directory = os.open(images, os.O_DIRECTORY | os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
            view = {'id': uuid.uuid4().hex, 'name': name, 'image': relative, 'points': {}}
            data = copy.deepcopy(self.data)
            data['views'].append(view)
            data['active_view'] = view['id']
            self._commit(data)
            return self.view()
        finally:
            Path(temporary).unlink(missing_ok=True)

    def set_point(self, zone, x, y):
        key = zone_key(zone)
        data = copy.deepcopy(self.data)
        view = next((v for v in data['views'] if v['id'] == data['active_view']), None)
        if view is None:
            raise ValueError('Add a case photograph first')
        view['points'][key] = [x, y]
        self._commit(data)

    def remove_point(self, zone):
        key = zone_key(zone)
        data = copy.deepcopy(self.data)
        view = next((v for v in data['views'] if v['id'] == data['active_view']), None)
        if view is None:
            raise ValueError('Add a case photograph first')
        view['points'].pop(key, None)
        self._commit(data)

    def set_no_effect(self, zone, enabled):
        key = int(zone_key(zone))
        if type(enabled) is not bool:
            raise ValueError('No-visible-effect must be on or off')
        data = copy.deepcopy(self.data)
        ids = set(data['no_effect'])
        ids.add(key) if enabled else ids.discard(key)
        data['no_effect'] = sorted(ids)
        self._commit(data)

    def undo(self):
        if not self.history:
            return False
        previous = self.history[-1]
        self._commit(previous, remember=False)
        self.history.pop()
        return True
