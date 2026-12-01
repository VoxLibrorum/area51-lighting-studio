"""Theme-library persistence tests; every write is confined to a temp directory."""
from concurrent.futures import ThreadPoolExecutor
import copy
import datetime
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import scenes
import themes
from test_scenes import design


class ThemeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.library = self.root / 'Theme Library'
        self.patch = patch.object(themes, 'THEME_DIR', self.library)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_complete_scene_roundtrip_preserves_all_leds_names_and_metadata(self):
        value = design(colors=[f'#{i * 1000 + 1:06x}' for i in range(101)],
                       names={str(i): f'LED {i} 🔥' for i in range(101)}, brightness=47)
        before = copy.deepcopy(value)
        path = themes.save_theme('  Nova’s Phoenix 🔥  ', value, 'Every position has its own color.')
        self.assertEqual(value, before)
        self.assertEqual(path.parent, self.library)
        self.assertEqual(themes.load_theme(path), scenes.normalize_scene(value))
        document = json.loads(path.read_text())
        self.assertEqual(document['theme']['name'], 'Nova’s Phoenix 🔥')
        self.assertEqual(document['theme']['description'], 'Every position has its own color.')
        self.assertIsNotNone(datetime.datetime.fromisoformat(document['theme']['created_utc']).tzinfo)
        listed = themes.list_themes()
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]['scene'], scenes.normalize_scene(value))
        self.assertEqual(listed[0]['path'], path)
        self.assertFalse(list(self.library.glob('.saving-theme-*')))

    def test_duplicate_title_never_overwrites_an_existing_theme(self):
        first = themes.save_theme('Purple', design())
        original = first.read_bytes()
        second = themes.save_theme('Purple', design(colors=['#00ff00'] * 101))
        self.assertNotEqual(first, second)
        self.assertEqual(first.read_bytes(), original)
        self.assertEqual(themes.load_theme(first)['colors'], ['#8000ff'] * 101)
        self.assertEqual(themes.load_theme(second)['colors'], ['#00ff00'] * 101)

    def test_concurrent_same_name_saves_publish_every_scene_without_replacement(self):
        def save(index):
            color = f'#{index + 1:06x}'
            path = themes.save_theme('Shared Flame', design(colors=[color] * 101))
            return path, color
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(save, range(12)))
        self.assertEqual(len({path for path, _ in results}), 12)
        for path, color in results:
            self.assertEqual(themes.load_theme(path)['colors'], [color] * 101)
        self.assertEqual(len(themes.list_themes()), 12)
        self.assertFalse(list(self.library.glob('.saving-theme-*')))

    def test_existing_unrelated_file_and_symlink_are_not_overwritten(self):
        themes.ensure_library()
        unrelated = self.library / 'Nova_Flame.json'
        unrelated.write_bytes(b'not a theme; keep me')
        path = themes.save_theme('Nova/Flame', design())
        self.assertNotEqual(path, unrelated)
        self.assertEqual(unrelated.read_bytes(), b'not a theme; keep me')
        outside = self.root / 'outside.txt'
        outside.write_text('keep this too')
        (self.library / 'Linked.json').symlink_to(outside)
        linked_save = themes.save_theme('Linked', design())
        self.assertNotEqual(linked_save.name, 'Linked.json')
        self.assertEqual(outside.read_text(), 'keep this too')

    def test_path_like_titles_stay_inside_library(self):
        for title in ('../../escape', '/tmp/escape', r'..\..\escape', 'a/b\\c:*?"<>|', '.', '..'):
            with self.subTest(title=title):
                path = themes.save_theme(title, design())
                self.assertEqual(path.parent.resolve(), self.library.resolve())
                self.assertEqual(path.suffix, '.json')
                self.assertTrue(path.is_file())
                self.assertFalse(any(c in path.name for c in '<>:"/\\|?*'))
                self.assertEqual(json.loads(path.read_text())['theme']['name'], title)
        self.assertEqual(set(self.root.iterdir()), {self.library})

    def test_unicode_filename_is_bounded_without_losing_display_title(self):
        title = '🔥' * 80
        first = themes.save_theme(title, design())
        second = themes.save_theme(title, design())
        self.assertLessEqual(len(first.stem.encode('utf-8')), 160)
        self.assertLess(len(second.name.encode('utf-8')), 255)
        self.assertEqual(json.loads(first.read_text())['theme']['name'], title)
        self.assertNotEqual(first, second)
        self.assertEqual(len(themes.list_themes()), 2)

    def test_invalid_name_scene_and_description_are_rejected_before_library_write(self):
        with patch.object(themes, 'ensure_library', side_effect=AssertionError('Must validate before creating library')):
            for name in ('', '  ', 'a' * 81, 'a\nb', 'a\x00b', None, 5, []):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    themes.save_theme(name, design())
            for value in (None, [], design(colors=['#8000ff'] * 100)):
                with self.subTest(scene=value), self.assertRaises(ValueError):
                    themes.save_theme('Valid name', value)
            for description in (None, 1, 'a' * 2001):
                with self.subTest(description=type(description)), self.assertRaises(ValueError):
                    themes.save_theme('Valid name', design(), description)
        self.assertFalse(self.library.exists())

    def test_bad_files_cannot_hide_good_themes(self):
        good = themes.save_theme('Good Theme', design())
        broken = {
            'syntax.json': b'{not json',
            'utf8.json': b'\xff\xfe',
            'scalar.json': b'null',
            'missing.json': b'{"version":1}',
            'oversized.json': b' ' * 256001,
            'deep.json': b'[' * 2000 + b']' * 2000,
        }
        for name, payload in broken.items():
            (self.library / name).write_bytes(payload)
        (self.library / 'directory.json').mkdir()
        (self.library / 'alias.json').symlink_to(good)
        listed = themes.list_themes()
        self.assertEqual([item['path'] for item in listed], [good])

    def test_metadata_fallback_is_safe_and_theme_sorting_is_stable(self):
        themes.ensure_library()
        for stem, metadata in (('zeta', {'name': ''}), ('Alpha', None), ('beta', {'name': 5, 'description': []})):
            value = design()
            value['theme'] = metadata
            (self.library / f'{stem}.json').write_text(json.dumps(value))
        listed = themes.list_themes()
        self.assertEqual([item['name'] for item in listed], ['Alpha', 'beta', 'zeta'])
        self.assertEqual([item['description'] for item in listed], ['', '', ''])

    def test_load_rejects_oversized_and_invalid_documents(self):
        themes.ensure_library()
        path = self.library / 'bad.json'
        for payload in (b' ' * 256001, b'null', b'{"version":1}', b'[' * 2000 + b']' * 2000):
            path.write_bytes(payload)
            with self.subTest(length=len(payload)), self.assertRaises(ValueError):
                themes.load_theme(path)


if __name__ == '__main__':
    unittest.main()
