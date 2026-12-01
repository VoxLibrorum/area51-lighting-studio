# Architecture

Area-51 Lighting Studio is a local Python application with a GTK 3 desktop interface and a separate command-line hardware transport. It does not need an account, web service, private research framework, or network connection to operate.

## Components

| Module | Responsibility |
| --- | --- |
| `gui.py` | Draft editor, selection, theme browser, command lifecycle, optional activity updates |
| `color_wheel.py` | Cairo color wheel and color selection |
| `photo_map.py` | GTK photograph view, zoom, normalized pins, selection and annotation |
| `case_map.py` | Validated map documents, image import, atomic persistence and edit history |
| `zone_controls.py` | Nonmodal editor for named, disjoint lighting regions |
| `themes.py` | Theme validation, listing, duplicate-safe saves and starter design definitions |
| `scenes.py` | Design normalization and compilation to bounded controller reports |
| `telemetry.py` | Read-only CPU/NVIDIA GPU sampling, smoothing and scene adaptation |
| `case_lights.py` | CLI, device identity checks, serialization, HID exchanges and operation receipts |
| `paths.py` | Standalone per-user XDG state and data locations |

The GUI finds its transport beside its own source file. Internal modules use ordinary local imports; there is no dependency on the development environment's engineering instruments.

## Drafts, photographs and hardware are separate

Painting, mapping, naming and theme loading affect local data. They do not implicitly send lighting commands. Opening the application neither applies the draft nor starts activity sampling. Applying a design, identifying an address, restoring an identification preview, turning lighting off, or explicitly starting activity updates initiates hardware interaction.

A scene is versioned JSON containing exactly 101 RGB colors, global brightness, a global effect, a period, optional names and up to 32 named zones. Each zone has a list of controller IDs, an effect, a period, relative brightness and a source (`fixed`, `cpu` or `gpu`). Zones cannot overlap. Themes add descriptive metadata around the same validated design.

The editable draft, address names and last successfully applied design are persisted separately. The last-applied record describes commands accepted by the controller; it is not a readback of physical illumination. The first Identify operation saves the preceding design. Further identification previews keep that original checkpoint. A successful Restore reapplies it; successful Apply or Off ends the preview.

Photograph maps are independent version-1 JSON documents. Each of up to 32 views records a relative image path and ID-to-coordinate mappings, with coordinates normalized to `[0, 1]`. A separate list records IDs with no observed effect. Images are copied into the map's image directory using content-derived filenames. Import accepts bounded PNG/JPEG files, validates decoding and limits dimensions. The importer preserves original image bytes, including any embedded metadata: sanitize copies before sharing them publicly.

Map saves check for concurrent changes, use an advisory lock and atomic replacement, and retain up to 100 undo states in memory. Theme saves publish a new filename without replacing an existing theme. Map undo is session-local. Names and editor drafts do not provide the same concurrent-edit conflict detection as maps.

## Compilation and transport

Scene validation runs before hardware access. Compilation groups animated positions by color, effect and period, splitting selections into at most 25 IDs. The supported controller permits at most 13 native selections. A design exceeding that limit is rejected before transmission. Independent static colors use a valid one-position anchor animation followed by direct-color reports; mixed designs animate only the relevant IDs and directly set the remaining positions.

Global and zone brightness combine before per-position dimming. Positions colored black receive explicit full dimming. Native effects execute in the controller and can continue after the GUI exits. Fire is a deterministic, phase-shifted repeating waveform; it is not randomly streamed video.

The CLI discovers exactly one matching Linux HID device through sysfs, checks its report descriptor, opens it through `libhidapi-hidraw.so.0`, and validates platform, position count and firmware replies before lighting writes. The hardware contract is documented in [Hardware compatibility](HARDWARE.md).

Each report is 34 bytes, including the HID report-ID byte. The implementation checks transfer lengths and expected response fields, including the controller's program-acceptance result. An operation receipt is updated as exchanges progress. Only volatile animation, color and brightness commands are implemented; there are no firmware flashing, startup-profile, erase or reset operations.

A per-user advisory lock serializes commands sharing the same state directory. It does **not** coordinate with other RGB programs, another user, the original development application, or instances using different state roots. Stop other lighting controllers before using hardware commands.

The CLI runs hardware work in a subprocess with a 30-second timeout. The GUI runs the CLI asynchronously with an additional timeout. A failed or interrupted command can leave a partially changed case. The application reports failure and preserves the preceding last-successful state; it does not claim an automatic physical rollback. Stop competing programs, then explicitly Restore or reapply a design when appropriate.

## Activity as physical telemetry

CPU activity uses differences between aggregate `/proc/stat` counters. The first reading has no valid interval, and unavailable readings remain unavailable rather than becoming zero. GPU activity uses a bounded, shell-free `nvidia-smi` query with a two-second timeout. Multiple NVIDIA GPUs are represented by the busiest valid reported utilization, with partial availability identified.

The GUI samples approximately every three seconds while activity is enabled. An exponential moving average with weight 0.25 smooths valid readings. Changed designs are sent at most once every 15 seconds. CPU-sourced zones shorten their configured periods toward 40% of the idle period, with a two-second minimum. GPU-sourced zones vary brightness from roughly 35% to 100% of their configured peak. Quantization suppresses small changes. Missing sensors restore that zone's configured fixed settings.

Adaptation always starts from the configured design rather than the last adapted result. Editing the draft or manually applying, identifying, restoring or switching off lighting stops automatic activity updates. Closing the GUI stops sampling; the final native lighting effect continues until another command or power change replaces it. This is a qualitative visualization of utilization, not a measurement of watts, temperature, GPU memory occupancy or exact performance.

## Dependencies and verification boundaries

Core validation, compilation, persistence and CLI orchestration use Python's standard library. Desktop presentation and photo decoding use GTK 3, PyGObject, Cairo, GdkPixbuf, Gio and GLib. Physical communication additionally needs the hidraw HIDAPI shared library and narrowly scoped device access. NVIDIA telemetry is optional and needs a functioning driver-provided `nvidia-smi`; other GPU vendors are not implemented.

The automated tests cover scene bounds, packet contents and addressing, transport failures, identification restoration, theme persistence, image/map validation, telemetry parsing and adaptation. Hardware tests use a fake HID object and block native HID loading. Unit tests do not establish physical appearance, compatibility with other devices or complete GTK interaction coverage. See [Features and evidence](FEATURES.md) for that distinction.
