"""Photo map persistence tests: all files stay in disposable temporary folders."""
import copy
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib

import case_map


def png_bytes(rgb=(40, 80, 120), width=2, height=2):
    """Create a real, tiny RGB PNG without image libraries or external fixtures."""
    def chunk(kind, data):
        return (struct.pack('>I', len(data)) + kind + data
                + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff))

    pixels = (b'\0' + bytes(rgb) * width) * height
    return (b'\x89PNG\r\n\x1a\n'
            + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(pixels)) + chunk(b'IEND', b''))


class CaseMapTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='area51-case-map-test-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.folder = self.root / 'Case Map'
        self.photo = self.root / 'Original front.png'
        self.photo.write_bytes(png_bytes())
        self.other_photo = self.root / 'Original side.png'
        self.other_photo.write_bytes(png_bytes((220, 90, 30)))
        # Even an accidental default constructor is confined to this test folder.
        default = patch.object(case_map, 'DEFAULT_FOLDER', self.folder)
        default.start()
        self.addCleanup(default.stop)
        self.store = case_map.MapStore(self.folder)

    def reload(self):
        return case_map.MapStore(self.folder)

    def assert_no_temporary_files(self):
        self.assertFalse(list(self.folder.glob('.saving-map-*')))
        self.assertFalse(list(self.folder.glob('.importing-*')))

    def test_opening_empty_map_does_not_create_files(self):
        self.assertIsNone(self.store.view())
        self.assertFalse(self.store.undo())
        self.assertFalse(self.folder.exists())
        with self.assertRaises(ValueError):
            self.store.set_point(4, .2, .3)
        self.assertFalse(self.folder.exists())

    def test_normalized_positions_survive_reload_and_switching_photographs(self):
        front = self.store.add_image(self.photo, 'Front')['id']
        self.store.set_point(4, .125, .875)
        self.store.set_point(100, 0, 1)
        side = self.store.add_image(self.other_photo, 'Side')['id']
        self.store.set_point('4', .8125, .0625)
        self.store = self.reload()
        self.assertEqual(self.store.view()['id'], side)
        self.assertEqual(self.store.view()['points'], {'4': [.8125, .0625]})
        self.store.select_view(front)
        self.assertEqual(self.store.view()['points'], {'4': [.125, .875], '100': [0., 1.]})
        self.assertEqual(self.reload().view(), self.store.view())
        self.store.select_view(side)
        self.assertEqual(self.store.view()['points'], {'4': [.8125, .0625]})

    def test_complete_map_roundtrip_preserves_all_light_numbers_and_unicode_names(self):
        self.store.add_image(self.photo, '  My front 🔥  ')
        expected_points = {}
        for zone in range(101):
            point = [zone / 100, (100 - zone) / 100]
            self.store.set_point(zone, *point)
            expected_points[str(zone)] = point
        for zone in (100, 0, 47):
            self.store.set_no_effect(zone, True)
        expected = copy.deepcopy(self.store.data)
        loaded = self.reload()
        self.assertEqual(loaded.data, expected)
        self.assertEqual(loaded.view()['name'], 'My front 🔥')
        self.assertEqual(loaded.view()['points'], expected_points)
        self.assertEqual(loaded.data['no_effect'], [0, 47, 100])
        self.assertEqual(json.loads(loaded.path.read_text()), expected)
        self.assertEqual(loaded.image_path().read_bytes(), self.photo.read_bytes())
        self.assert_no_temporary_files()

    def test_identical_image_reuses_archive_but_creates_independent_unmapped_view(self):
        first = self.store.add_image(self.photo, 'Front')['id']
        self.store.set_point(8, .25, .5)
        first_image = self.store.view()['image']
        alias = self.root / 'Renamed photo.png'
        alias.write_bytes(self.photo.read_bytes())
        duplicate = self.store.add_image(alias, 'Another title')
        self.assertNotEqual(duplicate['id'], first)
        self.assertEqual(duplicate['name'], 'Another title')
        self.assertEqual(duplicate['points'], {})
        self.assertEqual(duplicate['image'], first_image)
        self.assertEqual(len(self.store.data['views']), 2)
        self.assertEqual(len(list((self.folder / 'images').iterdir())), 1)
        self.store.set_point(8, .75, .125)
        self.assertEqual(self.reload().view()['points'], {'8': [.75, .125]})
        self.store.select_view(first)
        self.assertEqual(self.store.view()['points'], {'8': [.25, .5]})
        self.assert_no_temporary_files()

    def test_imported_photo_is_independent_of_later_source_edits_or_deletion(self):
        original = self.photo.read_bytes()
        self.store.add_image(self.photo)
        archived = self.store.image_path()
        self.assertNotEqual(archived.resolve(), self.photo.resolve())
        self.photo.write_bytes(png_bytes((255, 0, 255)))
        self.assertEqual(archived.read_bytes(), original)
        self.photo.unlink()
        self.assertEqual(self.reload().image_path().read_bytes(), original)
        self.assertEqual(case_map.image_metadata(archived), 'png')

    def test_no_visible_effect_annotation_preserves_physical_positions_in_every_view(self):
        front = self.store.add_image(self.photo)['id']
        self.store.set_point(9, .1, .2)
        self.store.add_image(self.other_photo)
        self.store.set_point(9, .8, .7)
        positions = [copy.deepcopy(view['points']) for view in self.store.data['views']]
        self.store.set_no_effect(9, True)
        self.assertEqual(self.store.data['no_effect'], [9])
        self.assertEqual([view['points'] for view in self.store.data['views']], positions)
        self.store.select_view(front)
        self.store.set_point(9, .3, .4)
        self.assertEqual(self.store.data['no_effect'], [9])
        self.store.set_no_effect('9', False)
        self.assertEqual(self.reload().data['no_effect'], [])
        self.assertEqual(self.store.view()['points']['9'], [.3, .4])

    def test_remove_point_only_changes_selected_view_and_is_undoable(self):
        front = self.store.add_image(self.photo)['id']
        self.store.set_point(4, .1, .2)
        side = self.store.add_image(self.other_photo)['id']
        self.store.set_point(4, .8, .9)
        self.store.remove_point(4)
        self.assertNotIn('4', self.reload().view()['points'])
        self.store.select_view(front)
        self.assertEqual(self.store.view()['points']['4'], [.1, .2])
        self.assertTrue(self.store.undo())
        self.assertEqual(self.store.view()['id'], side)
        self.assertEqual(self.reload().view()['points']['4'], [.8, .9])

    def test_undo_restores_replaced_position_then_annotation_then_image_import(self):
        empty = copy.deepcopy(self.store.data)
        self.store.add_image(self.photo)
        imported = copy.deepcopy(self.store.data)
        self.store.set_point(23, .1, .2)
        positioned = copy.deepcopy(self.store.data)
        self.store.set_no_effect(23, True)
        annotated = copy.deepcopy(self.store.data)
        self.store.set_point(23, .9, .8)
        for expected in (annotated, positioned, imported, empty):
            self.assertTrue(self.store.undo())
            self.assertEqual(self.store.data, expected)
            self.assertEqual(self.reload().data, expected)
        self.assertFalse(self.store.undo())
        self.assert_no_temporary_files()

    def test_stale_instances_cannot_replace_newer_changes_or_consume_undo(self):
        self.store.add_image(self.photo)
        self.store.set_point(8, .1, .2)
        stale = self.reload()
        self.store.set_point(8, .9, .8)
        current = self.store.path.read_bytes()
        stale_before = copy.deepcopy(stale.data)
        with self.assertRaisesRegex(ValueError, 'another window'):
            stale.set_no_effect(8, True)
        self.assertEqual(stale.data, stale_before)
        self.assertEqual(stale.path.read_bytes(), current)
        fresh = self.reload()
        fresh.set_no_effect(4, True)
        current = fresh.path.read_bytes()
        history = copy.deepcopy(self.store.history)
        with self.assertRaisesRegex(ValueError, 'another window'):
            self.store.undo()
        self.assertEqual(self.store.history, history)
        self.assertEqual(self.store.path.read_bytes(), current)

    def test_invalid_coordinates_never_change_memory_disk_or_undo_history(self):
        self.store.add_image(self.photo)
        self.store.set_point(3, .4, .6)
        before, saved = copy.deepcopy(self.store.data), self.store.path.read_bytes()
        history = copy.deepcopy(self.store.history)
        for invalid in (-.001, 1.001, float('nan'), float('inf'), -float('inf'),
                        True, False, None, '.5', [], {}, 10 ** 1000):
            for axis in (0, 1):
                point = [.5, .5]
                point[axis] = invalid
                with self.subTest(value=repr(invalid), axis=axis), self.assertRaises(ValueError):
                    self.store.set_point(3, *point)
                self.assertEqual(self.store.data, before)
                self.assertEqual(self.store.path.read_bytes(), saved)
                self.assertEqual(self.store.history, history)

    def test_invalid_light_numbers_and_annotation_flags_are_rejected(self):
        self.store.add_image(self.photo)
        saved = self.store.path.read_bytes()
        for zone in (-1, 101, 1.0, True, False, '01', '-1', '101', '1.0', '', None, []):
            for operation in (lambda: self.store.set_point(zone, .5, .5),
                              lambda: self.store.remove_point(zone),
                              lambda: self.store.set_no_effect(zone, True)):
                with self.subTest(zone=zone), self.assertRaises(ValueError):
                    operation()
        for enabled in (0, 1, None, 'yes', []):
            with self.subTest(enabled=enabled), self.assertRaises(ValueError):
                self.store.set_no_effect(3, enabled)
        self.assertEqual(self.store.path.read_bytes(), saved)

    def test_invalid_view_selection_is_rejected_without_overwriting_map(self):
        self.store.add_image(self.photo)
        saved = self.store.path.read_bytes()
        for ident in ('unknown', None, [], {}, True):
            with self.subTest(ident=ident), self.assertRaises(ValueError):
                self.store.select_view(ident)
            self.assertEqual(self.store.path.read_bytes(), saved)

    def test_unsafe_image_paths_in_documents_are_rejected_and_original_is_kept(self):
        self.store.add_image(self.photo)
        document = copy.deepcopy(self.store.data)
        for image in ('../outside.png', '/tmp/outside.png', 'images/../../outside.png',
                      'images/subdir/photo.png', r'images\outside.png', 'images/photo.svg'):
            document['views'][0]['image'] = image
            raw = json.dumps(document).encode()
            self.store.path.write_bytes(raw)
            with self.subTest(image=image), self.assertRaises(ValueError):
                self.reload()
            self.assertEqual(self.store.path.read_bytes(), raw)

    def test_corrupt_or_oversized_saved_maps_are_never_silently_replaced(self):
        self.folder.mkdir()
        invalid_files = (b'{bad json', b'\xff\xfe', b'null', b'{"version":1}',
                         b' ' * (case_map.MAX_DOCUMENT + 1), b'[' * 2000 + b']' * 2000)
        for raw in invalid_files:
            self.store.path.write_bytes(raw)
            with self.subTest(size=len(raw)), self.assertRaises(ValueError):
                self.reload()
            self.assertEqual(self.store.path.read_bytes(), raw)
            with self.assertRaises(ValueError):
                self.store.set_no_effect(4, True)
            self.assertEqual(self.store.path.read_bytes(), raw)
        self.assert_no_temporary_files()

    def test_invalid_image_never_adds_view_or_changes_existing_map(self):
        self.store.add_image(self.photo)
        saved = self.store.path.read_bytes()
        before = copy.deepcopy(self.store.data)
        bad = self.root / 'broken.png'
        for content in (b'', b'not an image', png_bytes()[:40]):
            bad.write_bytes(content)
            with self.subTest(size=len(content)), self.assertRaises(ValueError):
                self.store.add_image(bad)
            self.assertEqual(self.store.data, before)
            self.assertEqual(self.store.path.read_bytes(), saved)
            self.assertEqual(len(list((self.folder / 'images').iterdir())), 1)
            self.assert_no_temporary_files()

    def test_invalid_first_image_leaves_no_saved_map(self):
        bad = self.root / 'broken.png'
        bad.write_bytes(b'not an image')
        with self.assertRaises(ValueError):
            self.store.add_image(bad)
        self.assertEqual(self.store.data['views'], [])
        self.assertFalse(self.store.path.exists())
        self.assertFalse((self.folder / 'images').exists())
        self.assert_no_temporary_files()

    def test_oversized_image_is_rejected_without_importing(self):
        with patch.object(case_map, 'MAX_IMAGE', len(self.photo.read_bytes()) - 1):
            with self.assertRaises(ValueError):
                self.store.add_image(self.photo)
        self.assertFalse(self.folder.exists())

    def test_existing_conflicting_archived_image_is_never_overwritten(self):
        images = self.folder / 'images'
        images.mkdir(parents=True)
        digest = hashlib.sha256(self.photo.read_bytes()).hexdigest()
        destination = images / f'{digest}.png'
        destination.write_bytes(b'keep this existing file')
        with self.assertRaises(ValueError):
            self.store.add_image(self.photo)
        self.assertEqual(destination.read_bytes(), b'keep this existing file')
        self.assertFalse(self.store.path.exists())
        self.assertEqual(self.store.data['views'], [])
        self.assert_no_temporary_files()

    def test_images_directory_symlink_cannot_write_outside_map(self):
        outside = self.root / 'outside'
        outside.mkdir()
        self.folder.mkdir()
        (self.folder / 'images').symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.store.add_image(self.photo)
        self.assertEqual(list(outside.iterdir()), [])
        self.assertFalse(self.store.path.exists())
        self.assert_no_temporary_files()

    def test_archived_image_symlink_is_rejected_without_touching_target(self):
        images = self.folder / 'images'
        images.mkdir(parents=True)
        original = self.photo.read_bytes()
        digest = hashlib.sha256(original).hexdigest()
        destination = images / f'{digest}.png'
        destination.symlink_to(self.photo)
        with self.assertRaises(ValueError):
            self.store.add_image(self.photo)
        self.assertEqual(self.photo.read_bytes(), original)
        self.assertTrue(destination.is_symlink())
        self.assertFalse(self.store.path.exists())
        self.assert_no_temporary_files()

    def test_image_lookup_rejects_archive_replaced_by_external_symlink(self):
        self.store.add_image(self.photo)
        archive = self.store.image_path()
        archive.unlink()
        archive.symlink_to(self.other_photo)
        saved = self.store.path.read_bytes()
        with self.assertRaisesRegex(ValueError, 'outside'):
            self.store.image_path()
        with self.assertRaisesRegex(ValueError, 'outside'):
            self.reload().image_path()
        self.assertEqual(self.store.path.read_bytes(), saved)


if __name__ == '__main__':
    unittest.main()
