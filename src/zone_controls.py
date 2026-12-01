"""Non-modal named-zone editor; all mutations go through the parent's draft API."""
import copy

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

EFFECTS = (("static", "Solid"), ("breathe", "Breathe"), ("cycle", "Color cycle"),
           ("fire", "Living fire"), ("heartbeat", "Heartbeat"))
SOURCES = (("fixed", "Fixed rhythm"), ("cpu", "CPU usage"), ("gpu", "GPU usage"))


class ZonesDialog(Gtk.Window):
    """Leave the main light maps available while zone membership is edited."""
    def __init__(self, parent):
        super().__init__(title="Named lighting zones", transient_for=parent)
        self.set_destroy_with_parent(True)
        self.set_modal(False)
        self.set_default_size(760, 630)
        self.parent = parent
        self.alive = True
        self._busy = self._syncing = self._saving = self._dirty = False
        self._zones = []
        self._original = None
        self._members = []
        self.connect("delete-event", self.close_requested)
        self.connect("destroy", self.destroyed)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=14)
        self.add(outer)
        intro = self.label("Save zones locally in the lighting draft, then use Apply draft in the main window to change the case.")
        outer.pack_start(intro, False, False, 0)
        body = Gtk.Box(spacing=16)
        outer.pack_start(body, True, True, 0)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        left.set_size_request(220, -1)
        left.pack_start(self.label("NAMED ZONES"), False, False, 0)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_min_content_height(220)
        self.zone_list = Gtk.ListBox()
        self.zone_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.zone_list.connect("row-selected", self.row_selected)
        self.zone_list.connect("row-activated", self.row_selected)
        scroll.add(self.zone_list)
        left.pack_start(scroll, True, True, 0)
        self.new_button = self.button("New from selection", self.new_from_selection)
        left.pack_start(self.new_button, False, False, 0)
        body.pack_start(left, False, False, 0)

        self.form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.pack_start(self.form, True, True, 0)
        self.name = Gtk.Entry()
        self.name.set_placeholder_text("Zone name, such as Upper vent")
        self.name.set_max_length(80)
        self.name.connect("changed", self.form_changed)
        self.form.pack_start(self.name, False, False, 0)
        self.members_label = self.label("")
        self.members_label.set_max_width_chars(46)
        self.form.pack_start(self.members_label, False, False, 0)
        member_buttons = Gtk.Box(spacing=6)
        self.use_selection = self.button("Use current selection", self.copy_selection)
        member_buttons.pack_start(self.use_selection, True, True, 0)
        self.select_members = self.button("Select members", self.select_zone_members)
        member_buttons.pack_start(self.select_members, False, False, 0)
        self.form.pack_start(member_buttons, False, False, 0)
        member_help = self.label("Select LEDs on the main map, then use the button above. Browsing the map does not change this zone's members.")
        member_help.set_max_width_chars(48)
        member_help.get_style_context().add_class("dim-label")
        self.form.pack_start(member_help, False, False, 0)

        grid = Gtk.Grid(column_spacing=10, row_spacing=10)
        self.effect = Gtk.ComboBoxText()
        for key, title in EFFECTS:
            self.effect.append(key, title)
        self.period = Gtk.SpinButton.new_with_range(2, 20, .25)
        self.period.set_digits(2)
        self.brightness = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.brightness.set_digits(0)
        self.brightness.set_value_pos(Gtk.PositionType.RIGHT)
        self.brightness.set_hexpand(True)
        self.source = Gtk.ComboBoxText()
        for key, title in SOURCES:
            self.source.append(key, title)
        for row, (label, widget) in enumerate((("Effect", self.effect), ("Cycle time (s)", self.period),
                                              ("Zone brightness (%)", self.brightness), ("Rhythm source", self.source))):
            grid.attach(self.label(label), 0, row, 1, 1)
            grid.attach(widget, 1, row, 1, 1)
        self.effect.connect("changed", self.form_changed)
        self.period.connect("value-changed", self.form_changed)
        self.brightness.connect("value-changed", self.form_changed)
        self.source.connect("changed", self.form_changed)
        self.form.pack_start(grid, False, False, 0)
        brightness_help = self.label("Zone brightness is relative to the main brightness setting.")
        brightness_help.get_style_context().add_class("dim-label")
        self.form.pack_start(brightness_help, False, False, 0)
        self.purple_button = None
        if callable(getattr(parent, "paint_zone_purple", None)):
            self.purple_button = self.button("Paint members purple", self.paint_purple)
            self.form.pack_start(self.purple_button, False, False, 0)

        telemetry = self.label("CPU/GPU activity requires Start activity in the main window and runs while the app is open. Fixed effects keep running after the window closes.")
        telemetry.get_style_context().add_class("dim-label")
        outer.pack_start(telemetry, False, False, 0)
        self.status = self.label("Choose a zone, or select LEDs on the main map and create one.")
        outer.pack_start(self.status, False, False, 0)
        actions = Gtk.Box(spacing=8)
        self.remove_button = self.button("Remove zone", self.remove_zone)
        self.discard_button = self.button("Discard edits", self.discard_edits)
        self.save_button = self.button("Save zone to draft", self.save_zone)
        self.save_button.get_style_context().add_class("suggested-action")
        actions.pack_start(self.remove_button, False, False, 0)
        actions.pack_start(self.discard_button, False, False, 0)
        actions.pack_end(self.save_button, False, False, 0)
        outer.pack_start(actions, False, False, 0)
        self.refresh_zones()

    @staticmethod
    def label(text):
        label = Gtk.Label(label=text, xalign=0)
        label.set_line_wrap(True)
        label.set_max_width_chars(85)
        return label

    @staticmethod
    def button(text, callback):
        button = Gtk.Button(label=text)
        button.connect("clicked", callback)
        return button

    def available(self):
        return (self.alive and getattr(self.parent, "alive", True) and not self._busy
                and getattr(self.parent, "process", None) is None)

    def set_busy(self, busy):
        self._busy = bool(busy)
        if self.alive:
            self.update_controls()

    def read_zones(self):
        return copy.deepcopy(self.parent.current_scene().get("zones", []))

    def refresh_zones(self):
        """Parent may call after theme/draft changes; preserve unsaved form edits."""
        if not self.alive or not getattr(self.parent, "alive", True) or self._saving:
            return
        try:
            zones = self.read_zones()
            wanted = self._original["name"] if self._original else None
            selected = next((zone for zone in zones if zone["name"] == wanted), None)
            if not self._dirty:
                selected = selected or (zones[0] if zones else None)
                self.load_form(selected)
            self._zones = zones
            self.rebuild_list()
            self.update_controls()
        except (ValueError, TypeError, KeyError) as error:
            self.status.set_text("Could not read the draft zones. " + str(error)[:240])

    def rebuild_list(self):
        self._syncing = True
        for row in self.zone_list.get_children():
            self.zone_list.remove(row)
        for zone in self._zones:
            row = Gtk.ListBoxRow()
            row.zone = copy.deepcopy(zone)
            label = self.label(f"{zone['name']}\n{len(zone['leds'])} lights")
            label.set_max_width_chars(24)
            label.set_margin_start(8)
            label.set_margin_end(8)
            label.set_margin_top(8)
            label.set_margin_bottom(8)
            row.add(label)
            self.zone_list.add(row)
            if self._original and zone["name"] == self._original["name"]:
                self.zone_list.select_row(row)
        self.zone_list.show_all()
        self._syncing = False

    def load_form(self, zone):
        self._syncing = True
        self._original = copy.deepcopy(zone)
        self._members = list(zone["leds"]) if zone else sorted(self.parent.light_map.selected)
        self.name.set_text(zone["name"] if zone else "")
        self.effect.set_active_id(zone["effect"] if zone else "heartbeat")
        self.period.set_value(zone["period_ms"] / 1000 if zone else 4)
        self.brightness.set_value(zone["brightness"] if zone else 100)
        self.source.set_active_id(zone["source"] if zone else "fixed")
        self._dirty = self._syncing = False
        self.update_controls()

    def update_controls(self):
        enabled = self.available()
        self.form.set_sensitive(enabled)
        self.zone_list.set_sensitive(enabled)
        self.new_button.set_sensitive(enabled)
        self.save_button.set_sensitive(enabled and bool(self._members) and bool(self.name.get_text().strip()))
        self.remove_button.set_sensitive(enabled and self._original is not None)
        self.discard_button.set_sensitive(enabled and self._dirty)
        self.select_members.set_sensitive(enabled and bool(self._members))
        if self.purple_button is not None:
            self.purple_button.set_sensitive(enabled and bool(self._members))
        self.period.set_sensitive(enabled and self.effect.get_active_id() != "static")
        ids = ", ".join(map(str, self._members[:18]))
        if len(self._members) > 18:
            ids += f" … (+{len(self._members)-18})"
        self.members_label.set_text(f"{len(self._members)} members" + (f" · {ids}" if ids else " · select LEDs first"))
        self.members_label.set_tooltip_text("\n".join(
            f"LED {zone} · {self.parent.names.get(str(zone)) or 'Unnamed'}" for zone in self._members))

    def form_changed(self, *_):
        if not self._syncing and self.alive:
            self._dirty = True
            self.update_controls()
            self.status.set_text("Zone edits are not saved yet. Save zone to draft when ready.")

    def row_selected(self, _, row):
        if self._syncing or row is None or not self.available():
            return
        if self._dirty:
            self.rebuild_list()
            self.status.set_text("Save or discard these zone edits before choosing another zone.")
            return
        self.load_form(row.zone)
        self.parent.select(list(self._members))
        self.status.set_text("Zone members selected on both main maps. Editing here changes the draft only.")

    def new_from_selection(self, *_):
        if not self.available():
            return
        if self._dirty:
            self.status.set_text("Save or discard these zone edits before creating another zone.")
            return
        if not self.parent.light_map.selected:
            self.status.set_text("Select one or more LEDs on the main map first.")
            return
        self.load_form(None)
        self._dirty = True
        self.update_controls()
        self.rebuild_list()
        self.name.grab_focus()
        self.status.set_text("Name the new zone, choose its rhythm, then save it to the draft.")

    def copy_selection(self, *_):
        if not self.available():
            return
        if not self.parent.light_map.selected:
            self.status.set_text("Select one or more LEDs on the main map first. Existing members were kept.")
            return
        self._members = sorted(self.parent.light_map.selected)
        self.form_changed()

    def select_zone_members(self, *_):
        if self.available() and self._members:
            self.parent.select(list(self._members))

    def payload(self):
        return {"name": self.name.get_text().strip(), "leds": list(self._members),
                "effect": self.effect.get_active_id(), "period_ms": round(self.period.get_value() * 1000),
                "brightness": round(self.brightness.get_value()), "source": self.source.get_active_id()}

    def original_index(self, zones):
        if self._original is None:
            return None
        for index, zone in enumerate(zones):
            if zone["name"] == self._original["name"] and zone == self._original:
                return index
        raise ValueError("This zone changed elsewhere. Your edits are kept; discard them to reload the current zone.")

    def save_zone(self, *_):
        if not self.available():
            return
        try:
            zone = self.payload()
            zones = self.read_zones()
            index = self.original_index(zones)
            if index is None:
                zones.append(zone)
            else:
                zones[index] = zone
            self._saving = True
            self.parent.set_zone_draft(zones)
            self._dirty = False
            self._original = copy.deepcopy(zone)
            self._saving = False
            self.refresh_zones()
            self.status.set_text("Zone saved locally in the draft. Apply draft in the main window sends it to the case.")
        except (OSError, ValueError, TypeError, KeyError) as error:
            self.status.set_text("Could not save this zone. " + str(error)[:320])
        finally:
            self._saving = False
            self.update_controls()

    def remove_zone(self, *_):
        if not self.available() or self._original is None:
            return
        try:
            zones = self.read_zones()
            index = self.original_index(zones)
            del zones[index]
            self._saving = True
            self.parent.set_zone_draft(zones)
            self._dirty = False
            self._original = None
            self._saving = False
            self.refresh_zones()
            self.status.set_text("Zone removed from the draft. The case lighting has not changed.")
        except (OSError, ValueError, TypeError, KeyError) as error:
            self.status.set_text("Could not remove this zone. " + str(error)[:320])
        finally:
            self._saving = False
            self.update_controls()

    def discard_edits(self, *_):
        if self.available():
            self._dirty = False
            self.refresh_zones()
            self.status.set_text("Unsaved zone edits discarded; the saved draft is unchanged.")

    def paint_purple(self, *_):
        if self.available() and self._members:
            try:
                self.parent.paint_zone_purple(list(self._members))
                self.status.set_text("Zone members painted purple in the draft. Use Apply draft to change the case.")
            except (OSError, ValueError, TypeError) as error:
                self.status.set_text("Could not paint these members. " + str(error)[:240])

    def close_requested(self, *_):
        if not self._dirty or not getattr(self.parent, "alive", True):
            return False
        prompt = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION,
                                   text="Discard unsaved zone edits?")
        prompt.format_secondary_text("These form changes have not been saved into the lighting draft.")
        prompt.add_buttons("Keep editing", Gtk.ResponseType.CANCEL, "Discard and close", Gtk.ResponseType.ACCEPT)
        response = prompt.run()
        prompt.destroy()
        return response != Gtk.ResponseType.ACCEPT

    def destroyed(self, *_):
        self.alive = False
