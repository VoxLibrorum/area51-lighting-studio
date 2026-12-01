"""Hardware-free checks for heartbeat waveforms and independent named regions."""
import copy
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import case_lights as lights
import scenes
from test_case_lights import FakeHID, NoHardwareTest, controller_for
from test_fire import compiled_groups
from test_scenes import design, selection


def region(name='Front loop', leds=None, **changes):
    value = {'name': name, 'leds': [0, 1, 2] if leds is None else leds,
             'effect': 'heartbeat', 'period_ms': 4000, 'brightness': 100,
             'source': 'fixed'}
    value.update(changes)
    return value


def direct_ids(packet):
    count = int.from_bytes(packet[6:8], 'big')
    return list(packet[8:8 + count])


class ZoneValidationTests(unittest.TestCase):
    def test_optional_zones_preserve_existing_design_shape(self):
        self.assertNotIn('zones', scenes.normalize_scene(design()))
        self.assertEqual(scenes.normalize_scene(design(zones=[])), scenes.normalize_scene(design()))

    def test_defaults_normalization_and_mutable_ownership(self):
        source = design(zones=[{'name': '  Front loop  ', 'leds': [5, 1]}])
        normalized = scenes.normalize_scene(source)
        self.assertEqual(normalized['zones'], [region(leds=[1, 5], effect='static')])
        normalized['zones'][0]['leds'].append(99)
        normalized['zones'][0]['name'] = 'Changed'
        self.assertEqual(source['zones'], [{'name': '  Front loop  ', 'leds': [5, 1]}])

    def test_zone_count_and_container_types(self):
        for zones in (None, {}, (), [None], [True], [region(str(i), [i]) for i in range(33)]):
            with self.subTest(zones=zones), self.assertRaises(ValueError):
                scenes.normalize_scene(design(zones=zones))
        accepted = [region(str(i), [i]) for i in range(32)]
        self.assertEqual(len(scenes.normalize_scene(design(zones=accepted))['zones']), 32)

    def test_named_regions_require_unique_nonempty_names_without_controls(self):
        for name in ('', '  ', 'x' * 81, 'a\nb', 'a\x00b', 'a\x7fb', None, 4):
            with self.subTest(name=name), self.assertRaises(ValueError):
                scenes.normalize_scene(design(zones=[region(name)]))
        for second in ('Front loop', ' FRONT LOOP ', 'front Loop'):
            with self.subTest(name=second), self.assertRaisesRegex(ValueError, 'unique name'):
                scenes.normalize_scene(design(zones=[region(), region(second, [9])]))
        self.assertEqual(scenes.normalize_scene(design(zones=[region('💜 Left strip')]))['zones'][0]['name'],
                         '💜 Left strip')

    def test_members_are_nonempty_unique_integer_lists_in_range(self):
        for leds in ([], (), {}, '1', None, [True], [0.0], ['0'], [-1], [101], [0, 0]):
            with self.subTest(leds=leds), self.assertRaises(ValueError):
                scenes.normalize_scene(design(zones=[{**region(), 'leds': leds}]))
        self.assertEqual(scenes.normalize_scene(design(zones=[region(leds=list(range(101)))]))
                         ['zones'][0]['leds'], list(range(101)))

    def test_overlapping_regions_rejected_before_any_packet_is_constructed(self):
        value = design(zones=[region(), region('Rear', [2, 3])])
        with patch.object(scenes, 'frame', side_effect=AssertionError('Must validate first')):
            with self.assertRaisesRegex(ValueError, 'overlap'):
                scenes.compile_scene(value)

    def test_region_controls_strictly_bounded(self):
        for field, invalid in (
                ('effect', ('pulse', None, [], 1)),
                ('period_ms', (1999, 20001, 4000.0, True, '4000', None)),
                ('brightness', (-1, 101, True, 30.0, None, '30')),
                ('source', ('CPU', 'shell', None, [], 4))):
            for value in invalid:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    scenes.normalize_scene(design(zones=[region(**{field: value})]))
        for source in ('fixed', 'cpu', 'gpu'):
            self.assertEqual(scenes.normalize_scene(design(zones=[region(source=source)]))
                             ['zones'][0]['source'], source)

    def test_styles_resolve_overrides_and_relative_brightness_without_aliases(self):
        value = design(brightness=55, effect='fire', period_ms=6000,
                       zones=[region(leds=[1, 9], brightness=50, source='cpu')])
        before = copy.deepcopy(value)
        styles = scenes.effective_styles(value)
        self.assertEqual(styles[0], {'effect': 'fire', 'period_ms': 6000,
                                     'brightness': 55, 'source': 'fixed'})
        self.assertEqual(styles[1], {'effect': 'heartbeat', 'period_ms': 4000,
                                     'brightness': 28, 'source': 'cpu'})
        styles[1]['brightness'] = 0
        self.assertEqual(styles[9]['brightness'], 28)
        self.assertEqual(value, before)


