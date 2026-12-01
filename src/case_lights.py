#!/usr/bin/python3
"""Local AW-ELC 187c:0551 lighting control, tested firmware 2.1.13.

Only volatile lighting commands; no controller flash or startup writes.
"""
import argparse
import ctypes as C
import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from scenes import normalize_scene, from_saved, compile_scene
from paths import STATE_DIR

DESCRIPTOR = bytes.fromhex('0600ff0901a101150026ff00750895210901810009019100c0')
STATE = STATE_DIR
ZONES = list(range(101))
GROUPS = [ZONES[i:i + 25] for i in range(0, len(ZONES), 25)]


def frame(values):
    if len(values) > 34:
        raise ValueError('Oversized controller report')
    return bytes(values) + bytes(34 - len(values))


def parse_color(value):
    if not re.fullmatch(r'#?[0-9a-fA-F]{6}', value):
        raise ValueError('Color must be six hexadecimal digits, such as 8000ff')
    return bytes.fromhex(value.lstrip('#'))


def program(color, brightness):
    rgb = parse_color(color)
    if type(brightness) is not int or not 0 <= brightness <= 100:
        raise ValueError('Brightness must be between 0 and 100')
    result = [('new-live-animation', frame([0, 3, 0x21, 0, 1, 255, 255]))]
    for i, zones in enumerate(GROUPS):
        result.append((f'select-{i}', frame([0, 3, 0x23, 1, 0, len(zones)] + zones)))
        result.append((f'static-{i}', frame([0, 3, 0x24, 0, 7, 208, 0, 250] + list(rgb))))
    result.append(('play-live-animation', frame([0, 3, 0x21, 0, 3, 255, 255])))
    for i, zones in enumerate(GROUPS):
        result.append((f'dim-{i}', frame([0, 3, 0x26, 100 - brightness, 0, len(zones)] + zones)))
    return result


def validate_reply(request, reply, count):
    if count != 34 or len(reply) != 34 or reply[0] != 0 or reply[1] not in (3, 0x83) or reply[2] != request[2]:
        raise RuntimeError('Unexpected controller reply; stopped. See the operation receipt.')
    if request[2] == 0x20 and reply[3] != request[3]:
        raise RuntimeError('Controller query reply mismatch')
    if request[2] == 0x21 and reply[3:7] != request[3:7]:
        raise RuntimeError('Controller animation reply mismatch')
    if request[2] == 0x21 and request[4] == 3 and reply[7] != 0:
        raise RuntimeError('Controller rejected the lighting program; brightness was not changed')
    if request[2] == 0x26 and reply[3] != request[3]:
        raise RuntimeError('Controller brightness reply mismatch')


def run_program(exchange, packets):
    for name, payload in packets:
        reply = exchange(name, payload)
        validate_reply(payload, reply, len(reply))


def identify():
    matches = []
    for entry in Path('/sys/class/hidraw').iterdir():
        if 'HID_ID=0003:0000187C:00000551\n' in (entry / 'device/uevent').read_text():
            matches.append(entry)
    if len(matches) != 1:
        raise RuntimeError('Expected exactly one Alienware AW-ELC 187c:0551 controller')
    entry = matches[0]
    if (entry / 'device/report_descriptor').read_bytes() != DESCRIPTOR:
        raise RuntimeError('Controller descriptor differs from the tested hardware')
    node = Path('/dev') / entry.name
    if node.is_symlink() or not node.is_char_device():
        raise RuntimeError('Unexpected controller device node')
    return node


