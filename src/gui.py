#!/usr/bin/python3
"""Local design editor for the Area-51 case lights; hardware actions are explicit."""
import colorsys
import copy
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, GObject, Gtk

from color_wheel import ColorWheel
from photo_map import PhotoMapPanel
from scenes import ZONE_COUNT, from_saved, normalize_scene, compile_scene, animation_group_count
from themes import THEME_DIR, ensure_library, list_themes, load_theme, save_theme
from telemetry import UsageSampler, UsageFilter, adapt_scene
from zone_controls import ZonesDialog
from paths import STATE_DIR

TRANSPORT = Path(__file__).resolve().with_name("case_lights.py")
SAVED_STATE = STATE_DIR / "last-applied.json"
NAMES_FILE = STATE_DIR / "light-names.json"
PURPLE = "#8000ff"
LOOP_ORDER = list(range(0, 96, 2)) + list(range(95, 0, -2)) + list(range(96, 101))


def default_scene():
    return {"version": 1, "colors": [PURPLE] * ZONE_COUNT,
            "brightness": 60, "effect": "static", "period_ms": 12000}


def read_json(path):
    with Path(path).open("rb") as stream:
        data = stream.read(256001)
    if len(data) > 256000:
        raise ValueError("This design file is too large.")
    try:
        return json.loads(data.decode("utf-8"))
    except RecursionError as error:
        raise ValueError("This design contains too many nested objects.") from error


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="." + path.name + "-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def read_names():
    if not NAMES_FILE.exists():
        return {}
    return normalize_scene({**default_scene(), "names": read_json(NAMES_FILE)})["names"]


