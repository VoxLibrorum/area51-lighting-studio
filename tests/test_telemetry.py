import copy
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

import telemetry


def gpu_result(text='0, NVIDIA Test GPU, 50\n', code=0):
    return subprocess.CompletedProcess(telemetry.NVIDIA_QUERY, code, text, '')


class SamplerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.proc = Path(self.temp.name) / 'stat'
        self.proc.write_text('cpu 100 20 30 400 10 5 5 0 40 10\n')
        self.sampler = telemetry.UsageSampler(self.proc)

    @mock.patch('telemetry.subprocess.run', return_value=gpu_result())
    def test_first_cpu_has_no_fake_idle_and_subprocess_is_bounded(self, run):
        result = self.sampler.sample()
        self.assertIsNone(result['cpu'])
        self.assertEqual(result['gpu'], 50)
        self.assertIn('NVIDIA Test GPU', result['gpu_name'])
        self.assertFalse(result['errors'])
        run.assert_called_once_with(telemetry.NVIDIA_QUERY, capture_output=True, text=True,
                                    encoding='utf-8', errors='replace', timeout=2,
                                    check=False, shell=False)

    @mock.patch('telemetry.subprocess.run', return_value=gpu_result())
    def test_cpu_delta_excludes_guest_and_counts_iowait_as_idle(self, _run):
        self.sampler.sample()
        # First 8 counters add 20 busy and 80 idle; guest must not add twice.
        self.proc.write_text('cpu 110 25 30 460 30 8 7 0 50 15\n')
        result = self.sampler.sample()
        self.assertAlmostEqual(result['cpu'], 20)

    @mock.patch('telemetry.subprocess.run', return_value=gpu_result())
    def test_counter_decrease_and_unchanged_interval_unavailable(self, _run):
        self.sampler.sample()
        self.assertIsNone(self.sampler.sample()['cpu'])
        self.proc.write_text('cpu 1 2 3 4 5 6 7 8 0 0\n')
        self.assertIsNone(self.sampler.sample()['cpu'])
        self.proc.write_text('cpu 2 2 3 5 5 6 7 8 0 0\n')
        self.assertEqual(self.sampler.sample()['cpu'], 50)

    @mock.patch('telemetry.subprocess.run', return_value=gpu_result())
    def test_malformed_and_missing_cpu_clear_baseline(self, _run):
        self.sampler.sample()
        for text in ('cpu0 1 2 3 4\n', 'cpu 1 2 -3 4\n', 'cpu 1 2 nan 4\n', '',
                     'cpu ' + '9' * 1000 + ' 2 3 4\n',
                     'cpu 18446744073709551616 2 3 4\n'):
            with self.subTest(text=text):
                self.proc.write_text(text)
                result = self.sampler.sample()
                self.assertIsNone(result['cpu'])
                self.assertTrue(result['errors'])
        self.proc.unlink()
        self.assertIsNone(self.sampler.sample()['cpu'])
        self.proc.write_text('cpu 100 200 300 400\n')
        self.assertIsNone(self.sampler.sample()['cpu'])

    def test_short_historical_cpu_line(self):
        self.assertEqual(telemetry.cpu_counters('cpu 1 2 3 4\n'), (1, 2, 3, 4, 0, 0, 0, 0))

    def test_gpu_command_failures_are_not_idle(self):
        for failure in (FileNotFoundError(), PermissionError(),
                        subprocess.TimeoutExpired(telemetry.NVIDIA_QUERY, 2)):
            with self.subTest(failure=failure), mock.patch('telemetry.subprocess.run', side_effect=failure):
                result = self.sampler.sample()
                self.assertIsNone(result['gpu'])
                self.assertIsNone(result['gpu_name'])
                self.assertTrue(result['errors'])
        with mock.patch('telemetry.subprocess.run', return_value=gpu_result('', 9)):
            self.assertIsNone(self.sampler.sample()['gpu'])

    def test_multi_gpu_picks_busiest_and_explains(self):
        usage, label, errors = telemetry.parse_gpu_output('0, GPU A, 10\n1, GPU B, 83\n')
        self.assertEqual(usage, 83)
        self.assertIn('Busiest of 2 GPUs', label)
        self.assertIn('GPU B', label)
        self.assertFalse(errors)

    def test_partial_gpu_availability_is_explicit(self):
        usage, label, errors = telemetry.parse_gpu_output('0, GPU A, N/A\n1, GPU B, 0\n')
        self.assertEqual(usage, 0)
        self.assertIn('(1/2)', label)
        self.assertTrue(errors)

    def test_malformed_nan_out_of_bounds_gpu_readings(self):
        for text in ('', 'garbage', '0, GPU A, nan', '0, GPU A, inf',
                     '0, GPU A, -1', '0, GPU A, 101', 'x, GPU A, 50', '0, , 50'):
            with self.subTest(text=text):
                usage, _name, errors = telemetry.parse_gpu_output(text)
                self.assertIsNone(usage)
                self.assertTrue(errors)


