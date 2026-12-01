#!/usr/bin/python3
"""Install this checkout for one user; never install packages or device rules."""
import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import sys

ROOT = Path(__file__).resolve().parent
APP = 'area51-lighting-studio'
MODULES = ('case_lights.py', 'case_map.py', 'color_wheel.py', 'gui.py',
           'paths.py', 'photo_map.py', 'scenes.py', 'telemetry.py',
           'themes.py', 'zone_controls.py')


def desktop_argument(value):
    # Desktop Entry Exec quoting is different from shell quoting.
    value = str(value).replace('%', '%%')
    for character in ('\\', '"', '`', '$'):
        value = value.replace(character, '\\' + character)
    # Encode Exec's quoting through the Desktop Entry string escaping layer.
    return ('"' + value + '"').replace('\\', '\\\\')


def install(prefix, seed_themes=False, dry_run=False):
    prefix = Path(prefix).expanduser().absolute()
    if any(ord(c) < 32 for c in str(prefix)):
        raise ValueError('Installation path must not contain control characters')
    library = prefix / 'lib' / APP
    wrappers = {prefix / 'bin' / APP: 'gui.py',
                prefix / 'bin' / 'area51-lighting-cli': 'case_lights.py'}
    desktop = prefix / 'share/applications/area51-lighting-studio.desktop'
    icon = prefix / 'share/icons/hicolor/scalable/apps/area51-lighting-studio.svg'
    targets = [library, *wrappers, desktop, icon]
    for target in targets:
        if target.exists() or target.is_symlink():
            raise ValueError(f'Refusing to overwrite an existing installation item: {target}')
    for name in MODULES:
        if not (ROOT / 'src' / name).is_file():
            raise ValueError(f'Missing source module: {name}')
    if not (ROOT / 'packaging/area51-lighting-studio.svg').is_file():
        raise ValueError('Missing application icon')
    summary = {'prefix': str(prefix), 'items': [str(p) for p in targets],
               'seed_themes': seed_themes, 'dry_run': dry_run,
               'system_permissions_changed': False}
    if dry_run:
        return summary
    library.mkdir(parents=True)
    for name in MODULES:
        shutil.copyfile(ROOT / 'src' / name, library / name)
    for target, module in wrappers.items():
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('x') as stream:
            stream.write('#!/bin/sh\nexec /usr/bin/python3 -B ' +
                         shlex.quote(str(library / module)) + ' "$@"\n')
        target.chmod(0o755)
    icon.parent.mkdir(parents=True, exist_ok=True)
    with icon.open('xb') as stream:
        stream.write((ROOT / 'packaging/area51-lighting-studio.svg').read_bytes())
    desktop.parent.mkdir(parents=True, exist_ok=True)
    with desktop.open('x') as stream:
        stream.write('[Desktop Entry]\nVersion=1.0\nType=Application\n'
                     'Name=Area-51 Lighting Studio\n'
                     'Comment=Design and apply lighting for the tested Alienware AW-ELC controller\n'
                     'Exec=' + desktop_argument(prefix / 'bin' / APP) + '\n'
                     'Icon=' + str(icon).replace('\\', '\\\\') + '\n'
                     'Terminal=false\nCategories=Settings;HardwareSettings;\nStartupNotify=false\n')
    if seed_themes:
        sys.path.insert(0, str(library))
        from themes import save_theme, starter_themes
        summary['themes'] = [str(save_theme(name, scene, description))
                             for name, scene, description in starter_themes()]
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', type=Path, default=Path.home() / '.local')
    parser.add_argument('--seed-themes', action='store_true',
                        help='Copy starter themes into this user\'s XDG data directory')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    if os.geteuid() == 0:
        parser.error('Run this per-user installer as your normal desktop user, not root')
    try:
        print(json.dumps(install(args.prefix, args.seed_themes, args.dry_run), indent=2))
    except (OSError, ValueError) as error:
        parser.exit(1, f'Installation stopped: {error}\n')


if __name__ == '__main__':
    main()
