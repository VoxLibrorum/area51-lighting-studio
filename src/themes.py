"""Portable named lighting themes stored independently of the application."""
import colorsys
import datetime
import json
import os
from pathlib import Path
import re
import tempfile

from scenes import normalize_scene
from paths import THEME_DIR



def ensure_library():
    THEME_DIR.mkdir(parents=True, exist_ok=True)
    return THEME_DIR


def clean_title(name):
    if not isinstance(name, str):
        raise ValueError('Enter a theme name')
    name = name.strip()
    if not name or len(name) > 80 or any(ord(c) < 32 for c in name):
        raise ValueError('Use a theme name of 1 to 80 characters')
    return name


def read_document(path):
    with Path(path).open('rb') as stream:
        raw = stream.read(256001)
    if len(raw) > 256000:
        raise ValueError('This theme file is too large')
    try:
        value = json.loads(raw.decode('utf-8'))
    except RecursionError as error:
        raise ValueError('This theme has too many nested objects') from error
    scene = normalize_scene(value)
    return value, scene


def load_theme(path):
    return read_document(path)[1]


def list_themes():
    themes = []
    for path in ensure_library().glob('*.json'):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            value, scene = read_document(path)
            metadata = value.get('theme', {})
            if not isinstance(metadata, dict):
                metadata = {}
            name = metadata.get('name', path.stem)
            description = metadata.get('description', '')
            if not isinstance(name, str) or not name.strip():
                name = path.stem
            if not isinstance(description, str):
                description = ''
            themes.append({'path': path, 'name': name[:160],
                           'description': description[:2000], 'scene': scene})
        except (OSError, ValueError, TypeError):
            # One broken/import-in-progress file must not hide the other themes.
            continue
    return sorted(themes, key=lambda item: (item['name'].casefold(), item['path'].name.casefold()))


def save_theme(name, scene, description=''):
    name = clean_title(name)
    scene = normalize_scene(scene)
    if not isinstance(description, str) or len(description) > 2000:
        raise ValueError('Use a description of at most 2,000 characters')
    folder = ensure_library()
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', name).strip(' .') or 'Theme'
    while len(stem.encode('utf-8')) > 160:
        stem = stem[:-1]
    document = {**scene, 'theme': {'name': name, 'description': description,
                'created_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()}}
    fd, temporary_name = tempfile.mkstemp(prefix='.saving-theme-', suffix='.tmp', dir=folder)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(document, stream, indent=2, ensure_ascii=False)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        for copy_number in range(1, 10001):
            suffix = '' if copy_number == 1 else f' ({copy_number})'
            destination = folder / (stem + suffix + '.json')
            try:
                # Atomic publication that cannot replace an existing theme.
                os.link(temporary, destination)
                temporary.unlink()
                directory = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
                return destination
            except FileExistsError:
                continue
        raise ValueError('Too many copies share this name; choose another name')
    finally:
        temporary.unlink(missing_ok=True)


def starter_themes():
    purple, cyan = '#8000ff', '#00b4ff'
    def design(colors, effect='static', period=12000, brightness=60):
        return normalize_scene({'version': 1, 'colors': colors, 'brightness': brightness,
                                'effect': effect, 'period_ms': period})
    rainbow = ['#' + ''.join(f'{round(c*255):02x}' for c in colorsys.hsv_to_rgb(i/101, 1, 1))
               for i in range(101)]
    order = list(range(0, 96, 2)) + list(range(95, 0, -2)) + list(range(96, 101))
    gradient, alternating = [purple] * 101, [purple] * 101
    a, b = bytes.fromhex(purple[1:]), bytes.fromhex(cyan[1:])
    palette = ['#' + ''.join(f'{round(x+(y-x)*i/7):02x}' for x, y in zip(a, b)) for i in range(8)]
    for index, zone in enumerate(order):
        gradient[zone] = palette[min(7, index*8//101)]
        alternating[zone] = purple if index % 2 == 0 else cyan
    flames = ['#c82a00', '#ed4500', '#ff6900', '#ff9710', '#ffb62d', '#ff7c00', '#ff9508']
    violet = ['#6200a8', '#7a00c8', '#9400e8', '#b02bff', '#d45dff', '#8e13df', '#b43aff']
    fire = [flames[min(6, zone//16)] for zone in range(101)]
    purple_fire = [violet[min(6, zone//16)] for zone in range(101)]
    return [
        ('First Purple', design([purple]*101), 'Our first full-case success: purple at 60% brightness.'),
        ('Purple Breathing', design([purple]*101, 'breathe', 6000), 'Purple gently brightens and fades over six seconds.'),
        ('Slow Rainbow Cycle', design([purple]*101, 'cycle'), 'The twelve-second color cycle with the gentler fade timing.'),
        ('First Rainbow - 101 Colors', design(rainbow), 'A distinct steady rainbow color for every numbered position.'),
        ('Cyan and Purple Split', design([cyan]*48+[purple]*53), 'The blue-topped purple split that proved individual color control.'),
        ('Twilight Gradient', design(gradient), 'Eight bands from purple to cyan around the approximate loop.'),
        ('Purple and Cyan Alternating', design(alternating), 'Alternating purple and cyan along the approximate loop.'),
        ('Warm Lantern', design(['#fff1df']*101, brightness=35), 'A gentle warm white at 35% brightness.'),
        ('Living Fire', design(fire, 'fire', 4000), 'Uneven ember, orange, and gold flickers across seven independently phased sections.'),
        ('Purple Embers', design(purple_fire, 'fire', 6000), 'A slower violet-and-magenta fire for the same tower, with your favorite purple glow.'),
    ]