class HeartbeatTests(unittest.TestCase):
    def test_six_morph_steps_have_two_peaks_and_a_long_low_glow_pause(self):
        for period in (2000, 2001, 4000, 19999, 20000):
            steps = scenes.actions_for('#8000ff', 'heartbeat', period)
            self.assertEqual(len(steps), 6)
            self.assertEqual({mode for mode, _, _ in steps}, {2})
            self.assertEqual(sum(duration for _, duration, _ in steps), period)
            self.assertTrue(all(duration > 0 for _, duration, _ in steps))
            levels = [max(bytes.fromhex(color[1:])) for _, _, color in steps]
            peaks = [index for index, level in enumerate(levels)
                     if level > levels[(index - 1) % 6] and level > levels[(index + 1) % 6]]
            self.assertEqual(peaks, [0, 2])
            self.assertGreater(levels[0], levels[2])
            self.assertGreater(levels[2], levels[1])
            self.assertEqual(levels[3:], [20] * 3)
            self.assertGreaterEqual(sum(step[1] for step in steps[4:]), period * .55)

    def test_groups_share_phase_and_keep_color_hue(self):
        expected = scenes.actions_for('#8000ff', 'heartbeat', 4000)
        for phase in range(13):
            self.assertEqual(scenes.actions_for('#8000ff', 'heartbeat', 4000, phase), expected)
        groups = compiled_groups(scenes.compile_scene(design(effect='heartbeat')))
        self.assertEqual(len(groups), 5)
        self.assertEqual(len({tuple(group['steps']) for group in groups}), 1)
        self.assertEqual([len(group['steps']) for group in groups], [6] * 5)
        for color in ('#000000', '#4400bb', '#ffffff'):
            for _, _, target in scenes.actions_for(color, 'heartbeat', 4000):
                self.assertTrue(all(channel <= source for channel, source in
                                    zip(bytes.fromhex(target[1:]), bytes.fromhex(color[1:]))))


