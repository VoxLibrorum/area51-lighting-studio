"""Hardware-free validation and packet-budget tests for saved lighting designs."""
import copy
import unittest
from unittest.mock import patch

import scenes


def design(**changes):
    value = {'version': 1, 'colors': ['#8000ff'] * 101,
             'brightness': 60, 'effect': 'static', 'period_ms': 4000}
    value.update(changes)
    return value


def selection(packet):
    count = int.from_bytes(packet[4:6], 'big')
    return list(packet[6:6 + count])


def decode_action(packet, index):
    offset = 3 + index * 8
    return (packet[offset], int.from_bytes(packet[offset + 1:offset + 3], 'big'),
            int.from_bytes(packet[offset + 3:offset + 5], 'big'),
            '#' + packet[offset + 5:offset + 8].hex())


class NormalizationTests(unittest.TestCase):
    def test_normalizes_case_defaults_and_owns_mutable_collections(self):
        original = {'version': 1, 'colors': ['#AB12EF'] * 101, 'names': {'0': 'Front top'}}
        value = scenes.normalize_scene(original)
        self.assertEqual(value['colors'], ['#ab12ef'] * 101)
        self.assertEqual((value['brightness'], value['effect'], value['period_ms']), (60, 'static', 4000))
        value['colors'][0] = '#000000'
        value['names']['0'] = 'Changed'
        self.assertEqual(original['colors'][0], '#AB12EF')
        self.assertEqual(original['names']['0'], 'Front top')

    def test_non_object_or_wrong_version_json_values_rejected(self):
        for value in (None, [], True, False, 1, 1.0, 'null', '{}', {},
                      design(version=True), design(version=1.0), design(version='1'), design(version=2)):
            with self.subTest(value_type=type(value), value=str(value)[:60]):
                with self.assertRaises(ValueError):
                    scenes.normalize_scene(value)

    def test_requires_exactly_101_list_colors(self):
        for colors in (None, '#8000ff', {}, tuple(['#8000ff'] * 101), [],
                       ['#8000ff'] * 100, ['#8000ff'] * 102):
            with self.subTest(type=type(colors), length=len(colors) if colors is not None else None):
                with self.assertRaises(ValueError):
                    scenes.normalize_scene(design(colors=colors))

    def test_every_color_requires_exact_hex_rgb_with_hash(self):
        for bad in ('8000ff', '#123', '#1234567', '#GG00ff', '#00ff00\n', ' #00ff00',
                    '#00ff00 ', '', None, 123456, True, ['#8000ff']):
            colors = ['#8000ff'] * 101
            colors[100] = bad
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                scenes.normalize_scene(design(colors=colors))

    def test_brightness_and_period_are_bounded_integers_not_bools(self):
        for field, bad_values in (
            ('brightness', (-1, 101, True, False, 60.0, '60', None)),
            ('period_ms', (1999, 20001, True, 4000.0, '4000', None)),
        ):
            for value in bad_values:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    scenes.normalize_scene(design(**{field: value}))
        for brightness in (0, 100):
            for period in (2000, 20000):
                value = scenes.normalize_scene(design(brightness=brightness, period_ms=period))
                self.assertEqual((value['brightness'], value['period_ms']), (brightness, period))

    def test_only_known_effects_accepted(self):
        for effect in ('pulse', 'rainbow', 'STATIC', '', None, 0, [], {}):
            with self.subTest(effect=effect), self.assertRaises(ValueError):
                scenes.normalize_scene(design(effect=effect))

    def test_names_reject_invalid_ids_controls_types_and_lengths(self):
        for names in ([], None, {'-1': 'x'}, {'101': 'x'}, {'01': 'x'}, {0: 'x'},
                      {'0': 1}, {'0': 'x' * 81}, {'0': 'a\nb'}, {'0': 'a\x00b'}):
            with self.subTest(names=names), self.assertRaises(ValueError):
                scenes.normalize_scene(design(names=names))
        names = {str(index): f'Light {index}' for index in range(101)}
        self.assertEqual(scenes.normalize_scene(design(names=names))['names'], names)

    def test_legacy_saved_solid_and_full_design_are_supported(self):
        legacy = scenes.from_saved({'color': '#AABBCC', 'brightness': 75})
        self.assertEqual(legacy['colors'], ['#aabbcc'] * 101)
        self.assertEqual(legacy['brightness'], 75)
        value = design(effect='breathe', names={'100': 'Interior'})
        self.assertEqual(scenes.from_saved(value), scenes.normalize_scene(value))

    def test_corrupt_saved_non_object_values_are_rejected(self):
        for value in (None, [], 'text', True, 1):
            with self.subTest(value=value), self.assertRaises(ValueError):
                scenes.from_saved(value)


