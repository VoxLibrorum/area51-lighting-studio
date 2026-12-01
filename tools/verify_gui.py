#!/usr/bin/python3
"""Check and capture the real GTK editor without lighting or sensor access.

Run from a graphical session with --output docs/screenshots. All application
data lives in fresh temporary XDG directories; HOME is never changed. The PNGs
show real GTK widgets and an original, explicitly illustrative case drawing.
They do not demonstrate hardware behavior or measured LED positions.
"""
import argparse
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import subprocess
import struct
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch
import zlib


ROOT = Path(__file__).resolve().parents[1]
ILLUSTRATION = "Illustration — not a measured hardware map"


class AccessBlocked(RuntimeError):
    """An operation outside this local UI check was attempted."""


def session_environment():
    """Read only the desktop connection variables, never print the environment."""
    result = subprocess.run(["systemctl", "--user", "show-environment"],
                            capture_output=True, text=True, check=True, timeout=5)
    allowed = {"DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR",
               "DBUS_SESSION_BUS_ADDRESS"}
    for line in result.stdout.splitlines():
        key, separator, value = line.partition("=")
        if separator and key in allowed:
            os.environ[key] = value


def draw_illustration(cairo, destination):
    """An original generic enclosure diagram, with no vendor artwork or logo."""
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1000, 650)
    cr = cairo.Context(surface)
    cr.set_source_rgb(.075, .085, .12)
    cr.paint()
    cr.select_font_face("Sans", 0, 1)
    cr.set_font_size(28)
    cr.set_source_rgb(.92, .94, 1)
    cr.move_to(42, 55)
    cr.show_text(ILLUSTRATION)
    cr.select_font_face("Sans", 0, 0)
    cr.set_font_size(21)
    cr.set_source_rgb(.64, .69, .79)
    cr.move_to(42, 90)
    cr.show_text("Example pin placement on an original enclosure sketch")
    # A front panel and a simple side panel; no measured geometry is implied.
    for x, y, w, h, shade in ((170, 135, 240, 415, .18), (430, 135, 390, 415, .12)):
        cr.set_source_rgb(shade, shade + .025, shade + .05)
        cr.rectangle(x, y, w, h)
        cr.fill_preserve()
        cr.set_source_rgb(.40, .45, .56)
        cr.set_line_width(3)
        cr.stroke()
    cr.set_source_rgb(.29, .34, .45)
    cr.set_line_width(5)
    for y in range(180, 510, 26):
        cr.move_to(228, y)
        cr.line_to(352, y)
        cr.stroke()
    cr.set_line_width(2)
    for x, y, w, h in ((475, 180, 290, 175), (475, 390, 290, 110)):
        cr.rectangle(x, y, w, h)
        cr.stroke()
    cr.set_source_rgb(.64, .69, .79)
    cr.set_font_size(22)
    cr.move_to(170, 600)
    cr.show_text("UI preview only · positions and colors are illustrative")
    surface.write_to_png(str(destination))