def pattern_colors(pattern, first=PURPLE, second="#00bfff"):
    """Quantized previews fit the controller's native animation group budget."""
    if pattern == "purple":
        return [PURPLE] * ZONE_COUNT
    if pattern == "alternating":
        palette = [first, second]
    elif pattern == "rainbow":
        palette = ["#" + "".join(f"{round(c * 255):02x}" for c in
                   colorsys.hsv_to_rgb(i / 7, 1, 1)) for i in range(7)]
    elif pattern == "gradient":
        a, b = bytes.fromhex(first[1:]), bytes.fromhex(second[1:])
        palette = ["#" + "".join(f"{round(x + (y-x)*i/7):02x}" for x, y in zip(a, b))
                   for i in range(8)]
    else:
        raise ValueError("Choose a pattern.")
    colors = [PURPLE] * ZONE_COUNT
    for position, zone in enumerate(LOOP_ORDER):
        index = position % 2 if pattern == "alternating" else min(
            len(palette)-1, position * len(palette) // ZONE_COUNT)
        colors[zone] = palette[index]
    return colors


def json_reply(text):
    try:
        value = json.loads(text or "")
        return value if isinstance(value, dict) else {}
    except (ValueError, TypeError):
        return {}


class LightMap(Gtk.DrawingArea):
    """Numbered, folded approximation of the front loop; extra IDs stay unnamed."""
    __gsignals__ = {"selection-changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self):
        super().__init__()
        self.colors = [PURPLE] * ZONE_COUNT
        self.names = {}
        self.selected = {0}
        self.rectangles = []
        self.set_size_request(320, 320)
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.set_has_tooltip(True)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.connect("draw", self.draw)
        self.connect("button-press-event", self.clicked)
        self.connect("query-tooltip", self.tooltip)
        self.get_accessible().set_name("101 numbered case lights; Control-click selects multiple lights")

    def draw(self, _, cr):
        width, height = self.get_allocated_width(), self.get_allocated_height()
        cr.set_source_rgb(.10, .11, .15)
        cr.paint()
        margin, gap, middle = 12, 5, 28
        cell_width = (width - 2 * margin - middle - 6 * gap) / 8
        cell_height = max(15, min(31, (height - 100) / 12 - gap))
        cr.select_font_face("Sans", 0, 0)
        cr.set_font_size(11)
        cr.set_source_rgb(.80, .82, .90)
        cr.move_to(margin, 17)
        cr.show_text("EVEN IDs" if width < 550 else "EVEN IDs · left side, downward")
        right = margin + 4 * cell_width + 3 * gap + middle
        cr.move_to(right, 17)
        cr.show_text("ODD IDs" if width < 550 else "ODD IDs · right side, upward")
        self.rectangles = []
        for origin, ids in ((margin, range(0, 96, 2)), (right, range(95, 0, -2))):
            for index, zone in enumerate(ids):
                row, column = divmod(index, 4)
                self.rectangles.append((zone, origin + column * (cell_width + gap),
                                        28 + row * (cell_height + gap), cell_width, cell_height))
        extra_y = 28 + 12 * (cell_height + gap) + 20
        cr.set_source_rgb(.80, .82, .90)
        cr.move_to(margin, extra_y - 7)
        cr.show_text("LEDs 96–100" if width < 550 else "EXTRA FIXTURES · identify and name these by number")
        extra_width = (width - 2 * margin - 4 * gap) / 5
        for index, zone in enumerate(range(96, 101)):
            self.rectangles.append((zone, margin + index * (extra_width + gap),
                                    extra_y, extra_width, 27))
        cr.select_font_face("Sans", 0, 1)
        cr.set_font_size(11)
        for zone, x, y, w, h in self.rectangles:
            rgb = [c / 255 for c in bytes.fromhex(self.colors[zone][1:])]
            cr.set_source_rgb(*rgb)
            cr.rectangle(x, y, w, h)
            cr.fill()
            cr.set_source_rgb(*((1, 1, 1) if zone in self.selected else (.24, .26, .32)))
            cr.set_line_width(3 if zone in self.selected else 1)
            cr.rectangle(x + 1.5, y + 1.5, w - 3, h - 3)
            cr.stroke()
            contrast = 0 if sum(c * weight for c, weight in zip(rgb, (.2126, .7152, .0722))) > .55 else 1
            cr.set_source_rgb(contrast, contrast, contrast)
            text = str(zone)
            ext = cr.text_extents(text)
            cr.move_to(x + (w - ext[2]) / 2 - ext[0], y + (h - ext[3]) / 2 - ext[1])
            cr.show_text(text)
        return False

    def zone_at(self, x, y):
        return next((zone for zone, left, top, w, h in self.rectangles
                     if left <= x <= left + w and top <= y <= top + h), None)

    def clicked(self, _, event):
        if event.button != 1:
            return False
        zone = self.zone_at(event.x, event.y)
        if zone is None:
            return False
        if event.state & Gdk.ModifierType.CONTROL_MASK:
            self.selected.symmetric_difference_update({zone})
        else:
            self.selected = {zone}
        self.queue_draw()
        self.emit("selection-changed")
        return True

    def tooltip(self, _, x, y, keyboard, tooltip):
        zone = self.zone_at(x, y)
        if keyboard or zone is None:
            return False
        name = self.names.get(str(zone)) or "Unnamed light"
        tooltip.set_text(f"LED {zone} · {name}\n{self.colors[zone].upper()} · Ctrl-click to select several")
        return True


class ThemeLibrary(Gtk.Dialog):
    """Browse local themes without changing the draft or hardware automatically."""
    def __init__(self, parent):
        super().__init__(title="Lighting themes", transient_for=parent, modal=True)
        self.set_default_size(640, 480)
        self.add_button("Close", Gtk.ResponseType.CLOSE)
        self.load_button = self.add_button("Load into draft", Gtk.ResponseType.OK)
        self.load_button.get_style_context().add_class("suggested-action")
        self.preview_colors = []
        content = self.get_content_area()
        content.set_spacing(10)
        content.set_border_width(14)
        content.pack_start(parent.label(str(THEME_DIR)), False, False, 0)
        toolbar = Gtk.Box(spacing=8)
        toolbar.pack_start(parent.button("Save current as theme…", lambda _: self.save_current(parent)),
                           True, True, 0)
        toolbar.pack_start(parent.button("Open folder", self.open_folder), False, False, 0)
        toolbar.pack_start(parent.button("Refresh", lambda _: self.refresh()), False, False, 0)
        content.pack_start(toolbar, False, False, 0)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_min_content_height(200)
        self.theme_list = Gtk.ListBox()
        self.theme_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.theme_list.connect("row-selected", self.selected_changed)
        scroll.add(self.theme_list)
        content.pack_start(scroll, True, True, 0)
        self.description = parent.label("Select a theme to preview its colors.")
        self.description.set_max_width_chars(70)
        content.pack_start(self.description, False, False, 0)
        self.preview = Gtk.DrawingArea()
        self.preview.set_size_request(-1, 28)
        self.preview.connect("draw", self.draw_preview)
        content.pack_start(self.preview, False, False, 0)
        self.message = parent.label("Loading changes the draft only. Your light names are kept.")
        self.message.get_style_context().add_class("dim-label")
        self.message.set_max_width_chars(70)
        content.pack_start(self.message, False, False, 0)
        self.refresh()

    def refresh(self, selected_path=None):
        for row in self.theme_list.get_children():
            self.theme_list.remove(row)
        try:
            ensure_library()
            items = list_themes()
            for item in items:
                row = Gtk.ListBoxRow()
                row.theme = item
                label = Gtk.Label(label=item["name"], xalign=0, margin=8)
                label.set_line_wrap(True)
                if Path(item["path"]).stem != item["name"]:
                    label.set_text(item["name"] + " · " + Path(item["path"]).name)
                row.add(label)
                row.set_tooltip_text(str(item["path"]))
                self.theme_list.add(row)
                if selected_path is not None and Path(item["path"]) == Path(selected_path):
                    self.theme_list.select_row(row)
            self.theme_list.show_all()
            if self.theme_list.get_selected_row() is None and items:
                self.theme_list.select_row(self.theme_list.get_row_at_index(0))
            self.message.set_text("Loading changes the draft only. Your light names are kept." if items else
                                  "No themes yet. Save the current draft to start your collection.")
        except (OSError, ValueError, TypeError) as error:
            self.message.set_text("Could not read the theme library. " + str(error)[:220])
        self.selected_changed()

    def selected_changed(self, *_):
        row = self.theme_list.get_selected_row()
        self.load_button.set_sensitive(row is not None)
        self.preview_colors = list(row.theme["scene"]["colors"]) if row else []
        if row:
            scene = row.theme["scene"]
            effect = {"static": "Solid", "breathe": "Breathe", "cycle": "Color cycle",
                      "fire": "Living fire", "heartbeat": "Heartbeat"}.get(scene["effect"], scene["effect"])
            detail = f"{scene['brightness']}% brightness · {effect}"
            if scene.get('zones'):
                detail += f" · {len(scene['zones'])} zones"
            self.description.set_text((row.theme.get("description", "") + "\n" + detail).strip())
        else:
            self.description.set_text("Select a theme to preview its colors.")
        self.preview.queue_draw()

    def draw_preview(self, widget, cr):
        width, height = widget.get_allocated_width(), widget.get_allocated_height()
        for index, color in enumerate(self.preview_colors):
            cr.set_source_rgb(*(value / 255 for value in bytes.fromhex(color[1:])))
            cr.rectangle(index * width / 101, 0, width / 101 + 1, height)
            cr.fill()
        return False

    def save_current(self, parent):
        path = parent.save_current_theme(self)
        if path is not None:
            self.refresh(path)
            self.message.set_text(f"Saved {path.name}. The case lighting has not changed.")

    def open_folder(self, *_):
        try:
            ensure_library()
            Gio.AppInfo.launch_default_for_uri(THEME_DIR.as_uri(), None)
        except (OSError, ValueError, GLib.Error) as error:
            self.message.set_text("Could not open the themes folder. " + str(error)[:220])


class LightsWindow(Gtk.Window):
    def __init__(self):
        super().__init__(title="Area-51 Lighting Studio")
        self.set_default_size(1500, 920)
        self.set_size_request(1180, 690)
        self.alive, self.loading = True, True
        self.process, self.command_file, self.timeout_id = None, None, None
        self.timed_out = False
        self.colors, self.names = [PURPLE] * ZONE_COUNT, {}
        self.zones, self.zone_window = [], None
        self.activity_active, self.usage_pending = False, False
        self.usage_timer, self.usage_epoch = None, 0
        self.usage_sampler, self.usage_filter = UsageSampler(), UsageFilter()
        self.activity_base, self.activity_last_scene = None, None
        self.activity_last_write = 0.0
        self.editors = []
        self.connect("delete-event", self.close_requested)
        self.connect("destroy", self.close)

        header = Gtk.HeaderBar(title="Area-51 Lighting Studio",
                               subtitle="Design locally · Apply when ready")
        header.set_show_close_button(True)
        self.set_titlebar(header)
        for title, callback in (("Zones", self.show_zones), ("Themes", self.show_themes), ("Open design", self.open_design),
                                ("Save design file", self.save_design)):
            button = self.button(title, callback)
            header.pack_end(button) if title.startswith("Save") else header.pack_start(button)
            self.editors.append(button)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=14)
        self.add(outer)
        body = Gtk.Box(spacing=18)
        outer.pack_start(body, True, True, 0)
        paint = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        paint.set_size_request(240, -1)
        body.pack_start(paint, False, False, 0)
        self.editors.append(paint)
        paint.pack_start(self.label("PAINT COLOR"), False, False, 0)
        self.wheel = ColorWheel()
        self.wheel.set_color(PURPLE)
        self.wheel.connect("color-changed", self.wheel_changed)
        paint.pack_start(self.wheel, False, False, 0)
        value_row = Gtk.Box(spacing=8)
        value_row.pack_start(self.label("Value"), False, False, 0)
        self.value = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.value.set_digits(0)
        self.value.set_value(100)
        self.value.set_value_pos(Gtk.PositionType.RIGHT)
        self.value.connect("value-changed", self.value_changed)
        value_row.pack_start(self.value, True, True, 0)
        paint.pack_start(value_row, False, False, 0)
        self.hex_entry = Gtk.Entry()
        self.hex_entry.set_max_length(7)
        self.hex_entry.set_text(PURPLE.upper())
        self.hex_entry.set_placeholder_text("#8000FF")
        self.hex_entry.set_tooltip_text("Exact paint color, such as #8000FF")
        self.hex_entry.connect("activate", self.hex_changed)
        self.hex_entry.connect("focus-out-event", self.hex_changed)
        paint.pack_start(self.hex_entry, False, False, 0)
        paint_buttons = Gtk.Box(spacing=6, homogeneous=True)
        paint_buttons.pack_start(self.button("Paint selected", self.paint_selected), True, True, 0)
        paint_buttons.pack_start(self.button("Fill all", self.fill_all), True, True, 0)
        paint.pack_start(paint_buttons, False, False, 0)
        paint.pack_start(Gtk.Separator(), False, False, 7)
        paint.pack_start(self.label("PATTERN PREVIEW"), False, False, 0)
        second_row = Gtk.Box(spacing=8)
        second_row.pack_start(self.label("Second color"), True, True, 0)
        self.second_color = Gtk.ColorButton()
        self.second_color.set_use_alpha(False)
        self.second_color.set_title("Second pattern color")
        rgba = Gdk.RGBA()
        rgba.parse("#00bfff")
        self.second_color.set_rgba(rgba)
        second_row.pack_start(self.second_color, False, False, 0)
        paint.pack_start(second_row, False, False, 0)
        pattern_row = Gtk.Box(spacing=6)
        self.pattern = Gtk.ComboBoxText()
        for key, title in (("purple", "Purple"), ("rainbow", "Rainbow"),
                           ("alternating", "Alternating"), ("gradient", "Gradient")):
            self.pattern.append(key, title)
        self.pattern.set_active_id("rainbow")
        pattern_row.pack_start(self.pattern, True, True, 0)
        pattern_row.pack_start(self.button("Preview", self.preview_pattern), False, False, 0)
        paint.pack_start(pattern_row, False, False, 0)
        hint = self.label("Paint and patterns change the preview.\nPress Apply draft to change the case.")
        hint.get_style_context().add_class("dim-label")
        hint.set_max_width_chars(29)
        paint.pack_start(hint, False, False, 4)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        body.pack_start(right, True, True, 0)
        self.editors.append(right)
        selects = Gtk.Box(spacing=6)
        selects.pack_start(self.label("SELECT"), False, False, 4)
        for title, ids in (("All", range(101)), ("Front 0–95", range(96)),
                           ("Extras 96–100", range(96, 101)), ("Clear", ())):
            selects.pack_start(self.button(title, lambda _, ids=tuple(ids): self.select(ids)),
                               False, False, 0)
        right.pack_start(selects, False, False, 0)
        self.light_map = LightMap()
        self.light_map.connect("selection-changed", self.selection_changed)
        self.numbered_pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.numbered_pane.pack_start(self.label("NUMBERED LIGHTS"), False, False, 0)
        self.numbered_pane.pack_start(self.light_map, True, True, 0)
        self.photo_map = PhotoMapPanel(self.select)
        photo_pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        photo_pane.pack_start(self.label("CASE PHOTO"), False, False, 0)
        photo_pane.pack_start(self.photo_map, True, True, 0)
        self.map_split = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.map_split.set_wide_handle(True)
        self.map_split.pack1(self.numbered_pane, resize=False, shrink=False)
        self.map_split.pack2(photo_pane, resize=True, shrink=False)
        self.map_split.set_position(340)
        right.pack_start(self.map_split, True, True, 0)
        map_hint = self.label("Click a numbered light, Identify it below, then Tag selected on the photo. Drag the divider to resize the views.")
        map_hint.get_style_context().add_class("dim-label")
        right.pack_start(map_hint, False, False, 0)
        self.selection_label = self.label("")
        right.pack_start(self.selection_label, False, False, 0)
        name_row = Gtk.Box(spacing=8)
        self.name_entry = Gtk.Entry()
        self.name_entry.set_placeholder_text("Name this light's location")
        self.name_entry.set_max_length(80)
        self.name_entry.connect("activate", self.rename_light)
        self.rename_button = self.button("Save name", self.rename_light)
        name_row.pack_start(self.name_entry, True, True, 0)
        name_row.pack_start(self.rename_button, False, False, 0)
        right.pack_start(name_row, False, False, 0)
        identify_row = Gtk.Box(spacing=8)
        self.identify_button = self.button("Identify selected", self.identify)
        self.identify_button.set_tooltip_text("Temporarily light one LED white and turn the others off.")
        identify_row.pack_start(self.identify_button, True, True, 0)
        identify_row.pack_start(self.button("Restore lighting", lambda _: self.command(["restore"], "restore")),
                                True, True, 0)
        right.pack_start(identify_row, False, False, 0)

        outer.pack_start(Gtk.Separator(), False, False, 0)
        settings = Gtk.Box(spacing=12)
        self.editors.append(settings)
        outer.pack_start(settings, False, False, 0)
        settings.pack_start(self.label("Case brightness"), False, False, 0)
        self.brightness = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.brightness.set_size_request(160, -1)
        self.brightness.set_digits(0)
        self.brightness.set_value(60)
        self.brightness.set_value_pos(Gtk.PositionType.RIGHT)
        self.brightness.connect("value-changed", self.draft_changed)
        settings.pack_start(self.brightness, True, True, 0)
        settings.pack_start(self.label("Effect"), False, False, 0)
        self.effect = Gtk.ComboBoxText()
        for key, title in (("static", "Solid"), ("breathe", "Breathe"), ("cycle", "Color cycle"),
                           ("fire", "Living fire"), ("heartbeat", "Heartbeat")):
            self.effect.append(key, title)
        self.effect.set_active_id("static")
        self.effect.connect("changed", self.effect_changed)
        settings.pack_start(self.effect, False, False, 0)
        settings.pack_start(self.label("Cycle time (s)"), False, False, 0)
        self.period = Gtk.SpinButton.new_with_range(2, 20, .25)
        self.period.set_digits(2)
        self.period.set_value(12)
        self.period.connect("value-changed", self.draft_changed)
        self.period.set_tooltip_text("Time for one complete animation cycle; the controller moves in steps.")
        settings.pack_start(self.period, False, False, 0)

        activity_row = Gtk.Box(spacing=10)
        self.usage_label = self.label("CPU/GPU activity: not sampling")
        self.usage_label.set_max_width_chars(70)
        activity_row.pack_start(self.usage_label, True, True, 0)
        self.usage_check = self.button("Check usage", self.sample_usage)
        activity_row.pack_start(self.usage_check, False, False, 0)
        self.activity_button = self.button("Start activity", self.toggle_activity)
        self.activity_button.set_tooltip_text("Follow CPU/GPU sources chosen in Zones while this window is open. Lighting updates at most every 15 seconds.")
        activity_row.pack_start(self.activity_button, False, False, 0)
        outer.pack_start(activity_row, False, False, 0)

        footer = Gtk.Box(spacing=12)
        outer.pack_start(footer, False, False, 0)
        messages = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        self.status = self.label("Ready to edit. Changes stay in the draft until Apply.")
        self.status.set_max_width_chars(88)
        self.saved = self.label("")
        self.saved.get_style_context().add_class("dim-label")
        messages.pack_start(self.status, False, False, 0)
        messages.pack_start(self.saved, False, False, 0)
        footer.pack_start(messages, True, True, 0)
        self.off_button = self.button("Off", lambda _: self.command(["off"], "off"))
        self.apply_button = self.button("Apply draft", self.apply_scene)
        self.apply_button.get_style_context().add_class("suggested-action")
        footer.pack_end(self.apply_button, False, False, 0)
        footer.pack_end(self.off_button, False, False, 0)
        self.editors.extend((self.off_button, self.apply_button))
        self.load_initial()
        self.loading = False
        self.refresh()

    @staticmethod
    def label(text):
        label = Gtk.Label(label=text, xalign=0)
        label.set_line_wrap(True)
        return label

    @staticmethod
    def button(text, callback):
        button = Gtk.Button(label=text)
        button.connect("clicked", callback)
        return button

    def current_scene(self):
        return normalize_scene({"version": 1, "colors": list(self.colors),
                                "brightness": round(self.brightness.get_value()),
                                "effect": self.effect.get_active_id(),
                                "period_ms": round(self.period.get_value() * 1000),
                                "names": dict(self.names), "zones": copy.deepcopy(self.zones)})

    def set_scene(self, scene):
        scene = normalize_scene(scene)
        was_loading = self.loading
        if not was_loading:
            self.stop_activity()
        self.loading = True
        self.colors = list(scene["colors"])
        self.zones = copy.deepcopy(scene.get('zones', []))
        self.brightness.set_value(scene["brightness"])
        self.effect.set_active_id(scene["effect"])
        self.period.set_value(scene["period_ms"] / 1000)
        self.loading = was_loading
        if not was_loading:
            self.save_editor_draft()
        if self.zone_window is not None:
            self.zone_window.refresh_zones()

    def save_editor_draft(self):
        """Persist editable settings separately from the actual last-applied state."""
        try:
            atomic_json(STATE_DIR / 'editor-draft.json', self.current_scene())
        except (OSError, ValueError, TypeError) as error:
            self.status.set_text("Draft could not be saved locally. " + str(error)[:180])
            return False
        return True

    def show_zones(self, *_):
        if self.process is not None:
            return
        if self.zone_window is None:
            self.zone_window = ZonesDialog(self)
            self.zone_window.connect('destroy', self.zone_window_closed)
        self.zone_window.show_all()
        self.zone_window.present()

    def zone_window_closed(self, *_):
        self.zone_window = None

    def set_zone_draft(self, zones):
        if self.process is not None or not self.alive:
            raise ValueError('Wait until the current lighting command finishes')
        candidate = normalize_scene({**self.current_scene(), 'zones': zones})
        compile_scene(candidate)
        atomic_json(STATE_DIR / 'editor-draft.json', candidate)
        self.stop_activity()
        self.zones = copy.deepcopy(candidate.get('zones', []))
        self.refresh()
        self.status.set_text('Zones saved in the draft. Apply draft sends their effects to the case.')

    def paint_zone_purple(self, leds):
        if self.process is not None or not self.alive:
            raise ValueError('Wait until the current lighting command finishes')
        if any(type(led) is not int or not 0 <= led < 101 for led in leds):
            raise ValueError('Choose valid numbered lights')
        for led in leds:
            self.colors[led] = PURPLE
        self.refresh()
        self.draft_changed()

    def load_initial(self):
        try:
            self.names = read_names()
        except (OSError, ValueError, TypeError):
            self.status.set_text("Saved light names could not be read. Your lighting draft is still available.")
        try:
            scene = from_saved(read_json(SAVED_STATE))
            if not NAMES_FILE.exists():
                self.names = dict(scene.get("names", {}))
            # Off should not make the next editing session start with black paint.
            if scene["brightness"] and any(color != "#000000" for color in scene["colors"]):
                self.set_scene(scene)
        except (OSError, ValueError, TypeError):
            pass
        draft = STATE_DIR / 'editor-draft.json'
        if draft.exists():
            try:
                self.set_scene(normalize_scene(read_json(draft)))
            except (OSError, ValueError, TypeError):
                self.status.set_text('Saved draft could not be read; the original file was kept.')
        self.update_saved_label()

    def update_saved_label(self):
        try:
            scene = from_saved(read_json(SAVED_STATE))
            if not scene["brightness"] or not any(c != "#000000" for c in scene["colors"]):
                detail = "Off"
            else:
                effect = {"static": "solid", "breathe": "breathe", "cycle": "color cycle",
                          "fire": "living fire", "heartbeat": "heartbeat"}[scene["effect"]]
                detail = f"{len(set(scene['colors']))} colors · {scene['brightness']}% · {effect}"
                if scene.get('zones'):
                    detail += f" · {len(scene['zones'])} zones"
            self.saved.set_text("Last applied (saved locally): " + detail)
        except (OSError, ValueError, TypeError):
            self.saved.set_text("No saved applied design yet.")

    def refresh(self):
        self.light_map.colors = list(self.colors)
        self.light_map.names = dict(self.names)
        self.light_map.queue_draw()
        self.selection_changed()
        self.period.set_sensitive(self.process is None and self.effect.get_active_id() != "static")

    def draft_changed(self, *_):
        if not self.loading:
            self.stop_activity()
            if not self.save_editor_draft():
                return
            message = "Draft saved locally. Press Apply draft to update the lights."
            if animation_group_count(self.current_scene()) > 13:
                message = "Use fewer colors for animation; Solid supports every light independently."
            self.status.set_text(message)

    def effect_changed(self, *_):
        self.period.set_sensitive(self.effect.get_active_id() != "static")
        self.draft_changed()

    def wheel_changed(self, _, color):
        self.hex_entry.set_text(color.upper())
        self.hex_entry.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, None)

    def value_changed(self, *_):
        self.wheel.set_value(self.value.get_value() / 100)

    def read_paint_color(self):
        text = self.hex_entry.get_text().strip()
        if not text.startswith("#"):
            text = "#" + text
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", text):
            self.hex_entry.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, "dialog-warning-symbolic")
            raise ValueError("Enter a six-digit paint color, such as #8000FF.")
        # Re-parsing black would erase the remembered hue and saturation.
        if text.lower() != self.wheel.color():
            self.wheel.set_color(text)
        self.value.set_value(self.wheel.value * 100)
        self.hex_entry.set_text(text.upper())
        self.hex_entry.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, None)
        return text.lower()

    def hex_changed(self, *_):
        try:
            self.read_paint_color()
        except ValueError as error:
            self.status.set_text(str(error))
        return False

    def select(self, ids):
        self.light_map.selected = set(ids)
        self.light_map.queue_draw()
        self.selection_changed()

    def selection_changed(self, *_):
        ids = sorted(self.light_map.selected)
        self.photo_map.set_state(self.colors, self.names, set(ids))
        single = len(ids) == 1
        if single:
            zone = ids[0]
            name = self.names.get(str(zone), "")
            self.selection_label.set_text(f"LED {zone} · {name or 'Unnamed'} · {self.colors[zone].upper()}")
            self.name_entry.set_text(name)
        else:
            detail = ", ".join(map(str, ids[:12])) + ("…" if len(ids) > 12 else "")
            self.selection_label.set_text(f"{len(ids)} lights selected" + (f" · {detail}" if ids else ""))
            self.name_entry.set_text("")
        for control in (self.name_entry, self.rename_button, self.identify_button):
            control.set_sensitive(single and self.process is None)

    def rename_light(self, *_):
        if self.process is not None or len(self.light_map.selected) != 1:
            return
        zone = next(iter(self.light_map.selected))
        name = self.name_entry.get_text().strip()
        try:
            names = read_names() if NAMES_FILE.exists() else dict(self.names)
            if name:
                names[str(zone)] = name
            else:
                names.pop(str(zone), None)
            normalize_scene({**default_scene(), "names": names})
            atomic_json(NAMES_FILE, names)
            self.names = names
            self.refresh()
            self.status.set_text(f"LED {zone} name saved." if name else f"LED {zone} name cleared.")
        except (OSError, ValueError, TypeError) as error:
            self.status.set_text("Could not save the light name. " + str(error)[:220])

    def paint_selected(self, *_):
        if not self.light_map.selected:
            self.status.set_text("Select one or more numbered lights first.")
            return
        try:
            color = self.read_paint_color()
        except ValueError as error:
            self.status.set_text(str(error))
            return
        for zone in self.light_map.selected:
            self.colors[zone] = color
        self.refresh()
        self.draft_changed()

    def fill_all(self, *_):
        try:
            self.colors = [self.read_paint_color()] * ZONE_COUNT
        except ValueError as error:
            self.status.set_text(str(error))
            return
        self.refresh()
        self.draft_changed()

    def preview_pattern(self, *_):
        try:
            first = self.read_paint_color()
            rgba = self.second_color.get_rgba()
            second = "#" + "".join(f"{round(channel * 255):02x}" for channel in
                                    (rgba.red, rgba.green, rgba.blue))
            self.colors = pattern_colors(self.pattern.get_active_id(), first, second)
        except ValueError as error:
            self.status.set_text(str(error))
            return
        self.refresh()
        self.draft_changed()

    def choose_file(self, save):
        action = Gtk.FileChooserAction.SAVE if save else Gtk.FileChooserAction.OPEN
        dialog = Gtk.FileChooserDialog(title="Save lighting design" if save else "Open lighting design",
                                       transient_for=self, action=action)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL,
                           "Save" if save else "Open", Gtk.ResponseType.OK)
        file_filter = Gtk.FileFilter()
        file_filter.set_name("Lighting designs (*.json)")
        file_filter.add_pattern("*.json")
        dialog.add_filter(file_filter)
        try:
            ensure_library()
            dialog.set_current_folder(str(THEME_DIR))
        except (OSError, ValueError) as error:
            self.status.set_text("Could not open the themes folder. Choose another folder. " + str(error)[:160])
        if save:
            dialog.set_do_overwrite_confirmation(True)
            dialog.set_current_name("Area-51-design.json")
        response = dialog.run()
        filename = dialog.get_filename() if response == Gtk.ResponseType.OK else None
        dialog.destroy()
        return Path(filename) if filename else None

    def show_themes(self, *_):
        if self.process is not None:
            return
        dialog = ThemeLibrary(self)
        dialog.show_all()
        while dialog.run() == Gtk.ResponseType.OK:
            row = dialog.theme_list.get_selected_row()
            if row is not None and self.load_theme_into_draft(row.theme["path"]):
                break
            dialog.message.set_text(self.status.get_text())
        dialog.destroy()

    def load_theme_into_draft(self, path):
        try:
            scene = load_theme(path)
            names = read_names() if NAMES_FILE.exists() else dict(self.names)
            self.set_scene(scene)
            self.names = names
            self.refresh()
            self.status.set_text(f"Loaded {Path(path).stem} into the draft. Names kept; press Apply draft to use it.")
            return True
        except (OSError, ValueError, TypeError) as error:
            self.status.set_text("Could not load this theme. " + str(error)[:220])
            return False

    def save_current_theme(self, parent):
        dialog = Gtk.Dialog(title="Save current as theme", transient_for=parent, modal=True)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save theme", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        content = dialog.get_content_area()
        content.set_border_width(14)
        content.set_spacing(8)
        name, description = Gtk.Entry(), Gtk.Entry()
        name.set_placeholder_text("Theme name")
        name.set_max_length(80)
        name.set_activates_default(True)
        description.set_placeholder_text("Description (optional)")
        description.set_max_length(240)
        content.pack_start(name, False, False, 0)
        content.pack_start(description, False, False, 0)
        message = self.label("Saves this draft with its light names. Existing themes are kept.")
        message.set_max_width_chars(55)
        content.pack_start(message, False, False, 0)
        dialog.show_all()
        path = None
        while dialog.run() == Gtk.ResponseType.OK:
            try:
                if not name.get_text().strip():
                    raise ValueError("Give this theme a name first.")
                path = save_theme(name.get_text().strip(), self.current_scene(), description.get_text().strip())
                self.status.set_text(f"Theme saved as {path.name}.")
                break
            except (OSError, ValueError, TypeError) as error:
                message.set_text("Could not save this theme. " + str(error)[:220])
        dialog.destroy()
        return path

    def save_design(self, *_):
        path = self.choose_file(True)
        if path is None:
            return
        try:
            atomic_json(path, self.current_scene())
            self.status.set_text(f"Design saved as {path.name}. The case lighting has not changed.")
        except (OSError, ValueError, TypeError) as error:
            self.status.set_text("Could not save the design. " + str(error)[:220])

    def open_design(self, *_):
        path = self.choose_file(False)
        if path is None:
            return
        try:
            scene = normalize_scene(read_json(path))
            if scene["names"]:
                names = read_names() if NAMES_FILE.exists() else dict(self.names)
                names.update(scene["names"])
                atomic_json(NAMES_FILE, names)
                self.names = names
            self.set_scene(scene)
            self.refresh()
            self.status.set_text(f"Loaded {path.name} into the draft. Press Apply draft to update the lights.")
        except (OSError, ValueError, TypeError) as error:
            self.status.set_text("Could not open this design. " + str(error)[:220])

    def apply_scene(self, *_):
        if self.process is not None:
            return
        self.stop_activity()
        self.apply_snapshot(self.current_scene(), "scene")

    def apply_snapshot(self, scene, action):
        if self.process is not None or not self.alive:
            return False
        try:
            scene = normalize_scene(scene)
            compile_scene(scene)
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            fd, filename = tempfile.mkstemp(prefix="draft-", suffix=".json", dir=STATE_DIR)
            self.command_file = Path(filename)
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(scene, stream, ensure_ascii=False)
                stream.flush()
                os.fsync(stream.fileno())
            return self.command(["scene", "--file", filename], action)
        except (OSError, ValueError, TypeError) as error:
            self.cleanup_command_file()
            if action == "activity":
                self.stop_activity()
            self.status.set_text("Could not apply the draft. " + str(error)[:300])
            return False

    def toggle_activity(self, *_):
        if self.activity_active:
            self.stop_activity()
            self.status.set_text("Activity stopped; any update already underway will finish. The last effect keeps running. Apply draft restores the configured rhythm.")
            return
        if self.process is not None or not self.alive:
            return
        try:
            scene = self.current_scene()
            if not any(zone['source'] != 'fixed' for zone in scene.get('zones', [])):
                raise ValueError('Choose a CPU or GPU source in Zones first, then save that zone to the draft.')
            compile_scene(scene)
            if not self.save_editor_draft():
                return
        except (ValueError, TypeError) as error:
            self.status.set_text(str(error))
            return
        self.usage_epoch += 1
        self.usage_filter.reset()
        self.usage_sampler = UsageSampler()
        self.activity_base = copy.deepcopy(scene)
        self.activity_last_scene = None
        self.activity_active = True
        self.activity_button.set_label('Stop activity')
        self.status.set_text('Following CPU/GPU zone sources. Lighting changes at most once every 15 seconds.')
        self.usage_timer = GLib.timeout_add_seconds(3, self.activity_tick)
        self.sample_usage()

    def stop_activity(self):
        if not self.activity_active:
            return
        self.activity_active = False
        self.usage_epoch += 1
        if self.usage_timer is not None:
            GLib.source_remove(self.usage_timer)
            self.usage_timer = None
        if self.alive:
            self.activity_button.set_label('Start activity')
            self.activity_button.set_sensitive(self.process is None)
            self.usage_label.set_text('CPU/GPU activity: stopped')

    def activity_tick(self):
        if not self.alive or not self.activity_active:
            self.usage_timer = None
            return False
        self.sample_usage()
        return True

    def sample_usage(self, *_):
        if self.usage_pending or not self.alive:
            return
        self.usage_pending = True
        self.usage_check.set_sensitive(False)
        epoch, sampler = self.usage_epoch, self.usage_sampler

        def collect():
            try:
                readings = sampler.sample()
            except Exception as error:
                readings = {'cpu': None, 'gpu': None, 'gpu_name': None,
                            'errors': ['Usage reading failed: ' + str(error)[:160]]}
            GLib.idle_add(self.usage_ready, epoch, readings)

        threading.Thread(target=collect, name='area51-usage', daemon=True).start()

    def usage_ready(self, epoch, readings):
        self.usage_pending = False
        if not self.alive:
            return False
        self.usage_check.set_sensitive(True)
        if epoch != self.usage_epoch:
            return False
        filtered = self.usage_filter.update(readings) if self.activity_active else readings
        def percentage(key):
            value = filtered.get(key)
            return 'unavailable' if value is None else f'{value:.0f}%'
        suffix = ' · following zones' if self.activity_active else ' · snapshot'
        self.usage_label.set_text(f"CPU {percentage('cpu')} · GPU {percentage('gpu')}" + suffix)
        details = [readings.get('gpu_name') or ''] + readings.get('errors', [])
        self.usage_label.set_tooltip_text('\n'.join(detail for detail in details if detail))
        if not self.activity_active or self.process is not None:
            return False
        if time.monotonic() - self.activity_last_write < 15:
            return False
        scene = adapt_scene(self.activity_base, filtered)
        fingerprint = json.dumps(scene, sort_keys=True)
        if fingerprint != self.activity_last_scene and self.apply_snapshot(scene, 'activity'):
            self.activity_last_scene = fingerprint
            self.activity_last_write = time.monotonic()
        return False

    def identify(self, *_):
        if len(self.light_map.selected) == 1:
            self.command(["identify-led", "--zone", str(next(iter(self.light_map.selected)))], "identify")

    def set_busy(self, busy):
        for widget in self.editors:
            widget.set_sensitive(not busy)
        self.photo_map.set_busy(busy)
        if self.zone_window is not None:
            self.zone_window.set_busy(busy)
        self.activity_button.set_sensitive(self.activity_active or not busy)
        if not busy:
            self.refresh()

    def command(self, arguments, action):
        if self.process is not None or not self.alive:
            return False
        if action != 'activity':
            self.stop_activity()
        if not TRANSPORT.is_file():
            self.cleanup_command_file()
            self.stop_activity()
            self.status.set_text("The lighting controls are unavailable. Reopen the app after setup finishes.")
            return False
        self.set_busy(True)
        self.status.set_text({"scene": "Applying lighting draft…", "off": "Turning case lights off…",
                              "activity": "Updating lighting from CPU/GPU activity…",
                              "identify": "Highlighting the selected light…", "restore": "Restoring lighting…"}[action])
        try:
            self.timed_out = False
            self.process = Gio.Subprocess.new(
                [sys.executable, "-B", str(TRANSPORT), *arguments],
                Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE)
            self.process.communicate_utf8_async(None, None, self.finished, action)
            self.timeout_id = GLib.timeout_add_seconds(40, self.expire_command)
            return True
        except GLib.Error:
            self.process = None
            self.cleanup_command_file()
            self.stop_activity()
            self.set_busy(False)
            self.status.set_text("Could not start the lighting controls. Close and reopen the app.")
            return False

    def expire_command(self):
        self.timeout_id = None
        if self.process is not None:
            self.timed_out = True
            self.process.force_exit()
        return False

    def cleanup_command_file(self):
        if self.command_file is not None:
            try:
                self.command_file.unlink(missing_ok=True)
            except OSError:
                pass
            self.command_file = None

    def finished(self, process, result, action):
        if self.timeout_id is not None:
            GLib.source_remove(self.timeout_id)
            self.timeout_id = None
        try:
            _, stdout, stderr = process.communicate_utf8_finish(result)
            reply = json_reply(stdout) or json_reply(stderr)
            success = process.get_successful() and reply.get("ok") is True
            error = reply.get("message") or reply.get("error")
            if isinstance(error, dict):
                error = error.get("message")
        except GLib.Error:
            success, error = False, None
        self.process = None
        self.cleanup_command_file()
        if not self.alive:
            Gtk.main_quit()
            return
        if not success and action == 'activity':
            self.stop_activity()
        self.set_busy(False)
        if success:
            self.status.set_text({
                "scene": "Lighting draft applied.",
                "activity": "Activity lighting applied." + (" Following zone sources." if self.activity_active else " Activity is stopped."),
                "off": "Case lights are off. Apply draft brings your design back.",
                "identify": "Selected light highlighted. Restore lighting returns to the previous design.",
                "restore": "Previous lighting restored. Your draft is still ready to edit."
            }[action])
            self.update_saved_label()
        elif self.timed_out:
            self.status.set_text("The lighting command timed out. Some lights may have changed; try Restore or Apply again.")
        else:
            message = "The case lights could not be changed."
            message += " " + error.strip()[:500] if isinstance(error, str) and error.strip() else \
                " Check the lighting controller connection and try again."
            self.status.set_text(message)

    def close_requested(self, *_):
        return bool(self.zone_window is not None and self.zone_window.close_requested())

    def close(self, *_):
        self.stop_activity()
        self.alive = False
        # Finish the bounded in-flight command and remove its temporary design.
        if self.process is None:
            Gtk.main_quit()


if __name__ == "__main__":
    window = LightsWindow()
    window.show_all()
    Gtk.main()