class GroupBudgetTests(unittest.TestCase):
    def test_noncontiguous_leds_group_by_color_without_losing_identity(self):
        palette = ['#ff0000', '#00ff00', '#0000ff']
        colors = [palette[index % 3] for index in range(101)]
        groups = scenes.groups_for(colors)
        self.assertEqual(len(groups), 6)  # 34,34,33 each need two packets.
        visited = []
        for color, zones in groups:
            self.assertGreater(len(zones), 0)
            self.assertLessEqual(len(zones), 25)
            self.assertTrue(all(colors[index] == color for index in zones))
            visited.extend(zones)
        self.assertEqual(sorted(visited), list(range(101)))
        self.assertEqual(len(set(visited)), 101)

    def test_13_pairs_accept_but_14_reject_after_chunk_roundup(self):
        accepted_colors = ['#8000ff'] * 92 + [f'#{i:06x}' for i in range(9)]
        rejected_colors = ['#8000ff'] * 91 + [f'#{i:06x}' for i in range(10)]
        self.assertEqual(len(set(rejected_colors)), 11)  # Distinct-color count is insufficient.
        self.assertEqual(len(scenes.groups_for(accepted_colors)), 13)
        self.assertEqual(len(scenes.groups_for(rejected_colors)), 14)
        for effect in ('static', 'breathe', 'cycle'):
            with self.subTest(effect=effect):
                packets = scenes.native_program(design(colors=accepted_colors, effect=effect))
                self.assertEqual(sum(packet[2] == 0x23 for _, packet in packets), 13)
                with patch.object(scenes, 'frame', side_effect=AssertionError('Packets built before budget check')):
                    with self.assertRaisesRegex(ValueError, 'too many'):
                        scenes.native_program(design(colors=rejected_colors, effect=effect))

    def test_native_rejects_101_unique_colors_without_partial_program(self):
        colors = [f'#{index:06x}' for index in range(101)]
        with patch.object(scenes, 'frame', side_effect=AssertionError('Must reject before building packets')):
            with self.assertRaises(ValueError):
                scenes.native_program(design(colors=colors))


