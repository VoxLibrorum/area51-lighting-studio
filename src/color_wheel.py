"""GTK 3 hue/saturation wheel with a separate HSV value control."""

import colorsys
import math
import re
import struct

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GObject, Gtk


def _geometry(width, height):
    return width / 2.0, height / 2.0, max(0.0, min(width, height) / 2.0 - 9.0)


def _make_surface(diameter):
    """Rasterize once at full value; drawing applies the current value."""
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, diameter, diameter)
    data, stride = surface.get_data(), surface.get_stride()
    radius = diameter / 2.0
    for y in range(diameter):
        dy = y + 0.5 - radius
        for x in range(diameter):
            dx = x + 0.5 - radius
            distance = math.hypot(dx, dy)
            alpha = max(0.0, min(1.0, radius + 0.5 - distance))
            if alpha == 0:
                continue
            hue = (math.atan2(dy, dx) / math.tau) % 1.0
            rgb = colorsys.hsv_to_rgb(hue, min(1.0, distance / radius), 1.0)
            a = round(alpha * 255)
            r, g, b = (round(channel * a) for channel in rgb)
            struct.pack_into("=I", data, y * stride + x * 4,
                             (a << 24) | (r << 16) | (g << 8) | b)
    surface.mark_dirty()
    return surface


class ColorWheel(Gtk.DrawingArea):
    """Choose hue by angle and saturation by distance from the center.

    ``hue``, ``saturation`` and ``value`` use the range 0–1. Use the setters
    to update them so that the widget redraws and signals remain consistent.
    """

    __gsignals__ = {
        "color-changed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
    }

    def __init__(self):
        super().__init__()
        self.hue, self.saturation, self.value = 0.0, 1.0, 1.0
        self._surface = None
        self._dragging = False
        self.set_size_request(180, 180)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK |
                        Gdk.EventMask.BUTTON_RELEASE_MASK |
                        Gdk.EventMask.POINTER_MOTION_MASK)
        self.connect("draw", self._on_draw)
        self.connect("button-press-event", self._on_press)
        self.connect("button-release-event", self._on_release)
        self.connect("motion-notify-event", self._on_motion)
        self.connect("grab-broken-event", self._end_drag)
        self.connect("unmap", self._end_drag)
        self.get_accessible().set_name("Color wheel")
        self.set_tooltip_text("Click or drag to choose hue and saturation.")

    def color(self):
        rgb = colorsys.hsv_to_rgb(self.hue, self.saturation, self.value)
        return "#" + "".join(f"{round(channel * 255):02x}" for channel in rgb)

    def set_color(self, hex_color, emit=False):
        if not isinstance(hex_color, str) or not re.fullmatch(r"#?[0-9a-fA-F]{6}", hex_color):
            raise ValueError("Color must be six hexadecimal digits, optionally prefixed with #")
        rgb = bytes.fromhex(hex_color.lstrip("#"))
        self.hue, self.saturation, self.value = colorsys.rgb_to_hsv(
            *(channel / 255.0 for channel in rgb))
        self.queue_draw()
        if emit:
            self.emit("color-changed", self.color())

    def set_value(self, value):
        value = float(value)
        if not math.isfinite(value) or not 0.0 <= value <= 1.0:
            raise ValueError("Value must be between 0 and 1")
        self.value = value
        self.queue_draw()
        self.emit("color-changed", self.color())

    def _on_draw(self, widget, context):
        cx, cy, radius = _geometry(self.get_allocated_width(), self.get_allocated_height())
        if radius <= 0:
            return False
        diameter = max(2, min(512, math.ceil(radius * 2)))
        if self._surface is None or self._surface.get_width() != diameter:
            self._surface = _make_surface(diameter)

        context.save()
        context.translate(cx - radius, cy - radius)
        context.scale(2 * radius / diameter, 2 * radius / diameter)
        context.push_group()
        context.set_source_surface(self._surface, 0, 0)
        context.get_source().set_filter(cairo.FILTER_BILINEAR)
        context.paint()
        # ATOP preserves the disk's alpha while scaling its RGB by value.
        context.set_operator(cairo.OPERATOR_ATOP)
        context.set_source_rgba(0, 0, 0, 1.0 - self.value)
        context.paint()
        context.pop_group_to_source()
        context.set_operator(cairo.OPERATOR_OVER)
        context.paint()
        context.restore()

        angle = self.hue * math.tau
        x = cx + math.cos(angle) * radius * self.saturation
        y = cy + math.sin(angle) * radius * self.saturation
        context.save()
        context.arc(x, y, 5.5, 0, math.tau)
        context.set_source_rgb(0, 0, 0)
        context.set_line_width(3)
        context.stroke_preserve()
        context.set_source_rgb(1, 1, 1)
        context.set_line_width(1.5)
        context.stroke()
        context.restore()
        return False

    def _choose(self, x, y):
        cx, cy, radius = _geometry(self.get_allocated_width(), self.get_allocated_height())
        if radius <= 0:
            return
        dx, dy = x - cx, y - cy
        distance = math.hypot(dx, dy)
        if distance > 0:
            self.hue = (math.atan2(dy, dx) / math.tau) % 1.0
        self.saturation = min(1.0, distance / radius)
        self.queue_draw()
        self.emit("color-changed", self.color())

    def _on_press(self, widget, event):
        if event.button != 1:
            return False
        cx, cy, radius = _geometry(self.get_allocated_width(), self.get_allocated_height())
        if radius <= 0 or math.hypot(event.x - cx, event.y - cy) > radius:
            return False
        self._dragging = True
        self._choose(event.x, event.y)
        return True

    def _on_motion(self, widget, event):
        if not self._dragging:
            return False
        if not event.state & Gdk.ModifierType.BUTTON1_MASK:
            self._dragging = False
            return False
        self._choose(event.x, event.y)
        return True

    def _on_release(self, widget, event):
        if event.button != 1 or not self._dragging:
            return False
        self._choose(event.x, event.y)
        self._dragging = False
        return True

    def _end_drag(self, *_):
        self._dragging = False
        return False
