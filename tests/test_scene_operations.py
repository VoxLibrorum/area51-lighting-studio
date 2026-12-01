"""Saved-scene and identification integration tests using a fake HID transport."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import case_lights as lights
import scenes
from test_case_lights import FakeHID, NoHardwareTest, controller_for
from test_scenes import design


class SceneOperationTests(NoHardwareTest):
    def setUp(self):
        super().setUp()
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.state = Path(self.directory.name)
        patch.object(lights, 'STATE', self.state).start()

    def operate(self, action, *, transport=None, scene=None, zone=None):
        transport = transport if transport is not None else FakeHID()
        def make(node, report, save):
            return controller_for(transport, report, save)
        with patch.object(lights, 'identify', return_value=Path('/fake/aw-elc')):
            with patch.object(lights, 'Controller', side_effect=make):
                result = lights.operation(action, '8000ff', 60, scene=scene, zone=zone)
        return result, transport

    def write_prior(self):
        prior = scenes.normalize_scene(design(
            colors=['#123456' if i % 2 else '#abcdef' for i in range(101)],
            brightness=37, effect='breathe', period_ms=6000, names={'0': 'Top', '100': 'Interior'}))
        path = self.state / 'last-applied.json'
        path.write_text(json.dumps(prior))
        return prior, path.read_text()

    def test_identify_preserves_original_design_across_multiple_previews(self):
        prior, original = self.write_prior()
        checkpoint = self.state / 'before-identify.json'
        for zone in (0, 100):
            result, transport = self.operate('identify-led', zone=zone)
            self.assertEqual(result['identified_zone'], zone)
            self.assertTrue(result['ok'])
            self.assertEqual(json.loads(checkpoint.read_text()), prior)
            self.assertEqual((self.state / 'last-applied.json').read_text(), original)
            receipt = json.loads(Path(result['receipt']).read_text())
            self.assertEqual(receipt['colors'][zone], '#ffffff')
            self.assertEqual([c for i, c in enumerate(receipt['colors']) if i != zone], ['#000000'] * 100)
            self.assertEqual(receipt['effect'], 'static')
            dim_levels = {}
            for packet in transport.sent:
                if packet[2] == 0x26:
                    count = int.from_bytes(packet[4:6], 'big')
                    self.assertLessEqual(count, 25)
                    for selected in packet[6:6 + count]:
                        self.assertNotIn(selected, dim_levels)
                        dim_levels[selected] = packet[3]
            self.assertEqual(sorted(dim_levels), list(range(101)))
            self.assertEqual(dim_levels[zone], 40)
            self.assertTrue(all(dim == 100 for i, dim in dim_levels.items() if i != zone))
            self.assertTrue(transport.closed)

    def test_restore_reapplies_complete_original_scene_and_removes_checkpoint_only_after_success(self):
        prior, original = self.write_prior()
        self.operate('identify-led', zone=42)
        result, transport = self.operate('restore')
        self.assertTrue(result['ok'])
        self.assertFalse((self.state / 'before-identify.json').exists())
        saved = json.loads((self.state / 'last-applied.json').read_text())
        self.assertEqual(scenes.normalize_scene(saved), prior)
        self.assertEqual(saved['names'], {'0': 'Top', '100': 'Interior'})
        self.assertEqual(saved['period_ms'], 6000)
        self.assertNotIn(0x27, [packet[2] for packet in transport.sent])

    def test_failed_restore_keeps_checkpoint_and_previous_saved_design(self):
        prior, original = self.write_prior()
        self.operate('identify-led', zone=15)
        checkpoint = self.state / 'before-identify.json'
        snapshot = checkpoint.read_text()
        def reject_finish(reply):
            if reply[2:5] == b'\x21\x00\x03':
                reply[7] = 255
        transport = FakeHID(transform=reject_finish)
        with self.assertRaisesRegex(RuntimeError, 'rejected'):
            self.operate('restore', transport=transport)
        self.assertEqual(checkpoint.read_text(), snapshot)
        self.assertEqual((self.state / 'last-applied.json').read_text(), original)
        self.assertNotIn(0x26, [packet[2] for packet in transport.sent])
        self.assertTrue(transport.closed)

    def test_missing_or_invalid_restore_stops_before_hardware(self):
        with self.assertRaisesRegex(ValueError, 'no identification'):
            lights.operation('restore', '8000ff', 60)
        checkpoint = self.state / 'before-identify.json'
        for text in ('null', '[]', '{bad json', '{"version":1}'):
            checkpoint.write_text(text)
            with self.subTest(text=text), self.assertRaises(ValueError):
                lights.operation('restore', '8000ff', 60)
            self.assertEqual(checkpoint.read_text(), text)

    def test_invalid_identification_numbers_stop_before_checkpoint_or_hardware(self):
        for zone in (-1, 101, True, False, 1.0, '1', None):
            with self.subTest(zone=zone), self.assertRaises(ValueError):
                lights.operation('identify-led', '8000ff', 60, zone=zone)
        self.assertFalse((self.state / 'before-identify.json').exists())

    def test_full_unique_static_scene_saves_exact_colors_and_clears_old_preview(self):
        prior, original = self.write_prior()
        self.operate('identify-led', zone=3)
        value = scenes.normalize_scene(design(colors=[f'#{i * 1000 + 1:06x}' for i in range(101)],
                                               names={'100': 'Anchor'}, brightness=48))
        result, transport = self.operate('scene', scene=value)
        self.assertTrue(result['ok'])
        self.assertEqual(sum(packet[2] == 0x27 for packet in transport.sent), 100)
        self.assertEqual(scenes.normalize_scene(json.loads((self.state / 'last-applied.json').read_text())), value)
        self.assertFalse((self.state / 'before-identify.json').exists())

    def test_rejected_anchor_sends_no_direct_or_dim_and_preserves_last_scene(self):
        prior, original = self.write_prior()
        def reject_finish(reply):
            if reply[2:5] == b'\x21\x00\x03':
                reply[7] = 255
        transport = FakeHID(transform=reject_finish)
        with self.assertRaises(RuntimeError):
            self.operate('scene', scene=design(), transport=transport)
        commands = [packet[2] for packet in transport.sent]
        self.assertNotIn(0x27, commands)
        self.assertNotIn(0x26, commands)
        self.assertEqual((self.state / 'last-applied.json').read_text(), original)
        receipt = json.loads(next(self.state.glob('operation-*.json')).read_text())
        self.assertEqual(receipt['result'], 'stopped')

    def test_bad_static_scene_and_overbudget_effect_stop_before_hardware(self):
        values = [design(colors=['#8000ff'] * 100),
                  design(colors=[f'#{i:06x}' for i in range(101)], effect='cycle')]
        for value in values:
            with self.subTest(effect=value['effect']), self.assertRaises(ValueError):
                lights.operation('scene', '8000ff', 60, scene=value)
        self.assertFalse((self.state / 'last-applied.json').exists())


class SceneCLITests(NoHardwareTest):
    def test_invalid_json_missing_file_and_oversized_design_never_start_worker(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'design.json'
            with patch.object(lights.subprocess, 'run', side_effect=AssertionError('Worker forbidden')):
                with self.assertRaises(ValueError):
                    lights.main(['scene'])
                for text in ('{bad json', 'null', '[]', '{"version":1}', ' ' * 65537):
                    path.write_text(text)
                    with self.subTest(text=text[:30]), self.assertRaises(ValueError):
                        lights.main(['scene', '--file', str(path)])

    def test_plan_scene_never_starts_worker_and_supports_101_distinct_static_colors(self):
        value = design(colors=[f'#{i:06x}' for i in range(101)])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'design.json'
            path.write_text(json.dumps(value))
            with patch.object(lights.subprocess, 'run', side_effect=AssertionError('Worker forbidden')):
                result = lights.main(['plan-scene', '--file', str(path)])
        self.assertTrue(result['ok'])
        self.assertEqual(sum(bytes.fromhex(p['hex'])[2] == 0x27 for p in result['packets']), 100)

    def test_scene_passes_validated_snapshot_to_worker_stdin_not_filename(self):
        value = design(colors=['#AABBCC'] * 101, names={'3': 'Side'})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'design.json'
            path.write_text(json.dumps(value))
            success = subprocess.CompletedProcess([], 0, '{"ok":true}', '')
            with patch.object(lights.subprocess, 'run', return_value=success) as run:
                self.assertTrue(lights.main(['scene', '--file', str(path)])['ok'])
        command = run.call_args.args[0]
        self.assertNotIn('--file', command)
        self.assertNotIn(str(path), command)
        self.assertEqual(json.loads(run.call_args.kwargs['input']), scenes.normalize_scene(value))
        self.assertEqual(run.call_args.kwargs['timeout'], 30)


if __name__ == '__main__':
    unittest.main()
