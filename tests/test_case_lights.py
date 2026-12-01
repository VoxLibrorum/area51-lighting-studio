"""Protocol and failure-path tests. Never open or load a hardware interface."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import case_lights as lights

CONTROLLER_CLASS = lights.Controller


class FakeHID:
    """Return controller-shaped packets while recording every attempted write."""

    def __init__(self, *, write_count=34, read_count=34, transform=None):
        self.write_count = write_count
        self.read_count = read_count
        self.transform = transform
        self.sent = []
        self.reads = 0
        self.closed = False

    def hid_send_feature_report(self, handle, buffer, size):
        assert size == 34
        self.sent.append(bytes(buffer))
        return self.write_count

    def hid_get_feature_report(self, handle, buffer, size):
        assert size == 34
        self.reads += 1
        reply = bytearray(self.sent[-1])
        reply[1] = 0x83
        if reply[2:4] == bytes([0x20, 2]):
            reply[4:7] = bytes([8, 0x12, 101])
        elif reply[2:4] == bytes([0x20, 0]):
            reply[4:7] = bytes([2, 1, 13])
        elif reply[2:5] == bytes([0x21, 0, 3]):
            reply[7] = 0
        if self.transform:
            self.transform(reply)
        for index, value in enumerate(reply):
            buffer[index] = value
        return self.read_count

    def hid_close(self, handle):
        self.closed = True

    def hid_exit(self):
        return 0


def controller_for(transport, report=None, save=None):
    # Bypass __init__ so CDLL/hid_open_path cannot be reached.
    controller = CONTROLLER_CLASS.__new__(CONTROLLER_CLASS)
    controller.handle = 1
    controller.lib = transport
    controller.report = report if report is not None else {'commands': []}
    controller.save = save if save is not None else Mock()
    return controller


class NoHardwareTest(unittest.TestCase):
    def setUp(self):
        # Fail closed if a test accidentally reaches device discovery or loading.
        self.addCleanup(patch.stopall)
        patch.object(lights, 'identify', side_effect=AssertionError('Hardware discovery forbidden')).start()
        patch.object(lights.C, 'CDLL', side_effect=AssertionError('Native HID loading forbidden')).start()
        self.sleep = patch.object(lights.time, 'sleep').start()


class ProgramTests(NoHardwareTest):
    def test_all_zones_once_in_five_interleaved_pairs(self):
        packets = lights.program('#8000ff', 60)
        self.assertEqual(len(packets), 17)
        selections, dimmed = [], []
        counts = []
        for index, (name, packet) in enumerate(packets):
            self.assertEqual(len(packet), 34)
            self.assertEqual(packet[:2], b'\x00\x03')
            if packet[2] == 0x23:
                count = int.from_bytes(packet[4:6], 'big')
                counts.append(count)
                self.assertLessEqual(count, 25)
                self.assertEqual(packet[3], 1)
                selections.extend(packet[6:6 + count])
                action = packets[index + 1][1]
                self.assertEqual(action[2:11], bytes([0x24, 0, 7, 208, 0, 250, 128, 0, 255]))
            elif packet[2] == 0x26:
                self.assertEqual(packet[3], 40)
                count = int.from_bytes(packet[4:6], 'big')
                self.assertLessEqual(count, 25)
                dimmed.extend(packet[6:6 + count])
        self.assertEqual(counts, [25, 25, 25, 25, 1])
        self.assertEqual(selections, list(range(101)))
        self.assertEqual(dimmed, list(range(101)))

    def test_only_live_animation_commands_no_persistent_or_power_operations(self):
        packets = lights.program('a1b2c3', 1)
        self.assertEqual({packet[2] for _, packet in packets}, {0x21, 0x23, 0x24, 0x26})
        animations = [packet for _, packet in packets if packet[2] == 0x21]
        self.assertEqual([packet[3:7] for packet in animations],
                         [b'\x00\x01\xff\xff', b'\x00\x03\xff\xff'])
        finish = next(i for i, (_, packet) in enumerate(packets)
                      if packet[2:5] == b'\x21\x00\x03')
        self.assertTrue(all(packet[2] == 0x26 for _, packet in packets[finish + 1:]))

    def test_invalid_inputs_rejected_before_io(self):
        for color in ('', '#123', '1234567', 'gg0000', '00ff00\n', ' 00ff00', '##00ff00'):
            with self.subTest(color=color), self.assertRaises(ValueError):
                lights.program(color, 60)
        for brightness in (-1, 101, True, False, 1.5, '60', None):
            with self.subTest(brightness=brightness), self.assertRaises(ValueError):
                lights.program('8000ff', brightness)
        with self.assertRaises(ValueError):
            lights.frame([0] * 35)

    def test_brightness_endpoints(self):
        for brightness, dim in ((0, 100), (100, 0)):
            self.assertTrue(all(packet[3] == dim for _, packet in lights.program('ffffff', brightness)
                                if packet[2] == 0x26))


class TransportTests(NoHardwareTest):
    def test_failed_finish_prevents_every_dim_packet(self):
        def reject_finish(reply):
            if reply[2:5] == b'\x21\x00\x03':
                reply[7] = 0xff
        transport = FakeHID(transform=reject_finish)
        controller = controller_for(transport)
        with self.assertRaisesRegex(RuntimeError, 'rejected'):
            lights.run_program(controller.exchange, lights.program('8000ff', 60))
        self.assertEqual(len(transport.sent), 12)
        self.assertNotIn(0x26, [packet[2] for packet in transport.sent])
        self.assertNotEqual(controller.report['commands'][-1]['state'], 'reply-validated')

    def test_short_or_negative_write_does_not_read_or_continue(self):
        for count in (-1, 0, 33, 35):
            with self.subTest(count=count):
                transport = FakeHID(write_count=count)
                controller = controller_for(transport)
                with self.assertRaisesRegex(RuntimeError, 'write'):
                    lights.run_program(controller.exchange, lights.program('8000ff', 60))
                self.assertEqual(len(transport.sent), 1)
                self.assertEqual(transport.reads, 0)
                self.assertEqual(controller.report['commands'][0]['write_result'], count)

    def test_short_or_negative_read_does_not_claim_validated(self):
        for count in (-1, 0, 33, 35):
            with self.subTest(count=count):
                transport = FakeHID(read_count=count)
                controller = controller_for(transport)
                with self.assertRaises(RuntimeError):
                    lights.run_program(controller.exchange, lights.program('8000ff', 60))
                self.assertEqual(len(transport.sent), 1)
                row = controller.report['commands'][0]
                self.assertEqual(row['read_result'], count)
                self.assertNotEqual(row['state'], 'reply-validated')
                self.assertIn('response_hex', row)

    def test_wrong_header_query_animation_slot_and_brightness_replies_rejected(self):
        cases = [
            ([0, 3, 0x20, 2], 0, 1),
            ([0, 3, 0x20, 2], 1, 0x84),
            ([0, 3, 0x20, 2], 2, 0x21),
            ([0, 3, 0x20, 2], 3, 0),
            ([0, 3, 0x21, 0, 1, 255, 255], 4, 2),
            ([0, 3, 0x21, 0, 1, 255, 255], 5, 0),
            ([0, 3, 0x26, 40, 0, 1, 0], 3, 41),
        ]
        for request, index, replacement in cases:
            with self.subTest(request=request, index=index):
                transport = FakeHID(transform=lambda r: r.__setitem__(index, replacement))
                controller = controller_for(transport)
                with self.assertRaises(RuntimeError):
                    controller.exchange('test', lights.frame(request))
                self.assertNotEqual(controller.report['commands'][0]['state'], 'reply-validated')

    def test_successful_program_uses_long_finish_delay_only(self):
        transport = FakeHID()
        controller = controller_for(transport)
        lights.run_program(controller.exchange, lights.program('8000ff', 60))
        self.assertEqual(len(transport.sent), 17)
        delays = [call.args[0] for call in self.sleep.call_args_list]
        self.assertEqual(delays.count(1.1), 1)
        self.assertEqual(delays.count(0.1), 16)
        self.assertTrue(all(row['state'] == 'reply-validated' for row in controller.report['commands']))


class OperationTests(NoHardwareTest):
    def operate(self, transport, action='apply', color='8000ff', brightness=60):
        def make(node, report, save):
            return controller_for(transport, report, save)
        with patch.object(lights, 'identify', return_value=Path('/fake/aw-elc')):
            with patch.object(lights, 'Controller', side_effect=make):
                return lights.operation(action, color, brightness)

    def test_preflight_mismatch_never_sends_mutation_or_success_receipt(self):
        def wrong_identity(reply):
            if reply[2:4] == b'\x20\x02':
                reply[6] = 70
        transport = FakeHID(transform=wrong_identity)
        with tempfile.TemporaryDirectory() as directory, patch.object(lights, 'STATE', Path(directory)):
            with self.assertRaisesRegex(RuntimeError, 'configuration'):
                self.operate(transport)
            self.assertTrue(all(packet[2] == 0x20 for packet in transport.sent))
            self.assertFalse((Path(directory) / 'last-applied.json').exists())
            receipts = list(Path(directory).glob('operation-*.json'))
            self.assertEqual(len(receipts), 1)
            self.assertEqual(json.loads(receipts[0].read_text())['result'], 'stopped')
            self.assertTrue(transport.closed)

    def test_failed_apply_preserves_previous_last_applied_state(self):
        def reject_finish(reply):
            if reply[2:5] == b'\x21\x00\x03':
                reply[7] = 255
        transport = FakeHID(transform=reject_finish)
        with tempfile.TemporaryDirectory() as directory, patch.object(lights, 'STATE', Path(directory)):
            previous = Path(directory) / 'last-applied.json'
            previous.write_text('{"color":"#123456"}\n')
            with self.assertRaises(RuntimeError):
                self.operate(transport)
            self.assertEqual(previous.read_text(), '{"color":"#123456"}\n')
            self.assertNotIn(0x26, [packet[2] for packet in transport.sent])

    def test_info_issues_only_two_queries_and_no_last_applied(self):
        transport = FakeHID()
        with tempfile.TemporaryDirectory() as directory, patch.object(lights, 'STATE', Path(directory)):
            result = self.operate(transport, action='info')
            self.assertTrue(result['ok'])
            self.assertEqual(result['result'], 'information-read')
            self.assertEqual([packet[2:4] for packet in transport.sent], [b'\x20\x02', b'\x20\x00'])
            self.assertFalse((Path(directory) / 'last-applied.json').exists())


class CLITests(NoHardwareTest):
    def test_plan_is_hardware_free_and_invalid_cli_values_are_rejected(self):
        with patch.object(lights.subprocess, 'run', side_effect=AssertionError('Worker forbidden')):
            self.assertTrue(lights.main(['plan'])['ok'])
            for arguments in (['apply', '--brightness', '101'], ['apply', '--color', 'oops'], ['unknown']):
                with self.subTest(arguments=arguments), self.assertRaises(ValueError):
                    lights.main(arguments)

    def test_worker_timeout_is_an_error_not_success(self):
        with patch.object(lights.subprocess, 'run', side_effect=subprocess.TimeoutExpired('worker', 30)) as run:
            with self.assertRaisesRegex(RuntimeError, 'timed out.*partly updated'):
                lights.main(['apply'])
            self.assertEqual(run.call_args.kwargs['timeout'], 30)

    def test_failed_or_malformed_worker_results_never_claim_success(self):
        for code, output in ((1, '{"ok":true}'), (0, 'not json'), (0, '[]')):
            with self.subTest(code=code, output=output):
                with patch.object(lights.subprocess, 'run', return_value=subprocess.CompletedProcess([], code, output, '')):
                    with self.assertRaises(RuntimeError):
                        lights.main(['apply'])
        with patch.object(lights.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, '{"ok":false,"error":"stopped"}', '')):
            self.assertFalse(lights.main(['apply'])['ok'])

    def test_off_passes_zero_brightness_to_worker(self):
        with patch.object(lights.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, '{"ok":true}', '')) as run:
            lights.main(['off'])
        arguments = run.call_args.args[0]
        self.assertEqual(arguments[arguments.index('--brightness') + 1], '0')
        self.assertEqual(arguments[arguments.index('--color') + 1], '000000')


if __name__ == '__main__':
    unittest.main()