class FilterTests(unittest.TestCase):
    def test_ema_initializes_at_raw_and_does_not_mutate_input(self):
        smoother = telemetry.UsageFilter()
        raw = {'cpu': 40, 'gpu': 80, 'gpu_name': 'Test', 'errors': []}
        saved = copy.deepcopy(raw)
        self.assertEqual(smoother.update(raw)['cpu'], 40)
        result = smoother.update({'cpu': 80, 'gpu': 0, 'gpu_name': 'Test', 'errors': []})
        self.assertEqual(result['cpu'], 50)
        self.assertEqual(result['gpu'], 60)
        self.assertEqual(raw, saved)

    def test_failure_clears_then_recovery_starts_at_new_raw(self):
        smoother = telemetry.UsageFilter()
        smoother.update({'cpu': 100, 'gpu': 100})
        result = smoother.update({'cpu': None, 'gpu': None, 'gpu_name': 'Old'})
        self.assertIsNone(result['cpu'])
        self.assertIsNone(result['gpu'])
        self.assertIsNone(result['gpu_name'])
        self.assertEqual(smoother.update({'cpu': 20, 'gpu': 0})['cpu'], 20)
        smoother.reset()
        self.assertEqual(smoother.update({'cpu': 80})['cpu'], 80)

    def test_invalid_readings_and_alpha(self):
        for value in (True, '50', float('nan'), float('inf'), -1, 101, 10 ** 1000):
            with self.subTest(value=value):
                result = telemetry.UsageFilter().update({'cpu': value, 'gpu': value})
                self.assertIsNone(result['cpu'])
                self.assertIsNone(result['gpu'])
                self.assertEqual(len(result['errors']), 2)
        for value in (True, '0.25', 0, -1, 1.1, float('nan'), 10 ** 1000):
            with self.assertRaises(ValueError):
                telemetry.UsageFilter(value)


class AdaptationTests(unittest.TestCase):
    def scene(self, period=10000, brightness=60):
        return {'version': 1, 'colors': ['#8000ff'] * 101, 'brightness': 60,
                'effect': 'static', 'period_ms': 4000, 'names': {'0': 'Front'},
                'zones': [
                    {'name': 'CPU', 'leds': [0, 1], 'effect': 'heartbeat',
                     'period_ms': period, 'brightness': brightness, 'source': 'cpu'},
                    {'name': 'GPU', 'leds': [2, 3], 'effect': 'heartbeat',
                     'period_ms': period, 'brightness': brightness, 'source': 'gpu'},
                    {'name': 'Fixed', 'leds': [4], 'effect': 'heartbeat',
                     'period_ms': period, 'brightness': brightness, 'source': 'fixed'}]}

    def test_cpu_frequency_gpu_brightness_and_sources_preserved(self):
        original = self.scene()
        saved = copy.deepcopy(original)
        result = telemetry.adapt_scene(original, {'cpu': 100, 'gpu': 0})
        cpu, gpu, fixed = result['zones']
        self.assertEqual(cpu['period_ms'], 4000)
        self.assertEqual(cpu['brightness'], 60)
        self.assertEqual(gpu['period_ms'], 10000)
        self.assertEqual(gpu['brightness'], 20)
        self.assertEqual(fixed['period_ms'], 10000)
        self.assertEqual(fixed['brightness'], 60)
        self.assertEqual([zone['source'] for zone in result['zones']], ['cpu', 'gpu', 'fixed'])
        self.assertEqual(original, saved)
        self.assertEqual(result['colors'], original['colors'])
        self.assertEqual(result['names'], original['names'])

    def test_missing_or_bad_sensor_uses_fixed_configuration(self):
        original = self.scene()
        for value in (None, '50', True, -1, 101, float('nan')):
            with self.subTest(value=value):
                result = telemetry.adapt_scene(original, {'cpu': value, 'gpu': value})
                self.assertEqual(result['zones'], original['zones'])

    def test_quantization_avoids_small_noise(self):
        a = telemetry.adapt_scene(self.scene(), {'cpu': 30, 'gpu': 30})
        b = telemetry.adapt_scene(self.scene(), {'cpu': 30.1, 'gpu': 30.1})
        self.assertEqual(a, b)
        self.assertEqual(a['zones'][0]['period_ms'] % 250, 0)
        self.assertEqual(a['zones'][1]['brightness'] % 10, 0)

    def test_extremes_never_exceed_configured_peak_or_minimum_period(self):
        for period in (2000, 2250, 4000, 20000):
            for brightness in (0, 1, 35, 60, 100):
                for usage in (0, 50, 100):
                    result = telemetry.adapt_scene(self.scene(period, brightness),
                                                   {'cpu': usage, 'gpu': usage})
                    self.assertTrue(2000 <= result['zones'][0]['period_ms'] <= period)
                    self.assertTrue(0 <= result['zones'][1]['brightness'] <= brightness)
                result = telemetry.adapt_scene(self.scene(period, brightness), {'gpu': 100})
                self.assertEqual(result['zones'][1]['brightness'], brightness)

    def test_legacy_scene_has_no_adaptive_effect(self):
        scene = self.scene()
        del scene['zones']
        self.assertEqual(telemetry.adapt_scene(scene, {'cpu': 100, 'gpu': 100}),
                         telemetry.normalize_scene(scene))


if __name__ == '__main__':
    unittest.main()