def inspect_png(data):
    """Check PNG integrity and reject embedded text, EXIF, or trailing data."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Capture is not a PNG")
    position, chunks = 8, []
    while position + 12 <= len(data):
        length = struct.unpack_from(">I", data, position)[0]
        kind = data[position+4:position+8]
        end = position + 12 + length
        if end > len(data):
            raise ValueError("Truncated PNG chunk")
        expected = struct.unpack_from(">I", data, end-4)[0]
        if zlib.crc32(data[position+4:end-4]) != expected:
            raise ValueError("PNG chunk checksum mismatch")
        chunks.append(kind.decode("ascii"))
        if kind in (b"tEXt", b"zTXt", b"iTXt", b"eXIf"):
            raise ValueError("Capture unexpectedly contains text or EXIF metadata")
        position = end
        if kind == b"IEND":
            break
    if not chunks or chunks[0] != "IHDR" or chunks[-1] != "IEND" or position != len(data):
        raise ValueError("PNG structure or trailing data is invalid")
    return sorted(set(chunks))


def verify(output):
    sys.dont_write_bytecode = True
    result = {"ok": False, "hardware_access": False, "sensor_sampling": False,
              "hardware_outcomes_simulated": False, "checks": [], "screenshots": [],
              "capture_method": "Actual allocated GTK widgets drawn into owned Cairo surfaces",
              "limitations": ["No physical lighting, telemetry, or compositor pixel readback tested.",
                              "The enclosure illustration and pin locations are not a hardware map."]}
    attempts, callback_errors = [], []

    def deny(label):
        def blocked(*args, **kwargs):
            attempts.append(label)
            raise AccessBlocked(label + " is disabled for this UI-only check")
        return blocked

    with tempfile.TemporaryDirectory(prefix="area51-ui-check-") as temporary, ExitStack() as stack:
        isolated = Path(temporary)
        original_home = os.environ.get("HOME")
        xdg = {key: str(isolated / suffix) for key, suffix in
               (("XDG_DATA_HOME", "data"), ("XDG_STATE_HOME", "state"),
                ("XDG_CONFIG_HOME", "config"), ("XDG_CACHE_HOME", "cache"))}
        stack.enter_context(patch.dict(os.environ, xdg))
        for path in xdg.values():
            Path(path).mkdir()
        sys.path.insert(0, str(ROOT / "src"))
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk, Gio, GLib, Gtk
        import cairo
        import case_lights
        import case_map
        import telemetry
        import themes
        import gui

        # Refuse to construct the window unless every persistent app path uses
        # the fresh XDG roots. This catches a missed migration to src/paths.py.
        for path in (gui.STATE_DIR, gui.SAVED_STATE, gui.NAMES_FILE,
                     themes.THEME_DIR, gui.THEME_DIR, case_map.DEFAULT_FOLDER,
                     case_lights.STATE):
            if not Path(path).resolve().is_relative_to(isolated):
                raise RuntimeError("Application storage escaped the temporary XDG directories")
        assert os.environ.get("HOME") == original_home, "HOME must remain unchanged"
        result["checks"].append("Application paths use fresh XDG roots; HOME unchanged")

        # Fail closed at GUI entry points, both transport layers, process launch,
        # and each sensor reader. Never return fabricated success or readings.
        guards = ((gui.LightsWindow, "command"), (gui.LightsWindow, "apply_snapshot"),
                  (gui.LightsWindow, "sample_usage"), (gui.LightsWindow, "toggle_activity"),
                  (case_lights, "identify"), (case_lights, "operation"),
                  (case_lights.Controller, "__init__"),
                  (telemetry.UsageSampler, "sample"), (telemetry.UsageSampler, "_cpu"),
                  (telemetry.UsageSampler, "_gpu"), (Gio.Subprocess, "new"),
                  (Gio.SubprocessLauncher, "spawnv"), (subprocess, "Popen"))
        for owner, name in guards:
            label = getattr(owner, "__name__", type(owner).__name__) + "." + name
            stack.enter_context(patch.object(owner, name, deny(label)))
        stack.enter_context(patch.object(Gio.AppInfo, "launch_default_for_uri",
                                        deny("external application launch")))
        # Exercise two guards themselves, with no real operation behind them.
        for guarded in (lambda: case_lights.identify(), lambda: telemetry.UsageSampler().sample()):
            try:
                guarded()
            except AccessBlocked:
                continue
            raise AssertionError("An access guard did not reject its operation")
        attempts.clear()
        result["checks"].append("Hardware discovery and sensor guards reject calls")
        initialized, _ = Gtk.init_check([])
        if not initialized:
            raise RuntimeError("No graphical display is available; run from a desktop session")

        illustration = isolated / "illustration.png"
        draw_illustration(cairo, illustration)
        store = case_map.MapStore()
        store.add_image(illustration, ILLUSTRATION)
        for zone in range(16):
            store.set_point(zone, .204 if zone % 2 == 0 else .376, .265 + (zone // 2) * .063)
        store.set_point(96, .62, .43)
        for name, scene, description in themes.starter_themes():
            themes.save_theme(name, scene, description)

        window = gui.LightsWindow()
        library = None
        window.set_title("Area-51 Lighting Studio — UI-only preview")
        window.get_titlebar().set_subtitle("UI-only preview · no hardware or sensors")
        window.show_all()
        previous_hook = sys.excepthook

        def callback_failure(kind, value, traceback):
            callback_errors.append(kind.__name__ + ": " + str(value))
            previous_hook(kind, value, traceback)

        stack.enter_context(patch.object(sys, "excepthook", callback_failure))

        def settle(duration=.20):
            deadline = time.monotonic() + duration
            while time.monotonic() < deadline:
                while Gtk.events_pending():
                    Gtk.main_iteration_do(False)
                time.sleep(.01)

        def check(condition, message):
            if not condition:
                raise AssertionError(message)

        def capture(widget, filename):
            settle(.25)
            scale = widget.get_scale_factor()
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32,
                                         widget.get_allocated_width() * scale,
                                         widget.get_allocated_height() * scale)
            context = cairo.Context(surface)
            context.scale(scale, scale)
            widget.draw(context)
            surface.write_to_png(str(output / filename))
            data = (output / filename).read_bytes()
            result["screenshots"].append({"file": filename, "pixels": [surface.get_width(), surface.get_height()],
                                          "sha256": hashlib.sha256(data).hexdigest(),
                                          "png_chunks": inspect_png(data), "text_or_exif_metadata": False})

        def numeric_click(zone, state=0):
            _, x, y, width, height = next(item for item in window.light_map.rectangles if item[0] == zone)
            window.light_map.clicked(window.light_map, SimpleNamespace(button=1, state=state,
                                                                      x=x + width/2, y=y + height/2))

        def run_checks():
            nonlocal library
            try:
                settle()
                check(len(window.light_map.rectangles) == 101, "Expected 101 selectable addresses")
                check(window.light_map.get_mapped() and window.photo_map.canvas.get_mapped(),
                      "Both maps must be visible together")
                left = window.light_map.translate_coordinates(window, 0, 0)
                right = window.photo_map.translate_coordinates(window, 0, 0)
                check(left[0] + window.light_map.get_allocated_width() <= right[0], "Map panels overlap")
                check(window.process is None and not window.activity_active and not window.usage_pending,
                      "Startup must not start hardware or sampling")
                check(not gui.SAVED_STATE.exists(), "Never fabricate an applied lighting state")
                result["checks"].append("Real GTK window displays both maps and all 101 addresses without startup I/O")

                numeric_click(0)
                _, x, y = next(pin for pin in window.photo_map.pin_positions() if pin[0] == 1)
                window.photo_map.clicked(window.photo_map.canvas, SimpleNamespace(
                    button=1, state=Gdk.ModifierType.CONTROL_MASK, x=x, y=y))
                check(window.light_map.selected == {0, 1}, "Photo Ctrl-selection did not reach numbered map")
                numeric_click(2, Gdk.ModifierType.CONTROL_MASK)
                check(window.photo_map.selected == {0, 1, 2}, "Numbered Ctrl-selection did not reach photo")
                window.hex_entry.set_text("#a855f7")
                window.paint_selected()
                check(all(window.colors[i] == "#a855f7" for i in (0, 1, 2)), "Painting did not affect selection")
                window.select({0})
                window.name_entry.set_text("Illustrative pin A")
                window.rename_light()
                check(gui.read_names().get("0") == "Illustrative pin A", "Local name did not persist")
                result["checks"].append("Selection synchronizes both ways; selected colors and names save locally")

                window.select({47})
                window.photo_map.tag.set_active(True)
                x, y, width, height = window.photo_map.rectangle()
                window.photo_map.clicked(window.photo_map.canvas, SimpleNamespace(
                    button=1, state=0, x=x + width*.62, y=y + height*.72))
                window.photo_map.tag.set_active(False)
                point = case_map.MapStore().view()["points"]["47"]
                check(abs(point[0]-.62) < 1e-6 and abs(point[1]-.72) < 1e-6, "Tag coordinates did not persist")
                window.photo_map.zoom.set_value(2)
                settle()
                check(case_map.MapStore().view()["points"]["47"] == point, "Zoom changed stored coordinates")
                window.photo_map.zoom.set_value(1)
                result["checks"].append("Explicit photo tagging persists normalized coordinates; zoom preserves them")

                window.pattern.set_active_id("gradient")
                window.preview_pattern()
                window.effect.set_active_id("heartbeat")
                window.period.set_value(4.25)
                check(window.current_scene()["period_ms"] == 4250, "Quarter-second cycle time was lost")
                names = dict(window.names)
                library = gui.ThemeLibrary(window)
                library.show_all()
                settle()
                row = next(row for row in library.theme_list.get_children() if row.theme["name"] == "Living Fire")
                library.theme_list.select_row(row)
                settle()
                check(library.preview_colors == row.theme["scene"]["colors"], "Theme preview does not match its scene")
                check(library.load_button.get_sensitive(), "Valid theme must be loadable")
                capture(library, "themes.png")
                row = next(row for row in library.theme_list.get_children() if row.theme["name"] == "Purple Embers")
                window.load_theme_into_draft(row.theme["path"])
                check(window.names == names, "Loading a theme replaced local names")
                library.destroy()
                library = None
                result["checks"].append("Actual theme library renders; loading changes the draft and preserves names")

                # A draft configuration, not sampled or applied activity data.
                window.set_zone_draft([{"name": "Illustrative group", "leds": list(range(16)),
                                       "effect": "heartbeat", "period_ms": 4000,
                                       "brightness": 100, "source": "cpu"}])
                window.show_zones()
                settle()
                check(window.zone_window is not None, "Zone editor did not open")
                check(window.zone_window.get_modal() is False, "Zone editor must leave map selection available")
                capture(window.zone_window, "zones.png")
                window.zone_window.destroy()
                window.select({0, 1, 2})
                window.photo_map.show_ids.set_active(True)
                window.status.set_text("UI-only draft preview · nothing has been sent to hardware.")
                window.photo_map.status.set_text(ILLUSTRATION)
                check(not gui.SAVED_STATE.exists(), "An applied-state file appeared during local-only editing")
                check(window.usage_label.get_text() == "CPU/GPU activity: not sampling", "Unexpected sensor status")
                settle()
                monitor = window.get_display().get_monitor_at_window(window.get_window())
                workarea = monitor.get_workarea()
                frame = window.get_window().get_frame_extents()
                result["layout"] = {"window": [frame.width, frame.height],
                                    "workarea": [workarea.width, workarea.height],
                                    "scale_factor": monitor.get_scale_factor(),
                                    "fits_workarea": frame.width <= workarea.width and frame.height <= workarea.height}
                check(result["layout"]["fits_workarea"], "Window exceeds the available desktop work area")
                capture(window, "editor.png")
                result["checks"].append("Zone draft editor renders; activity stays stopped and no applied state is invented")
                check(not attempts, "A hardware, process, or sensor operation was attempted")
                check(not callback_errors, "A GTK callback raised an exception")
                result["blocked_access_attempts"] = len(attempts)
                result["ok"] = True
            except Exception as error:
                result["error"] = type(error).__name__ + ": " + str(error)
                result["blocked_access_attempts"] = len(attempts)
            finally:
                if library is not None:
                    library.destroy()
                window.destroy()
                Gtk.main_quit()
            return False

        def timeout():
            result["error"] = "UI check exceeded 30 seconds"
            window.destroy()
            Gtk.main_quit()
            return False

        timeout_id = GLib.timeout_add_seconds(30, timeout)
        GLib.timeout_add(350, run_checks)
        Gtk.main()
        GLib.source_remove(timeout_id)
        result["source_sha256"] = {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
                                    for path in sorted((ROOT / "src").glob("*.py"))}
        check(os.environ.get("HOME") == original_home, "HOME changed during the check")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="Explicit destination for PNGs and verify-gui.json")
    parser.add_argument("--session-environment", action="store_true",
                        help="Read desktop connection variables from the user systemd manager")
    args = parser.parse_args()
    if args.session_environment:
        session_environment()
    output = args.output.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    try:
        result = verify(output)
    except Exception as error:
        result = {"ok": False, "error": type(error).__name__ + ": " + str(error)}
    (output / "verify-gui.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