class MixedCompilerTests(unittest.TestCase):
    def test_animated_region_and_100_unique_static_colors_have_disjoint_coverage(self):
        colors = [f'#{index + 1:06x}' for index in range(101)]
        value = design(colors=colors, zones=[region(leds=[47])])
        packets = scenes.compile_scene(value)
        groups = compiled_groups(packets)
        self.assertEqual([group['zones'] for group in groups], [[47]])
        direct = {led: '#' + packet[3:6].hex() for _, packet in packets
                  if packet[2] == 0x27 for led in direct_ids(packet)}
        self.assertEqual(direct, {led: color for led, color in enumerate(colors) if led != 47})
        self.assertEqual(scenes.animation_group_count(value), 1)
        finish = next(index for index, (_, packet) in enumerate(packets)
                      if packet[2:5] == b'\x21\x00\x03')
        self.assertTrue(all(packet[2] in (0x27, 0x26) for _, packet in packets[finish + 1:]))
        self.assertTrue(all(packet[2] in (0x21, 0x23, 0x24) for _, packet in packets[:finish]))

    def test_chunking_groups_by_color_effect_and_period_but_not_brightness(self):
        value = design(zones=[region('A', list(range(26))),
                              region('B', [26], brightness=25, source='cpu'),
                              region('C', [27], period_ms=5000),
                              region('D', [28], effect='breathe')])
        self.assertEqual(scenes.animation_group_count(value), 4)
        groups = compiled_groups(scenes.compile_scene(value))
        self.assertEqual([group['zones'] for group in groups],
                         [list(range(25)), [25, 26], [27], [28]])
        self.assertEqual([len(group['steps']) for group in groups], [6, 6, 6, 2])

    def test_only_animation_counts_toward_13_selection_budget(self):
        colors = [f'#{index + 1:06x}' for index in range(101)]
        accepted = design(colors=colors, zones=[region(leds=list(range(13)))])
        self.assertEqual(scenes.animation_group_count(accepted), 13)
        self.assertEqual(len(compiled_groups(scenes.compile_scene(accepted))), 13)
        rejected = design(colors=colors, zones=[region(leds=list(range(14)))])
        self.assertEqual(scenes.animation_group_count(rejected), 14)
        with patch.object(scenes, 'frame', side_effect=AssertionError('Budget before packets')):
            with self.assertRaisesRegex(ValueError, 'too many'):
                scenes.compile_scene(rejected)

    def test_static_overrides_can_remove_global_animation_completely(self):
        colors = [f'#{index + 1:06x}' for index in range(101)]
        value = design(colors=colors, effect='heartbeat',
                       zones=[region(leds=list(range(101)), effect='static', brightness=50)])
        self.assertEqual(scenes.animation_group_count(value), 0)
        packets = scenes.compile_scene(value)
        self.assertEqual(selection(packets[1][1]), [100])
        self.assertEqual(len([packet for _, packet in packets if packet[2] == 0x27]), 100)
        self.assertTrue(all(packet[3] == 70 for _, packet in packets if packet[2] == 0x26))

    def test_dim_applies_every_led_once_and_keeps_black_and_zero_brightness_off(self):
        colors = ['#8000ff'] * 101
        colors[1] = '#000000'
        value = design(colors=colors, brightness=60,
                       zones=[region(leds=[0, 1, 2], brightness=50),
                              region('Off', [3], brightness=0)])
        packets = scenes.compile_scene(value)
        dims = {}
        for _, packet in packets:
            if packet[2] == 0x26:
                for led in selection(packet):
                    self.assertNotIn(led, dims)
                    dims[led] = packet[3]
        self.assertEqual([dims[led] for led in range(101)], [70, 100, 70, 100] + [40] * 97)

    def test_all_packets_bounded_volatile_and_source_metadata_has_no_device_effect(self):
        baseline = design(zones=[region(leds=list(range(30)))])
        expected = scenes.compile_scene(baseline)
        for source in ('cpu', 'gpu'):
            value = copy.deepcopy(baseline)
            value['zones'][0]['source'] = source
            self.assertEqual(scenes.compile_scene(value), expected)
        for _, packet in expected:
            self.assertEqual(len(packet), 34)
            self.assertEqual(packet[:2], b'\x00\x03')
            self.assertIn(packet[2], (0x21, 0x23, 0x24, 0x26, 0x27))
            if packet[2] in (0x23, 0x26):
                self.assertTrue(1 <= len(selection(packet)) <= 25)
            if packet[2] == 0x27:
                self.assertTrue(1 <= len(direct_ids(packet)) <= 25)

    def test_empty_zones_keep_legacy_packet_bytes_for_every_existing_effect(self):
        for effect in ('static', 'breathe', 'cycle', 'fire'):
            with self.subTest(effect=effect):
                self.assertEqual(scenes.compile_scene(design(effect=effect)),
                                 scenes.compile_scene(design(effect=effect, zones=[])))


