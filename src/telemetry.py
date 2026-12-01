"""Read-only local workload sampling and optional zone adaptation.

There is no background thread, lighting I/O, shell, or automatic startup here.
Call UsageSampler.sample() from a worker, then UsageFilter.update() on each
result. Always adapt the original configured scene, not a previous adaptation.
"""
import copy
import csv
import io
import math
from pathlib import Path
import subprocess

from scenes import normalize_scene


NVIDIA_QUERY = ('nvidia-smi', '--query-gpu=index,name,utilization.gpu',
                '--format=csv,noheader,nounits')


def valid_usage(value):
    """Unavailable/invalid measurements stay unavailable, never become idle."""
    return (type(value) in (float, int) and 0 <= value <= 100
            and math.isfinite(value))


def cpu_counters(text):
    """Return aggregate counters through steal; guest is already in user/nice."""
    line = text.splitlines()[0] if text else ''
    parts = line.split()
    if len(parts) < 5 or parts[0] != 'cpu':
        raise ValueError('CPU aggregate counters are missing')
    if any(not value.isascii() or not value.isdigit() or len(value) > 20
           for value in parts[1:]):
        raise ValueError('CPU counters are malformed')
    parsed = [int(value) for value in parts[1:]]
    if any(value > (1 << 64) - 1 for value in parsed):
        raise ValueError('CPU counters are out of range')
    values = parsed[:8]
    return tuple(values + [0] * (8 - len(values)))


def parse_gpu_output(text):
    """Pick the busiest reporting GPU, explaining multi-GPU aggregation."""
    rows = [row for row in csv.reader(io.StringIO(text), skipinitialspace=True)
            if row and any(field.strip() for field in row)]
    if not rows:
        return None, None, ['GPU: no devices reported']
    valid, errors, indices = [], [], set()
    for row in rows:
        if len(row) != 3:
            errors.append('GPU: malformed utilization row')
            continue
        index, name, raw = (field.strip() for field in row)
        if not index.isascii() or not index.isdigit() or not name or index in indices:
            errors.append('GPU: malformed device identity')
            continue
        indices.add(index)
        try:
            usage = float(raw)
        except ValueError:
            usage = None
        if not valid_usage(usage):
            errors.append(f'GPU {index}: utilization unavailable')
            continue
        valid.append((usage, index, name))
    if not valid:
        return None, None, errors or ['GPU: utilization unavailable']
    usage, index, name = max(valid, key=lambda row: row[0])
    label = f'GPU {index}: {name}'
    if len(rows) > 1:
        label = (f'Busiest of {len(rows)} GPUs — {label}' if len(valid) == len(rows)
                 else f'Busiest reporting GPU ({len(valid)}/{len(rows)}) — {label}')
    return usage, label, errors


class UsageSampler:
    """A reusable sampler; its first CPU reading is None, without sleeping."""

    def __init__(self, proc_stat='/proc/stat'):
        self.proc_stat = Path(proc_stat)
        self._previous = None

    def _cpu(self):
        try:
            with self.proc_stat.open(encoding='ascii') as handle:
                current = cpu_counters(handle.readline(4096))
        except (OSError, ValueError, UnicodeError) as exc:
            self._previous = None
            return None, [f'CPU: counters unavailable ({type(exc).__name__})']
        previous, self._previous = self._previous, current
        if previous is None:
            return None, []
        delta = [now - before for now, before in zip(current, previous)]
        total = sum(delta)
        # iowait can decrease; discard that interval rather than invent load.
        if any(value < 0 for value in delta) or total <= 0:
            return None, ['CPU: waiting for a valid counter interval']
        idle = delta[3] + delta[4]
        return 100.0 * (total - idle) / total, []

    def _gpu(self):
        try:
            result = subprocess.run(NVIDIA_QUERY, capture_output=True, text=True,
                                    encoding='utf-8', errors='replace', timeout=2,
                                    check=False, shell=False)
        except FileNotFoundError:
            return None, None, ['GPU: nvidia-smi is not installed']
        except subprocess.TimeoutExpired:
            return None, None, ['GPU: utilization query timed out']
        except OSError:
            return None, None, ['GPU: utilization query is unavailable']
        if result.returncode:
            return None, None, ['GPU: NVIDIA driver query failed']
        if len(result.stdout) > 65536:
            return None, None, ['GPU: unexpected utilization response size']
        try:
            return parse_gpu_output(result.stdout)
        except csv.Error:
            return None, None, ['GPU: malformed utilization response']

    def sample(self):
        cpu, cpu_errors = self._cpu()
        gpu, gpu_name, gpu_errors = self._gpu()
        return {'cpu': cpu, 'gpu': gpu, 'gpu_name': gpu_name,
                'errors': cpu_errors + gpu_errors}


class UsageFilter:
    """EMA smoothing; a failed sensor immediately clears its previous value."""

    def __init__(self, alpha=.25):
        if type(alpha) not in (int, float) or not 0 < alpha <= 1 or not math.isfinite(alpha):
            raise ValueError('Smoothing alpha must be greater than 0 and at most 1')
        self.alpha = alpha
        self._values = {'cpu': None, 'gpu': None}

    def update(self, readings):
        result = copy.deepcopy(readings)
        errors = list(result.get('errors', []))
        for key in ('cpu', 'gpu'):
            raw = readings.get(key)
            previous = self._values[key]
            if not valid_usage(raw):
                value = None
                if raw is not None:
                    errors.append(f'{key.upper()}: invalid utilization reading')
            else:
                value = float(raw) if previous is None else (
                    self.alpha * raw + (1 - self.alpha) * previous)
            self._values[key] = result[key] = value
        if result['gpu'] is None:
            result['gpu_name'] = None
        result['errors'] = errors
        return result

    def reset(self):
        self._values = {'cpu': None, 'gpu': None}


def _quantize(value, step):
    return int(math.floor(value / step + .5)) * step


def adapt_scene(scene, readings):
    """Return a validated copy; missing load keeps configured fixed settings.

    CPU changes rhythm from configured period at idle to 40% at full load,
    never faster than 2 s. GPU changes brightness from 35% to 100% of its
    configured peak. Source metadata remains available for theme round trips.
    """
    result = normalize_scene(copy.deepcopy(scene))
    for zone in result.get('zones', []):
        source = zone.get('source', 'fixed')
        usage = readings.get(source) if source in ('cpu', 'gpu') else None
        if not valid_usage(usage):
            continue
        if source == 'cpu':
            period = zone['period_ms']
            fastest = max(2000, period * .4)
            adapted = period + (fastest - period) * usage / 100
            zone['period_ms'] = min(period, max(2000, _quantize(adapted, 250)))
        else:
            peak = zone['brightness']
            adapted = peak * (.35 + .65 * usage / 100)
            quantized = min(peak, max(0, _quantize(adapted, 10)))
            # Preserve the exact configured maximum even below one 10% step.
            zone['brightness'] = (peak if abs(peak - adapted) < abs(quantized - adapted)
                                  else quantized)
    return normalize_scene(result)
