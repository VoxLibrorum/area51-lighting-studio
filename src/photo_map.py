"""Photographic LED mapper. All edits are local; this module has no lighting commands."""
import math

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

from case_map import MapStore

PAD = 18
PIN_RADIUS = 13
DOT_RADIUS = 4


def fit_scale(image_width, image_height, viewport_width, viewport_height, zoom=1):
    """Scale from the fixed viewport, never from the enlarged scrolling canvas."""
    return min(max(1, viewport_width - 2 * PAD) / image_width,
               max(1, viewport_height - 2 * PAD) / image_height) * zoom


def image_rectangle(image_width, image_height, canvas_width, canvas_height, scale):
    width, height = image_width * scale, image_height * scale
    return (canvas_width - width) / 2, (canvas_height - height) / 2, width, height


def normalized_point(x, y, rectangle):
    left, top, width, height = rectangle
    if width <= 0 or height <= 0 or not (left <= x <= left + width and top <= y <= top + height):
        return None
    return [min(1, max(0, (x - left) / width)), min(1, max(0, (y - top) / height))]


class PhotoMapPanel(Gtk.Box):
    def __init__(self, on_select, store=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.on_select = on_select
        self.store = store
        self.folder = getattr(store, "folder", None)
        self.colors = ["#8000ff"] * 101
        self.names, self.selected = {}, {0}
        self.busy = self.syncing = False
        self.pixbuf = None
        self.scale = 1.0
        self.canvas_request = None
        self.controls = []

        views = Gtk.Box(spacing=6)
        self.view_combo = Gtk.ComboBoxText()
        self.view_combo.set_hexpand(True)
        self.view_combo.connect("changed", self.change_view)
        views.pack_start(self.view_combo, True, True, 0)
        self.import_button = self.button("Import photo…", self.import_photo)
        views.pack_start(self.import_button, False, False, 0)
        self.reload_button = self.button("Reload", self.reload)
        views.pack_start(self.reload_button, False, False, 0)
        views.pack_start(Gtk.Label(label="Zoom"), False, False, 0)
        self.zoom = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, .5, 8, .25)
        self.zoom.set_size_request(90, -1)
        self.zoom.set_draw_value(False)
        self.zoom.set_value(1)
        self.zoom.set_tooltip_text("Zoom from half size to eight times the fitted image; scroll to pan.")
        self.zoom.connect("value-changed", self.resize_canvas)
        views.pack_start(self.zoom, False, False, 0)
        self.fit_button = self.button("Fit", lambda _: self.zoom.set_value(1))
        views.pack_start(self.fit_button, False, False, 0)
        self.show_ids = Gtk.CheckButton(label="IDs")
        self.show_ids.set_tooltip_text("Show every LED number. Selected LED numbers are always shown.")
        self.show_ids.connect("toggled", lambda _: self.canvas.queue_draw())
        views.pack_start(self.show_ids, False, False, 0)
        self.pack_start(views, False, False, 0)

        tools = Gtk.Box(spacing=6)
        tools.pack_start(Gtk.Label(label="LED"), False, False, 0)
        self.jump = Gtk.SpinButton.new_with_range(0, 100, 1)
        self.jump.connect("activate", self.select_number)
        tools.pack_start(self.jump, False, False, 0)
        self.select_button = self.button("Select", self.select_number)
        tools.pack_start(self.select_button, False, False, 0)
        self.tag = Gtk.ToggleButton(label="Tag selected")
        self.tag.connect("toggled", self.tag_changed)
        self.tag.set_tooltip_text("Turn on, then click the photo to place or move the selected LED pin.")
        tools.pack_start(self.tag, False, False, 0)
        self.next_button = self.button("Next unplaced", self.next_unplaced)
        tools.pack_start(self.next_button, False, False, 0)
        self.no_effect = Gtk.CheckButton(label="No visible effect")
        self.no_effect.connect("toggled", self.mark_no_effect)
        self.no_effect.set_tooltip_text("Record your own observation. This label does not turn a light off.")
        tools.pack_start(self.no_effect, False, False, 0)
        self.pack_start(tools, False, False, 0)

        self.scroller = Gtk.ScrolledWindow()
        self.scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.scroller.set_min_content_width(550)
        self.scroller.set_min_content_height(320)
        self.scroller.set_hexpand(True)
        self.scroller.set_vexpand(True)
        self.scroller.connect("size-allocate", self.resize_canvas)
        self.canvas = Gtk.DrawingArea()
        self.canvas.set_hexpand(True)
        self.canvas.set_vexpand(True)
        self.canvas.set_has_tooltip(True)
        self.canvas.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.canvas.connect("draw", self.draw)
        self.canvas.connect("button-press-event", self.clicked)
        self.canvas.connect("query-tooltip", self.tooltip)
        self.canvas.get_accessible().set_name("Case photograph with numbered LED pins")
        self.scroller.add(self.canvas)
        self.pack_start(self.scroller, True, True, 0)

        details = Gtk.Box(spacing=8)
        self.selection_label = self.label("")
        self.selection_label.set_hexpand(True)
        details.pack_start(self.selection_label, True, True, 0)
        self.remove_button = self.button("Remove pin", self.remove_pin)
        details.pack_start(self.remove_button, False, False, 0)
        self.undo_button = self.button("Undo map edit", self.undo)
        details.pack_start(self.undo_button, False, False, 0)
        self.pack_start(details, False, False, 0)
        self.counts = self.label("")
        self.counts.get_style_context().add_class("dim-label")
        self.pack_start(self.counts, False, False, 0)
        self.status = self.label("Select an LED, use Identify, then turn on Tag selected and click its location.")
        self.status.set_max_width_chars(85)
        self.pack_start(self.status, False, False, 0)
        self.controls = [self.view_combo, self.import_button, self.reload_button, self.zoom, self.fit_button, self.show_ids,
                         self.jump, self.select_button, self.tag, self.next_button, self.no_effect,
                         self.remove_button, self.undo_button, self.canvas]
        if store is None:
            self.reload()
        else:
            self.refresh_views()

    @staticmethod
    def button(label, callback):
        button = Gtk.Button(label=label)
        button.connect("clicked", callback)
        return button

    @staticmethod
    def label(text):
        label = Gtk.Label(label=text, xalign=0)
        label.set_line_wrap(True)
        label.set_max_width_chars(70)
        return label

    def view(self):
        return self.store.view() if self.store is not None else None

    def points(self):
        view = self.view()
        return view["points"] if view else {}

    def set_state(self, colors, names, selected):
        """Update only the preview. Never persist or invoke on_select here."""
        self.colors, self.names, self.selected = list(colors), dict(names), set(selected)
        self.update_controls()
        self.canvas.queue_draw()

    def set_busy(self, busy):
        self.busy = bool(busy)
        self.update_controls()

    def reload(self, *_):
        if self.busy:
            return
        try:
            self.store = MapStore(self.folder)
            if self.refresh_views():
                self.status.set_text("Select an LED, use Identify, then turn on Tag selected and click its location.")
        except (OSError, ValueError, TypeError, GLib.Error) as error:
            self.store = None
            self.pixbuf = None
            self.status.set_text("Could not open the saved map; it has been kept unchanged. " + str(error)[:220])
            self.update_controls()
            self.canvas.queue_draw()

    def refresh_views(self):
        self.syncing = True
        self.view_combo.remove_all()
        if self.store is not None:
            for view in self.store.data["views"]:
                self.view_combo.append(view["id"], view["name"])
            active = self.store.data["active_view"]
            self.view_combo.set_active_id(active) if active is not None else self.view_combo.set_active(-1)
        self.syncing = False
        loaded = self.load_image()
        self.update_controls()
        return loaded

    def load_image(self):
        self.pixbuf = None
        if self.view() is not None:
            try:
                image = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(self.store.image_path()), 2400, 2400, True)
                self.pixbuf = image.apply_embedded_orientation() or image
            except (OSError, ValueError, GLib.Error) as error:
                self.status.set_text("Could not display this photo. Its map has been kept. " + str(error)[:220])
        self.resize_canvas()
        return self.view() is None or self.pixbuf is not None

    def resize_canvas(self, *_):
        if not hasattr(self, "canvas"):
            return
        viewport_width = max(1, self.scroller.get_allocated_width())
        viewport_height = max(1, self.scroller.get_allocated_height())
        if self.pixbuf is not None:
            width, height = self.pixbuf.get_width(), self.pixbuf.get_height()
            self.scale = fit_scale(width, height, viewport_width, viewport_height, self.zoom.get_value())
            request = (max(1, math.ceil(width * self.scale + 2 * PAD)),
                       max(1, math.ceil(height * self.scale + 2 * PAD)))
        else:
            request = (1, 1)
        if request != self.canvas_request:
            self.canvas_request = request
            self.canvas.set_size_request(*request)
        self.canvas.queue_draw()

    def rectangle(self):
        if self.pixbuf is None:
            return (0, 0, 0, 0)
        return image_rectangle(self.pixbuf.get_width(), self.pixbuf.get_height(),
                               self.canvas.get_allocated_width(), self.canvas.get_allocated_height(), self.scale)

    def pin_positions(self):
        left, top, width, height = self.rectangle()
        return [(int(zone), left + point[0] * width, top + point[1] * height)
                for zone, point in self.points().items()]

    def hit_pin(self, x, y):
        candidates = [(math.hypot(px - x, py - y), zone not in self.selected, zone)
                      for zone, px, py in self.pin_positions()
                      if math.hypot(px - x, py - y) <= self.pin_radius(zone) + 3]
        return min(candidates)[2] if candidates else None

    def pin_radius(self, zone):
        return PIN_RADIUS if zone in self.selected or self.show_ids.get_active() else DOT_RADIUS

    def draw(self, _, cr):
        cr.set_source_rgb(.09, .10, .13)
        cr.paint()
        if self.pixbuf is None:
            cr.set_source_rgb(.78, .80, .86)
            cr.select_font_face("Sans", 0, 0)
            cr.set_font_size(14)
            cr.move_to(24, 45)
            cr.show_text("Import a case photo to place LED pins." if self.view() is None else "Photo unavailable; map points are preserved.")
            return False
        left, top, width, height = self.rectangle()
        cr.save()
        cr.translate(left, top)
        cr.scale(self.scale, self.scale)
        Gdk.cairo_set_source_pixbuf(cr, self.pixbuf, 0, 0)
        cr.rectangle(0, 0, self.pixbuf.get_width(), self.pixbuf.get_height())
        cr.fill()
        cr.restore()
        cr.select_font_face("Sans", 0, 1)
        cr.set_font_size(11)
        for zone, x, y in sorted(self.pin_positions(), key=lambda item: item[0] in self.selected):
            rgb = [channel / 255 for channel in bytes.fromhex(self.colors[zone][1:])]
            cr.set_source_rgb(*rgb)
            # Text leaves a current point; start each pin without a joining line.
            cr.new_sub_path()
            cr.arc(x, y, self.pin_radius(zone), 0, math.tau)
            cr.fill_preserve()
            cr.set_line_width(3 if zone in self.selected else 2)
            cr.set_source_rgb(*((1, 1, 1) if zone in self.selected else (.05, .05, .08)))
            cr.stroke()
            if zone not in self.selected and not self.show_ids.get_active():
                continue
            contrast = 0 if sum(c * w for c, w in zip(rgb, (.2126, .7152, .0722))) > .55 else 1
            cr.set_source_rgb(contrast, contrast, contrast)
            text = str(zone)
            ext = cr.text_extents(text)
            cr.move_to(x - ext[2] / 2 - ext[0], y - ext[3] / 2 - ext[1])
            cr.show_text(text)
        return False

    def update_controls(self):
        self.syncing = True
        ready = self.store is not None
        single = len(self.selected) == 1
        zone = next(iter(self.selected)) if single else None
        for control in self.controls:
            control.set_sensitive(not self.busy and ready)
        self.reload_button.set_sensitive(not self.busy)
        self.canvas.set_sensitive(not self.busy)
        self.view_combo.set_sensitive(not self.busy and bool(self.view()))
        self.tag.set_sensitive(not self.busy and single and self.pixbuf is not None)
        self.no_effect.set_sensitive(not self.busy and ready and single)
        self.remove_button.set_sensitive(not self.busy and single and str(zone) in self.points())
        self.undo_button.set_sensitive(not self.busy and ready and bool(self.store.history))
        if not single or self.pixbuf is None:
            self.tag.set_active(False)
        excluded = self.store.data["no_effect"] if ready else []
        self.no_effect.set_active(single and zone in excluded)
        if single:
            self.jump.set_value(zone)
            self.selection_label.set_text(f"LED {zone} · {self.names.get(str(zone)) or 'Unnamed'}")
        else:
            self.selection_label.set_text(f"{len(self.selected)} LEDs selected · choose one to tag or identify")
        skipped = ", ".join(map(str, excluded[:8])) + (f" … (+{len(excluded)-8})" if len(excluded) > 8 else "")
        self.counts.set_text(f"{len(self.points())}/101 pinned in this view · No visible effect: {skipped or 'none marked'}")
        self.counts.set_tooltip_text("No visible effect: " + (", ".join(map(str, excluded)) or "none marked"))
        self.syncing = False

    def choose(self, ids):
        self.selected = set(ids)
        self.update_controls()
        self.canvas.queue_draw()
        self.on_select(set(self.selected))

    def select_number(self, *_):
        if not self.busy:
            self.choose({self.jump.get_value_as_int()})

    def next_unplaced(self, *_):
        if self.busy or self.store is None:
            return
        start = next(iter(self.selected)) if len(self.selected) == 1 else -1
        for step in range(1, 102):
            zone = (start + step) % 101
            if str(zone) not in self.points() and zone not in self.store.data["no_effect"]:
                self.choose({zone})
                return
        self.status.set_text("Every LED is pinned in this view or marked as having no visible effect.")

    def tag_changed(self, *_):
        if not self.syncing and self.tag.get_active() and len(self.selected) == 1:
            self.status.set_text(f"Tag mode: click the photo to place or move LED {next(iter(self.selected))}. Ctrl-click selects pins.")

    def clicked(self, _, event):
        if self.busy or self.pixbuf is None or event.button != 1:
            return False
        zone = self.hit_pin(event.x, event.y)
        if event.state & Gdk.ModifierType.CONTROL_MASK:
            if zone is not None:
                self.choose(self.selected.symmetric_difference({zone}))
            return True
        if self.tag.get_active() and len(self.selected) == 1:
            point = normalized_point(event.x, event.y, self.rectangle())
            if point is None:
                self.status.set_text("Click inside the photograph to place a pin.")
                return True
            selected = next(iter(self.selected))
            self.edit(lambda: self.store.set_point(selected, *point), f"LED {selected} position saved for this photo.")
        elif zone is not None:
            self.choose({zone})
        return True

    def tooltip(self, _, x, y, keyboard, tooltip):
        zone = None if keyboard or self.pixbuf is None else self.hit_pin(x, y)
        if zone is None:
            return False
        suffix = " · marked no visible effect" if zone in self.store.data["no_effect"] else ""
        tooltip.set_text(f"LED {zone} · {self.names.get(str(zone)) or 'Unnamed'}{suffix}\nClick to select; Ctrl-click for several.")
        return True

    def edit(self, action, message):
        if self.busy or self.store is None:
            return False
        try:
            action()
            self.status.set_text(message)
            self.update_controls()
            self.canvas.queue_draw()
            return True
        except (OSError, ValueError, TypeError, GLib.Error) as error:
            self.status.set_text("Could not save this map edit. " + str(error)[:220])
            self.update_controls()
            return False

    def remove_pin(self, *_):
        if len(self.selected) == 1:
            zone = next(iter(self.selected))
            self.edit(lambda: self.store.remove_point(zone), f"LED {zone} pin removed from this photo.")

    def mark_no_effect(self, *_):
        if not self.syncing and len(self.selected) == 1:
            zone = next(iter(self.selected))
            enabled = self.no_effect.get_active()
            self.edit(lambda: self.store.set_no_effect(zone, enabled), f"LED {zone} observation saved.")

    def undo(self, *_):
        if self.busy or self.store is None:
            return
        try:
            changed = self.store.undo()
            if self.refresh_views():
                self.status.set_text("Last map edit undone." if changed else "No map edits to undo in this session.")
        except (OSError, ValueError, TypeError, GLib.Error) as error:
            self.status.set_text("Could not undo the map edit. " + str(error)[:220])

    def change_view(self, *_):
        if self.syncing or self.busy or self.store is None:
            return
        ident = self.view_combo.get_active_id()
        if ident is not None and ident != self.store.data["active_view"]:
            if self.edit(lambda: self.store.select_view(ident), "Photo view selected. Each photo has its own pins."):
                self.tag.set_active(False)
                self.load_image()
                self.update_controls()
            else:
                self.refresh_views()

    def import_photo(self, *_):
        if self.busy or self.store is None:
            return
        dialog = Gtk.FileChooserDialog(title="Import a case photograph", transient_for=self.get_toplevel(),
                                       action=Gtk.FileChooserAction.OPEN)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Import photo", Gtk.ResponseType.OK)
        image_filter = Gtk.FileFilter()
        image_filter.set_name("PNG or JPEG photographs")
        image_filter.add_mime_type("image/png")
        image_filter.add_mime_type("image/jpeg")
        dialog.add_filter(image_filter)
        name = Gtk.Entry()
        name.set_placeholder_text("Photo view name (optional, such as Front or Left side)")
        name.set_max_length(80)
        name.show()
        dialog.set_extra_widget(name)
        response = dialog.run()
        filename = dialog.get_filename() if response == Gtk.ResponseType.OK else None
        title = name.get_text().strip() or None
        dialog.destroy()
        if filename is not None and self.edit(lambda: self.store.add_image(filename, title), "Photo imported as a new view. Place its pins after identifying the lights."):
            self.tag.set_active(False)
            self.zoom.set_value(1)
            self.refresh_views()