class ZonedSceneCLIIntegrationTests(NoHardwareTest):
    def test_scene_identify_rejected_restore_and_successful_restore_preserve_zones(self):
        """Traverse both CLI layers and real operation logic using only fake HID."""
        colors = [f'#{index * 100 + 1:06x}' for index in range(101)]
        for led in (0, 1, 65):
            colors[led] = '#8000ff'
        value = scenes.normalize_scene(design(
            colors=colors, brightness=75, names={'0': 'Left top', '65': 'Power button'},
            zones=[region('CPU loop', [0, 1], brightness=70, source='cpu'),
                   region('GPU button', [65], period_ms=6000, brightness=45, source='gpu')]))
        transports = []
        worker_inputs = []
        reject = {'next_finish': False}

        def transform(reply):
            if reject['next_finish'] and reply[2:5] == b'\x21\x00\x03':
                reply[7] = 255
                reject['next_finish'] = False

        def make_controller(node, report, save):
            transport = FakeHID(transform=transform)
            transports.append(transport)
            return controller_for(transport, report, save)

        def fake_worker(command, **kwargs):
            self.assertEqual(command[1], '-B')
            self.assertIn('--worker', command)
            self.assertNotIn('--file', command)
            self.assertEqual(kwargs['timeout'], 30)
            worker_inputs.append(kwargs['input'])
            with patch.object(lights.sys, 'stdin', io.StringIO(kwargs['input'] or '')):
                try:
                    result = lights.main(command[3:])
                except Exception as error:
                    result = {'ok': False, 'error': str(error)}
            return subprocess.CompletedProcess(command, 0 if result['ok'] else 1,
                                               json.dumps(result), '')

        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            source = state / 'source-design.json'
            source.write_text(json.dumps(value))
            with patch.object(lights, 'STATE', state), \
                    patch.object(lights, 'identify', return_value=Path('/fake/aw-elc')), \
                    patch.object(lights, 'Controller', side_effect=make_controller), \
                    patch.object(lights.subprocess, 'run', side_effect=fake_worker):
                self.assertTrue(lights.main(['scene', '--file', str(source)])['ok'])
                applied = (state / 'last-applied.json').read_text()
                self.assertEqual(scenes.normalize_scene(json.loads(applied)), value)
                self.assertEqual(json.loads(worker_inputs[0]), value)
                self.assertTrue(lights.main(['identify-led', '--zone', '47'])['ok'])
                checkpoint = (state / 'before-identify.json').read_text()
                self.assertEqual(json.loads(checkpoint), value)
                self.assertEqual((state / 'last-applied.json').read_text(), applied)

                reject['next_finish'] = True
                failed = lights.main(['restore'])
                self.assertFalse(failed['ok'])
                self.assertIn('rejected', failed['error'])
                self.assertEqual((state / 'before-identify.json').read_text(), checkpoint)
                self.assertEqual((state / 'last-applied.json').read_text(), applied)
                self.assertNotIn(0x27, [packet[2] for packet in transports[-1].sent])
                self.assertNotIn(0x26, [packet[2] for packet in transports[-1].sent])

                self.assertTrue(lights.main(['restore'])['ok'])
                self.assertFalse((state / 'before-identify.json').exists())
                self.assertEqual(scenes.normalize_scene(json.loads(
                    (state / 'last-applied.json').read_text())), value)
                expected = [packet for _, packet in scenes.compile_scene(value)]
                self.assertEqual(transports[0].sent[2:], expected)
                self.assertEqual(transports[-1].sent[2:], expected)
                self.assertTrue(all(transport.closed for transport in transports))
                self.assertEqual(len(transports), 4)


if __name__ == '__main__':
    unittest.main()
