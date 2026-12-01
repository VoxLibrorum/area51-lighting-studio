"""Validated lighting designs and bounded AW-ELC packet construction."""
import colorsys
import re

ZONE_COUNT = 101
MAX_GROUPS = 13
EFFECTS = ('static', 'breathe', 'cycle', 'fire', 'heartbeat')


def normalize_zones(value):
    """Validate named, disjoint LED regions without retaining caller objects."""
    if not isinstance(value, list) or len(value) > 32:
        raise ValueError('A design can contain at most 32 zones')
    result = []
    occupied = set()
    names = set()
    for zone in value:
        if not isinstance(zone, dict):
            raise ValueError('Each zone must be a design object')
        name = zone.get('name')
        if (not isinstance(name, str) or not 1 <= len(name.strip()) <= 80
                or any(ord(c) < 32 or ord(c) == 127 for c in name)):
            raise ValueError('Zone names need 1 to 80 characters without control characters')
        if name.strip().casefold() in names:
            raise ValueError('Each zone needs a unique name')
        leds = zone.get('leds')
        if (not isinstance(leds, list) or not leds or len(leds) > ZONE_COUNT
                or any(type(led) is not int or not 0 <= led < ZONE_COUNT for led in leds)):
            raise ValueError('Each zone needs a list of light numbers from 0 to 100')
        if len(set(leds)) != len(leds):
            raise ValueError('A light can appear only once within a zone')
        if occupied.intersection(leds):
            raise ValueError('Zones cannot overlap: each light can belong to only one zone')
        effect = zone.get('effect', 'static')
        if effect not in EFFECTS:
            raise ValueError('Choose static, breathe, cycle, fire, or heartbeat for each zone')
        period = zone.get('period_ms', 4000)
        if type(period) is not int or not 2000 <= period <= 20000:
            raise ValueError('Zone effect periods must be from 2 to 20 seconds')
        brightness = zone.get('brightness', 100)
        if type(brightness) is not int or not 0 <= brightness <= 100:
            raise ValueError('Zone brightness must be an integer from 0 to 100')
        source = zone.get('source', 'fixed')
        if source not in ('fixed', 'cpu', 'gpu'):
            raise ValueError('Zone activity source must be fixed, cpu, or gpu')
        result.append({'name': name.strip(), 'leds': sorted(leds), 'effect': effect,
                       'period_ms': period, 'brightness': brightness, 'source': source})
        occupied.update(leds)
        names.add(name.strip().casefold())
    return result