def atomic_json(path, value):
    temporary = path.with_name(path.name + '.tmp')
    with temporary.open('w') as stream:
        json.dump(value, stream, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


class Controller:
    def __init__(self, node, report, save):
        self.handle = None
        self.report, self.save = report, save
        self.lib = C.CDLL('libhidapi-hidraw.so.0')
        signatures = {
            'hid_init': ([], C.c_int),
            'hid_open_path': ([C.c_char_p], C.c_void_p),
            'hid_send_feature_report': ([C.c_void_p, C.POINTER(C.c_ubyte), C.c_size_t], C.c_int),
            'hid_get_feature_report': ([C.c_void_p, C.POINTER(C.c_ubyte), C.c_size_t], C.c_int),
            'hid_close': ([C.c_void_p], None),
            'hid_exit': ([], C.c_int),
        }
        for name, (arguments, result) in signatures.items():
            method = getattr(self.lib, name)
            method.argtypes, method.restype = arguments, result
        if self.lib.hid_init() != 0:
            raise RuntimeError('Could not initialize HID access')
        self.handle = self.lib.hid_open_path(os.fsencode(node))
        if not self.handle:
            self.lib.hid_exit()
            raise RuntimeError('Cannot open the case lights. Check the USB connection and local device access.')

    def close(self):
        if self.handle:
            self.lib.hid_close(self.handle)
            self.handle = None
        self.lib.hid_exit()

    def exchange(self, name, payload):
        row = {'name': name, 'request_hex': payload.hex(), 'state': 'about-to-send'}
        self.report['commands'].append(row)
        self.save()
        out = (C.c_ubyte * 34).from_buffer_copy(payload)
        row['write_result'] = self.lib.hid_send_feature_report(self.handle, out, 34)
        self.save()
        if row['write_result'] != 34:
            raise RuntimeError('Incomplete controller write; stopped')
        time.sleep(1.1 if payload[2] == 0x21 and payload[4] == 3 else 0.1)
        reply = (C.c_ubyte * 34)()
        row['read_result'] = self.lib.hid_get_feature_report(self.handle, reply, 34)
        raw = bytes(reply)
        row['response_hex'] = raw.hex()
        self.save()
        validate_reply(payload, raw, row['read_result'])
        row['state'] = 'reply-validated'
        self.save()
        return raw


def operation(action, color, brightness, scene=None, zone=None):
    if scene is not None:
        scene = normalize_scene(scene)
    if action == 'identify-led' and (type(zone) is not int or not 0 <= zone <= 100):
        raise ValueError('Select a light numbered 0 to 100')
    packets = program(color, brightness) if action in ('apply', 'off') else []
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / 'controller.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('Another lighting command is running; try again in a moment') from None
        restore_path = STATE / 'before-identify.json'
        if action == 'restore':
            if not restore_path.exists():
                raise ValueError('There is no identification preview to restore')
            scene = normalize_scene(json.loads(restore_path.read_text()))
        elif action == 'identify-led':
            previous = STATE / 'last-applied.json'
            if not restore_path.exists():
                prior = from_saved(json.loads(previous.read_text())) if previous.exists() else from_saved({})
                atomic_json(restore_path, prior)
            scene = normalize_scene({'version': 1, 'colors': ['#000000'] * 101,
                                     'brightness': 60, 'effect': 'static'})
            scene['colors'][zone] = '#ffffff'
        if scene is not None:
            packets = compile_scene(scene)
            brightness = scene['brightness']
        node = identify()
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        receipt = STATE / f'operation-{stamp}.json'
        report = {'utc': stamp, 'action': action, 'device': str(node), 'commands': [],
                  'scope': 'all-case-lights', 'zone_count': 101, 'saved_to_controller_flash': False,
                  'physical_result': 'Not read back; inspect the case visually.', 'result': 'in-progress'}
        save = lambda: atomic_json(receipt, report)
        save()
        controller = None
        try:
            controller = Controller(node, report, save)
            config = controller.exchange('query-config', frame([0, 3, 0x20, 2]))
            firmware = controller.exchange('query-firmware', frame([0, 3, 0x20, 0]))
            if config[4:7] != bytes([8, 0x12, 101]) or firmware[4:7] != bytes([2, 1, 13]):
                raise RuntimeError('Hardware configuration or firmware differs from the tested controller')
            report.update(platform='0812', firmware='2.1.13')
            if packets:
                run_program(controller.exchange, packets)
                report.update(color=scene['colors'][0] if scene else '#' + parse_color(color).hex(), brightness=brightness)
                if scene:
                    report.update(scene)
            report['result'] = 'controller-accepted' if packets else 'information-read'
            save()
            if packets and action != 'identify-led':
                saved = {key: report[key] for key in ('utc', 'scope', 'zone_count', 'color', 'brightness')}
                saved.update(scene or normalize_scene({'version': 1, 'colors': [saved['color']] * 101,
                                                       'brightness': brightness}))
                atomic_json(STATE / 'last-applied.json', saved)
                restore_path.unlink(missing_ok=True)
            return {'ok': True, 'receipt': str(receipt), **{key: report[key] for key in
                    ('scope', 'zone_count', 'result', 'platform', 'firmware')},
                    **({'color': report['color'], 'brightness': brightness} if packets else {}),
                    **({'identified_zone': zone} if action == 'identify-led' else {})}
        except Exception as error:
            report.update(result='stopped', error=str(error))
            save()
            raise
        finally:
            if controller:
                controller.close()


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def main(argv):
    parser = Parser(description=__doc__)
    parser.add_argument('action', choices=['apply', 'off', 'info', 'plan', 'scene', 'plan-scene', 'identify-led', 'restore'])
    parser.add_argument('--color', default='8000ff')
    parser.add_argument('--brightness', default=60, type=int)
    parser.add_argument('--file')
    parser.add_argument('--zone', type=int)
    parser.add_argument('--worker', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.action == 'off':
        args.color, args.brightness = '000000', 0
    packets = program(args.color, args.brightness)
    scene = None
    if args.action in ('scene', 'plan-scene'):
        if args.worker:
            data = sys.stdin.read(256001)
        else:
            if not args.file:
                raise ValueError('Choose a design file with --file')
            with Path(args.file).open() as stream:
                data = stream.read(256001)
        if len(data) > 256000:
            raise ValueError('Design file is too large')
        scene = normalize_scene(json.loads(data))
        packets = compile_scene(scene)
    if args.action == 'identify-led' and (args.zone is None or not 0 <= args.zone <= 100):
        raise ValueError('Select a light numbered 0 to 100 with --zone')
    if args.action in ('plan', 'plan-scene'):
        return {'ok': True, 'scope': 'all-case-lights', 'zone_count': 101,
                'packets': [{'name': name, 'hex': packet.hex()} for name, packet in packets]}
    if args.worker:
        return operation(args.action, args.color, args.brightness, scene=scene, zone=args.zone)
    command = [sys.executable, '-B', str(Path(__file__).resolve()), args.action,
               '--color', args.color, '--brightness', str(args.brightness), '--worker']
    if args.zone is not None:
        command.extend(['--zone', str(args.zone)])
    try:
        result = subprocess.run(command, input=json.dumps(scene, ensure_ascii=False) if scene else None,
                                capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        raise RuntimeError('Lighting command timed out and was stopped. The case may be partly updated.') from None
    try:
        output = json.loads(result.stdout)
    except ValueError:
        raise RuntimeError('Lighting process stopped unexpectedly; check the saved operation receipt') from None
    if not isinstance(output, dict) or (result.returncode != 0 and output.get('ok') is not False):
        raise RuntimeError('Lighting process returned an invalid result')
    return output


if __name__ == '__main__':
    try:
        response = main(sys.argv[1:])
    except Exception as error:
        response = {'ok': False, 'error': str(error)}
    print(json.dumps(response))
    sys.exit(0 if response.get('ok') else 1)
