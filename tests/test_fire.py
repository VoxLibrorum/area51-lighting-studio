"""Hardware-free Fire effect checks: timing, phases, budgets and packet scope."""
import colorsys
import unittest
from unittest.mock import patch

import scenes
import themes
from test_scenes import design, decode_action, selection


def compiled_groups(packets):
    groups = []
    current = None
    for _, packet in packets:
        if packet[2] == 0x23:
            current = {'zones': selection(packet), 'packets': [], 'steps': []}
            groups.append(current)
        elif packet[2] == 0x24:
            if current is None:
                raise AssertionError('Action without a preceding selection')
            current['packets'].append(packet)
            # Each action has positive duration, so zero padding is unambiguous.
            for index in range(3):
                step = decode_action(packet, index)
                if step[1] == 0:
                    break
                current['steps'].append(step)
    return groups


class FireTests(unittest.TestCase):
    def test_seven_positive_uneven_steps_sum_exactly_to_period(self):
        for period in (2000, 2001, 4000, 6000, 14000, 19999, 20000):
            for phase in range(7):
                with self.subTest(period=period, phase=phase):
                    steps = scenes.actions_for('#ff6900', 'fire', period, phase)
                    self.assertEqual(len(steps), 7)
                    self.assertEqual({mode for mode, _, _ in steps}, {2})
                    durations = [duration for _, duration, _ in steps]
                    self.assertTrue(all(0 < duration <= 65535 for duration in durations))
                    self.assertEqual(sum(durations), period)
                    self.assertGreater(len(set(durations)), 1)

    def test_phase_offsets_rotate_the_flicker_instead_of_synchronizing_groups(self):
        first = scenes.actions_for('#8000ff', 'fire', 14000, 0)
        for phase in range(7):
            with self.subTest(phase=phase):
                expected = first[phase:] + first[:phase]
                self.assertEqual(scenes.actions_for('#8000ff', 'fire', 14000, phase), expected)
        self.assertEqual(scenes.actions_for('#8000ff', 'fire', 14000, 7), first)
        groups = compiled_groups(scenes.compile_scene(design(effect='fire')))
        self.assertEqual(len(groups), 5)
        self.assertEqual(len({group['steps'][0][3] for group in groups}), 5)

    def test_custom_hue_is_retained_and_intensity_stays_within_base_color(self):
        for base in ('#ff6900', '#8000ff', '#0044cc', '#bbbbbb', '#000000'):
            source_rgb = [value / 255 for value in bytes.fromhex(base[1:])]
            source_hue, source_saturation, source_value = colorsys.rgb_to_hsv(*source_rgb)
            steps = scenes.actions_for(base, 'fire', 4000)
            for _, _, color in steps:
                rgb = [value / 255 for value in bytes.fromhex(color[1:])]
                hue, saturation, value = colorsys.rgb_to_hsv(*rgb)
                self.assertLessEqual(value, source_value + 1 / 255)
                if source_saturation > 0.1:
                    distance = min(abs(hue - source_hue), 1 - abs(hue - source_hue))
                    self.assertLess(distance, 0.04)
                else:
                    self.assertEqual(saturation, 0)
            if source_value:
                self.assertGreater(len({color for _, _, color in steps}), 3)
            else:
                self.assertEqual({color for _, _, color in steps}, {'#000000'})

    def test_starter_fire_themes_have_exactly_seven_pairs_and_49_morph_actions(self):
        fire_themes = [(name, value) for name, value, _ in themes.starter_themes() if value['effect'] == 'fire']
        self.assertEqual({name for name, _ in fire_themes}, {'Living Fire', 'Purple Embers'})
        for name, value in fire_themes:
            with self.subTest(name=name):
                groups = compiled_groups(scenes.compile_scene(value))
                self.assertEqual(len(groups), 7)
                self.assertEqual([len(group['zones']) for group in groups], [16] * 6 + [5])
                self.assertEqual(sum(len(group['steps']) for group in groups), 49)
                self.assertEqual(sorted(zone for group in groups for zone in group['zones']), list(range(101)))
                for group in groups:
                    self.assertEqual(len(group['packets']), 3)  # Three, three, one actions.
                    self.assertEqual(len(group['steps']), 7)
                    self.assertEqual(sum(step[1] for step in group['steps']), value['period_ms'])
                    self.assertEqual(group['packets'][-1][11:], bytes(23))

    def test_only_live_animation_commands_with_bounded_transport_and_valid_morph_tempo(self):
        packets = scenes.compile_scene(design(effect='fire', period_ms=2000))
        self.assertEqual({packet[2] for _, packet in packets}, {0x21, 0x23, 0x24, 0x26})
        self.assertTrue(all(len(packet) == 34 and packet[:2] == b'\x00\x03' for _, packet in packets))
        animations = [packet for _, packet in packets if packet[2] == 0x21]
        self.assertEqual([packet[3:7] for packet in animations],
                         [b'\x00\x01\xff\xff', b'\x00\x03\xff\xff'])
        for group in compiled_groups(packets):
            self.assertLessEqual(len(group['zones']), 25)
            for mode, duration, tempo, _ in group['steps']:
                self.assertEqual(mode, 2)
                self.assertEqual(tempo, max(15, min(250, duration // 20)))
        finish = next(i for i, (_, packet) in enumerate(packets) if packet[2:5] == b'\x21\x00\x03')
        self.assertTrue(all(packet[2] == 0x26 for _, packet in packets[finish + 1:]))

    def test_fire_obeys_chunk_rounded_13_pair_budget(self):
        accepted = ['#8000ff'] * 92 + [f'#{i + 1:06x}' for i in range(9)]
        rejected = ['#8000ff'] * 91 + [f'#{i + 1:06x}' for i in range(10)]
        packets = scenes.compile_scene(design(colors=accepted, effect='fire'))
        self.assertEqual(len(compiled_groups(packets)), 13)
        with patch.object(scenes, 'frame', side_effect=AssertionError('Must reject before packets')):
            with self.assertRaisesRegex(ValueError, 'too many'):
                scenes.compile_scene(design(colors=rejected, effect='fire'))

    def test_fire_speed_bounds_are_validated_before_compilation(self):
        for period in (1999, 20001, 0, -1, True, 4000.0, '4000', None):
            with self.subTest(period=period), self.assertRaises(ValueError):
                scenes.compile_scene(design(effect='fire', period_ms=period))
        for period in (2000, 20000):
            groups = compiled_groups(scenes.compile_scene(design(effect='fire', period_ms=period)))
            self.assertTrue(all(sum(step[1] for step in group['steps']) == period for group in groups))


if __name__ == '__main__':
    unittest.main()