def normalize_scene(value):
    if not isinstance(value, dict) or type(value.get('version')) is not int or value['version'] != 1:
        raise ValueError('This design needs version 1')
    colors = value.get('colors')
    if not isinstance(colors, list) or len(colors) != ZONE_COUNT:
        raise ValueError('A design must contain exactly 101 light colors')
    if any(not isinstance(c, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', c) for c in colors):
        raise ValueError('Each light needs a color such as #8000ff')
    brightness = value.get('brightness', 60)
    if type(brightness) is not int or not 0 <= brightness <= 100:
        raise ValueError('Brightness must be an integer from 0 to 100')
    effect = value.get('effect', 'static')
    if effect not in EFFECTS:
        raise ValueError('Choose static, breathe, cycle, fire, or heartbeat')
    period = value.get('period_ms', 4000)
    if type(period) is not int or not 2000 <= period <= 20000:
        raise ValueError('Effect period must be from 2 to 20 seconds')
    names = value.get('names', {})
    if not isinstance(names, dict) or len(names) > ZONE_COUNT:
        raise ValueError('Invalid light names')
    for key, name in names.items():
        if not isinstance(key, str) or key not in {str(i) for i in range(ZONE_COUNT)}:
            raise ValueError('A light name has an invalid number')
        if not isinstance(name, str) or len(name) > 80 or any(ord(c) < 32 for c in name):
            raise ValueError('Light names must be text of at most 80 characters')
    zones = normalize_zones(value.get('zones', []))
    result = {'version': 1, 'colors': [c.lower() for c in colors], 'brightness': brightness,
              'effect': effect, 'period_ms': period, 'names': dict(names)}
    if zones:
        result['zones'] = zones
    return result


def from_saved(value):
    if not isinstance(value, dict):
        raise ValueError('The saved lighting setting is not a design object')
    if 'colors' in value:
        return normalize_scene({'version': 1, **value})
    return normalize_scene({'version': 1, 'colors': [value.get('color', '#8000ff')] * ZONE_COUNT,
                            'brightness': value.get('brightness', 60)})


def groups_for(colors):
    by_color = {}
    for zone, color in enumerate(colors):
        by_color.setdefault(color, []).append(zone)
    return [(color, zones[i:i+25]) for color, zones in by_color.items()
            for i in range(0, len(zones), 25)]


def effective_styles(scene):
    """Return each LED's resolved style, with absolute 0..100 brightness.

    Zone brightness is relative to the global slider. Activity sources are
    metadata here; the activity monitor resolves readings before compilation.
    """
    scene = normalize_scene(scene)
    styles = [dict(effect=scene['effect'], period_ms=scene['period_ms'],
                   brightness=scene['brightness'], source='fixed')
              for _ in range(ZONE_COUNT)]
    for zone in scene.get('zones', []):
        for led in zone['leds']:
            styles[led] = {'effect': zone['effect'], 'period_ms': zone['period_ms'],
                           'brightness': (scene['brightness'] * zone['brightness'] + 50) // 100,
                           'source': zone['source']}
    return styles


def animation_groups(scene, styles=None):
    """Group animated LEDs by waveform; brightness is applied separately."""
    if styles is None:
        styles = effective_styles(scene)
    grouped = {}
    for led, style in enumerate(styles):
        if style['effect'] == 'static':
            continue
        key = (scene['colors'][led], style['effect'], style['period_ms'])
        grouped.setdefault(key, []).append(led)
    return [(color, effect, period, leds[start:start + 25])
            for (color, effect, period), leds in grouped.items()
            for start in range(0, len(leds), 25)]


def animation_group_count(scene):
    """Number of native controller selections after the 25-LED chunk limit."""
    scene = normalize_scene(scene)
    return len(animation_groups(scene))


def frame(values):
    if len(values) > 34:
        raise ValueError('Oversized lighting packet')
    return bytes(values) + bytes(34 - len(values))


def action_packet(actions):
    if not 1 <= len(actions) <= 3:
        raise ValueError('An action packet holds one to three steps')
    values = [0, 3, 0x24]
    for mode, duration, color in actions:
        tempo = max(15, min(250, duration // 20)) if mode == 2 else 250
        values.extend([mode, duration >> 8, duration & 255, 0, tempo])
        values.extend(bytes.fromhex(color[1:]))
    return frame(values)


def actions_for(color, effect, period, phase=0):
    if effect == 'static':
        return [(0, 2000, color)]
    if effect == 'breathe':
        return [(2, period // 2, color), (2, period // 2, '#000000')]
    if effect == 'heartbeat':
        # A distinct double beat followed by a long low-glow pause. All groups
        # share the same phase so a mapped region beats as a single shape.
        weights = [9, 13, 8, 15, 20, 35]
        intensities = [1.0, .12, .72, .08, .08, .08]
        durations = [period * weight // 100 for weight in weights]
        durations[-1] += period - sum(durations)
        rgb = bytes.fromhex(color[1:])
        return [(2, duration, '#' + ''.join(f'{round(channel * intensity):02x}' for channel in rgb))
                for duration, intensity in zip(durations, intensities)]
    rgb = [c / 255 for c in bytes.fromhex(color[1:])]
    hue, saturation, value = colorsys.rgb_to_hsv(*rgb)
    if effect == 'fire':
        # Each shared-color group starts at a different point in an uneven
        # flicker. Retain the chosen hue so custom purple/blue flames work too.
        intensities = [.28, .85, .44, 1.0, .62, .20, .73]
        shifts = [-.018, .008, -.006, .025, .012, -.025, .004]
        weights = [2, 1, 3, 1, 2, 4, 1]
        order = [(step + phase) % 7 for step in range(7)]
        durations = [period * weights[index] // sum(weights) for index in order]
        durations[-1] += period - sum(durations)
        result = []
        for index, duration in zip(order, durations):
            rgb = colorsys.hsv_to_rgb((hue + shifts[index]) % 1, saturation,
                                     value * intensities[index])
            target = '#' + ''.join(f'{round(channel*255):02x}' for channel in rgb)
            result.append((2, duration, target))
        return result
    # Preserve each light's relative hue, saturation and intensity.
    colors = ['#' + ''.join(f'{round(c*255):02x}' for c in
              colorsys.hsv_to_rgb((hue + step/6) % 1, saturation, value)) for step in range(6)]
    return [(2, period // 6, c) for c in colors]


def dim_packets(scene):
    # Explicitly dim black positions completely; some firmware ignores RGB zero.
    groups = {}
    styles = effective_styles(scene)
    for zone, color in enumerate(scene['colors']):
        dim = 100 if color == '#000000' else 100 - styles[zone]['brightness']
        groups.setdefault(dim, []).append(zone)
    packets = []
    for dim, zones in groups.items():
        for start in range(0, len(zones), 25):
            chunk = zones[start:start+25]
            packets.append((f'dim-{len(packets)}', frame([0, 3, 0x26, dim, 0, len(chunk)] + chunk)))
    return packets


def native_program(scene):
    scene = normalize_scene(scene)
    if scene.get('zones'):
        return mixed_program(scene)
    groups = groups_for(scene['colors'])
    if len(groups) > MAX_GROUPS:
        raise ValueError('This design has too many separate color groups for the controller. '
                         'Use fewer distinct colors for this effect.')
    packets = [('new-live-animation', frame([0, 3, 0x21, 0, 1, 255, 255]))]
    for i, (color, zones) in enumerate(groups):
        packets.append((f'select-{i}', frame([0, 3, 0x23, 1, 0, len(zones)] + zones)))
        actions = actions_for(color, scene['effect'], scene['period_ms'], i)
        for j in range(0, len(actions), 3):
            packets.append((f'action-{i}-{j//3}', action_packet(actions[j:j+3])))
    packets.append(('play-live-animation', frame([0, 3, 0x21, 0, 3, 255, 255])))
    packets.extend(dim_packets(scene))
    return packets


def static_program(scene):
    """Keep one valid static anchor; directly color every other position.

    This avoids the firmware's empty-program rejection and its 13-selection
    budget. Visually verified on the tested controller with a stable color split.
    """
    scene = normalize_scene(scene)
    if any(style['effect'] != 'static' for style in effective_styles(scene)):
        raise ValueError('Direct individual colors require the Static effect')
    packets = [
        ('new-live-animation', frame([0, 3, 0x21, 0, 1, 255, 255])),
        ('select-anchor-100', frame([0, 3, 0x23, 1, 0, 1, 100])),
        ('static-anchor-100', action_packet([(0, 2000, scene['colors'][100])])),
        ('play-live-animation', frame([0, 3, 0x21, 0, 3, 255, 255])),
    ]
    for i, (color, zones) in enumerate(groups_for(scene['colors'][:100])):
        packets.append((f'direct-{i}', frame([0, 3, 0x27] + list(bytes.fromhex(color[1:]))
                                            + [0, len(zones)] + zones)))
    packets.extend(dim_packets(scene))
    return packets


def mixed_program(scene):
    """Animate selected regions and leave other LEDs at their direct colors."""
    scene = normalize_scene(scene)
    styles = effective_styles(scene)
    groups = animation_groups(scene, styles)
    if not groups:
        return static_program(scene)
    if len(groups) > MAX_GROUPS:
        raise ValueError('This design has too many separate color groups for the controller. '
                         'Use fewer colors or matching timing within animated zones.')
    packets = [('new-live-animation', frame([0, 3, 0x21, 0, 1, 255, 255]))]
    for index, (color, effect, period, leds) in enumerate(groups):
        packets.append((f'select-{index}', frame([0, 3, 0x23, 1, 0, len(leds)] + leds)))
        actions = actions_for(color, effect, period, index)
        for start in range(0, len(actions), 3):
            packets.append((f'action-{index}-{start // 3}', action_packet(actions[start:start + 3])))
    packets.append(('play-live-animation', frame([0, 3, 0x21, 0, 3, 255, 255])))
    # A valid animation must be installed before DIRECT commands. Its selected
    # IDs alone are reasserted by the controller, so direct static IDs persist.
    static_colors = {}
    for led, style in enumerate(styles):
        if style['effect'] == 'static':
            static_colors.setdefault(scene['colors'][led], []).append(led)
    direct_index = 0
    for color, leds in static_colors.items():
        for start in range(0, len(leds), 25):
            chunk = leds[start:start + 25]
            packets.append((f'direct-{direct_index}', frame([0, 3, 0x27]
                            + list(bytes.fromhex(color[1:])) + [0, len(chunk)] + chunk)))
            direct_index += 1
    packets.extend(dim_packets(scene))
    return packets


def compile_scene(scene):
    scene = normalize_scene(scene)
    if scene.get('zones'):
        return mixed_program(scene)
    return static_program(scene) if scene['effect'] == 'static' else native_program(scene)