class PacketTests(unittest.TestCase):
    def test_static_packets_preserve_each_led_color(self):
        colors = ['#112233' if index % 2 else '#AABBCC' for index in range(101)]
        reconstructed = {}
        packets = scenes.native_program(design(colors=colors))
        for index, (_, packet) in enumerate(packets):
            if packet[2] == 0x23:
                self.assertEqual(packet[3], 1)
                action = packets[index + 1][1]
                self.assertEqual(action[2], 0x24)
                mode, duration, tempo, color = decode_action(action, 0)
                self.assertEqual((mode, duration, tempo), (0, 2000, 250))
                for zone in selection(packet):
                    self.assertNotIn(zone, reconstructed)
                    reconstructed[zone] = color
        self.assertEqual([reconstructed[i] for i in range(101)], [c.lower() for c in colors])

    def test_every_effect_has_only_volatile_commands_and_exact_zone_coverage(self):
        for effect in ('static', 'breathe', 'cycle'):
            with self.subTest(effect=effect):
                original = design(effect=effect)
                before = copy.deepcopy(original)
                packets = scenes.native_program(original)
                self.assertEqual(original, before)
                self.assertEqual({packet[2] for _, packet in packets}, {0x21, 0x23, 0x24, 0x26})
                self.assertTrue(all(len(packet) == 34 and packet[:2] == b'\x00\x03' for _, packet in packets))
                animations = [packet for _, packet in packets if packet[2] == 0x21]
                self.assertEqual([packet[3:7] for packet in animations],
                                 [b'\x00\x01\xff\xff', b'\x00\x03\xff\xff'])
                for command in (0x23, 0x26):
                    visited = []
                    for _, packet in packets:
                        if packet[2] == command:
                            ids = selection(packet)
                            self.assertLessEqual(len(ids), 25)
                            visited.extend(ids)
                    self.assertEqual(sorted(visited), list(range(101)))
                finish = next(i for i, (_, packet) in enumerate(packets)
                              if packet[2:5] == b'\x21\x00\x03')
                self.assertTrue(all(packet[2] == 0x26 for _, packet in packets[finish + 1:]))
                self.assertNotIn(0x26, [packet[2] for _, packet in packets[:finish]])

    def test_breathe_has_two_morph_steps_in_each_selection(self):
        for period in (2000, 4000, 20000):
            packets = scenes.native_program(design(effect='breathe', period_ms=period))
            actions = [packet for _, packet in packets if packet[2] == 0x24]
            self.assertEqual(len(actions), 5)
            for packet in actions:
                steps = [decode_action(packet, index) for index in (0, 1)]
                self.assertEqual([s[0] for s in steps], [2, 2])
                self.assertEqual([s[1] for s in steps], [period // 2] * 2)
                # Morph pacing follows the reviewed 2000 ms / tempo100 ratio.
                self.assertEqual([s[2] for s in steps], [min(250, period // 40)] * 2)
                self.assertEqual([s[3] for s in steps], ['#8000ff', '#000000'])
                self.assertEqual(packet[19:], bytes(15))

    def test_cycle_chains_six_morph_steps_before_next_selection(self):
        for period in (2000, 6000, 20000):
            packets = scenes.native_program(design(effect='cycle', period_ms=period))
            selections = [i for i, (_, packet) in enumerate(packets) if packet[2] == 0x23]
            self.assertEqual(len(selections), 5)
            for start in selections:
                action_packets = [packet for _, packet in packets[start + 1:start + 3]]
                self.assertEqual([packet[2] for packet in action_packets], [0x24, 0x24])
                steps = [decode_action(packet, index) for packet in action_packets for index in range(3)]
                self.assertTrue(all(mode == 2 and duration == period // 6
                                    and tempo == max(15, min(250, (period // 6) // 20))
                                    for mode, duration, tempo, color in steps))
                self.assertEqual(len({step[3] for step in steps}), 6)
                self.assertEqual(steps[0][3], '#8000ff')
                self.assertLess(period - sum(step[1] for step in steps), 6)
                self.assertTrue(all(packet[27:] == bytes(7) for packet in action_packets))
                self.assertIn(packets[start + 3][1][2], (0x23, 0x21))

    def test_brightness_boundaries_apply_to_every_dim_chunk(self):
        for brightness in (0, 1, 60, 100):
            packets = scenes.native_program(design(brightness=brightness))
            dim = [packet for _, packet in packets if packet[2] == 0x26]
            self.assertEqual(len(dim), 5)
            self.assertTrue(all(packet[3] == 100 - brightness for packet in dim))

    def test_action_packet_enforces_three_step_capacity(self):
        for count in (0, 4):
            with self.subTest(count=count), self.assertRaises(ValueError):
                scenes.action_packet([(2, 2000, '#ff0000')] * count)
        packet = scenes.action_packet([(2, 2000, '#ff0000')] * 3)
        self.assertEqual(len(packet), 34)
        self.assertEqual(decode_action(packet, 2), (2, 2000, 100, '#ff0000'))


class StaticProgramTests(unittest.TestCase):
    def test_101_unique_colors_are_assigned_exactly_by_anchor_and_direct(self):
        colors = [f'#{index * 1000 + 1:06x}' for index in range(101)]
        packets = scenes.static_program(design(colors=colors))
        self.assertEqual(len(packets), 109)  # Four anchor + 100 direct + five dim.
        self.assertEqual([packet[2] for _, packet in packets[:4]], [0x21, 0x23, 0x24, 0x21])
        self.assertEqual(selection(packets[1][1]), [100])
        self.assertEqual(decode_action(packets[2][1], 0), (0, 2000, 250, colors[100]))
        assigned = {100: colors[100]}
        for _, packet in packets:
            if packet[2] != 0x27:
                continue
            count = int.from_bytes(packet[6:8], 'big')
            self.assertGreater(count, 0)
            self.assertLessEqual(count, 25)
            color = '#' + packet[3:6].hex()
            for zone in packet[8:8 + count]:
                self.assertNotIn(zone, assigned)
                assigned[zone] = color
        self.assertEqual([assigned[i] for i in range(101)], colors)

    def test_same_color_direct_groups_split_at_25_without_anchor_overlap(self):
        packets = scenes.static_program(design())
        direct = [packet for _, packet in packets if packet[2] == 0x27]
        self.assertEqual(len(direct), 4)
        self.assertEqual([int.from_bytes(p[6:8], 'big') for p in direct], [25] * 4)
        self.assertEqual([zone for packet in direct for zone in packet[8:33]], list(range(100)))
        self.assertTrue(all(packet[33] == 0 for packet in direct))

    def test_finish_precedes_every_direct_and_dim_and_only_volatile_commands_exist(self):
        packets = scenes.static_program(design(brightness=27))
        self.assertTrue(all(len(packet) == 34 and packet[:2] == b'\x00\x03' for _, packet in packets))
        self.assertEqual({packet[2] for _, packet in packets}, {0x21, 0x23, 0x24, 0x27, 0x26})
        animations = [packet for _, packet in packets if packet[2] == 0x21]
        self.assertEqual([p[3:7] for p in animations], [b'\x00\x01\xff\xff', b'\x00\x03\xff\xff'])
        finish = next(i for i, (_, p) in enumerate(packets) if p[2:5] == b'\x21\x00\x03')
        self.assertEqual(finish, 3)
        self.assertTrue(all(p[2] in (0x27, 0x26) for _, p in packets[finish + 1:]))
        dim = [p for _, p in packets if p[2] == 0x26]
        self.assertEqual([zone for p in dim for zone in selection(p)], list(range(101)))
        self.assertTrue(all(p[3] == 73 for p in dim))

    def test_static_rejects_effects_and_compile_keeps_native_effect_limit(self):
        unique = [f'#{i:06x}' for i in range(101)]
        self.assertTrue(any(p[2] == 0x27 for _, p in scenes.compile_scene(design(colors=unique))))
        for effect in ('breathe', 'cycle'):
            with self.subTest(effect=effect):
                with self.assertRaises(ValueError):
                    scenes.static_program(design(effect=effect))
                with self.assertRaisesRegex(ValueError, 'too many'):
                    scenes.compile_scene(design(colors=unique, effect=effect))
                packets = scenes.compile_scene(design(effect=effect))
                self.assertNotIn(0x27, [p[2] for _, p in packets])

    def test_black_leds_receive_explicit_full_dimming_without_losing_any_zone(self):
        colors = ['#000000' if i % 3 else '#8000ff' for i in range(101)]
        for effect in ('static', 'breathe', 'cycle'):
            with self.subTest(effect=effect):
                packets = scenes.compile_scene(design(colors=colors, brightness=60, effect=effect))
                levels = {}
                for _, packet in packets:
                    if packet[2] != 0x26:
                        continue
                    ids = selection(packet)
                    self.assertLessEqual(len(ids), 25)
                    for zone in ids:
                        self.assertNotIn(zone, levels)
                        levels[zone] = packet[3]
                self.assertEqual(sorted(levels), list(range(101)))
                self.assertEqual([levels[i] for i in range(101)],
                                 [100 if c == '#000000' else 40 for c in colors])


if __name__ == '__main__':
    unittest.main()
