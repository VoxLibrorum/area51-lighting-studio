# Third-party references and dependency notices

This document separates public research references from runtime dependencies
and bundled project assets. The project's original code, documentation, and
original project assets are licensed under **GPL-3.0-or-later**, with the gallery
exception described below. See [LICENSE](LICENSE) and
[license scope and provenance](docs/LICENSING.md).

## Public protocol research

Hardware support was informed by public AW-ELC protocol research, OpenRGB's
Alienware controller work, and the projects below. Their implementations are
not bundled with this application. Protocol compatibility and shared hardware
identifiers do not imply endorsement by those projects.

| Reference | Reviewed revision or record | Stated source license / role |
| --- | --- | --- |
| [OpenRGB Alienware controller](https://github.com/CalcProgrammer1/OpenRGB/blob/9c8911c6888a12213901983aace9c96fd0ffc2dc/Controllers/AlienwareController/AlienwareController.cpp) | `9c8911c6888a12213901983aace9c96fd0ffc2dc` | File header: GPL-2.0-or-later; public controller implementation and protocol reference. |
| [OpenRGB AAT2250 report, issue 5822](https://gitlab.com/CalcProgrammer1/OpenRGB/-/work_items/5822) | Issue snapshot reviewed during initial hardware work | Same-model owner observations about addressing, packet bounds, and animation acceptance. These are evidence to validate, not a bundled driver or proof of every local physical LED. |
| [Alienware Aurora Lighting](https://github.com/bhoult/alienware-aurora-lighting/blob/3e10987ac93d9d4e8f5b6765826ad72c6a2da964/alienware-lighting) | `3e10987ac93d9d4e8f5b6765826ad72c6a2da964` | SPDX: GPL-2.0-or-later; protocol and animation-timing reference for a different AW-ELC platform. Its device map is not used as this application's physical map. |
| [AlienFX-linux](https://github.com/tr1xem/alienfx-linux/tree/a16a4164d98d948cd294f3164fa5862cf08f8d12) | `a16a4164d98d948cd294f3164fa5862cf08f8d12` | [Repository license](https://github.com/tr1xem/alienfx-linux/blob/a16a4164d98d948cd294f3164fa5862cf08f8d12/LICENCE): GPL v3, with project notice permitting v3 or later; implementation inspected as a protocol reference. |
| [Alienware RGB Native](https://github.com/lyc-aon/alienware-rgb-native/tree/2f607d4144d15b58ff3a595e5fbd36ab3c25c787) | `2f607d4144d15b58ff3a595e5fbd36ab3c25c787` | [MIT](https://github.com/lyc-aon/alienware-rgb-native/blob/2f607d4144d15b58ff3a595e5fbd36ab3c25c787/LICENSE), copyright 2026 lyc-aon; same-model direct-color protocol comparison. Its transport and streaming implementation are not bundled. |
| [T-Troll alien-tools](https://github.com/T-Troll/alien-tools) | An SDK excerpt and public issue discussion were reviewed; the excerpt's exact revision was not preserved | [Current repository license](https://github.com/T-Troll/alien-tools/blob/master/LICENSE): MIT, copyright 2020 Rik Lain. The current license check is not a pinned license record for the earlier excerpt. No SDK module is distributed here. |

The project should be described as an independent implementation **informed by
public protocol research**, not as a certified clean-room implementation or
the original discovery of the AW-ELC protocol. The source review's scope and
the small animation-timing formula overlap are documented in
[LICENSING.md](docs/LICENSING.md).

## Separately installed runtime dependencies

These components are used through the operating system's packages and normal
runtime interfaces. Their source and binaries are not included in this
repository. The installed distribution's copyright files remain authoritative
for the exact package build and any file-specific notices.

| Component | Use | License information |
| --- | --- | --- |
| Python 3 | Application runtime and standard library | [Python license](https://docs.python.org/3/license.html), including the PSF license and applicable component notices. |
| PyGObject | Python bindings for GTK, GObject, GLib, and GdkPixbuf | [LGPL-2.1-or-later](https://pygobject.gnome.org/). |
| GTK 3 and GdkPixbuf | Interface widgets, drawing integration, and image loading | Primarily LGPL-2.0-or-later / LGPL-2.1-or-later in the tested distribution packages, with additional file-specific notices; [GTK project](https://www.gtk.org/) and [GdkPixbuf project](https://gitlab.gnome.org/GNOME/gdk-pixbuf). |
| Pycairo and Cairo | Color-wheel and map drawing | Tested packages offer LGPL-2.1 or MPL-1.1, with file-specific notices; [Pycairo](https://pycairo.readthedocs.io/) and [Cairo](https://www.cairographics.org/). |
| HIDAPI, hidraw backend | USB HID feature-report communication through the system shared library | [Upstream license choices](https://github.com/libusb/hidapi/blob/master/LICENSE.txt): GPL-3.0, BSD-style, or original HIDAPI license. HIDAPI is not GPL-only. |
| `nvidia-smi` (optional) | Read-only utilization query for supported NVIDIA GPUs | Supplied separately with NVIDIA's driver software under its applicable terms; no NVIDIA executable or driver is distributed here. CPU monitoring does not require it. |

If a future release bundles these libraries or their executables, review and
include the notices, source availability, and other materials required for
that form of redistribution. The dependency list is not a substitute for that
review.

## Project assets and excluded material

- `packaging/area51-lighting-studio.svg` is an original geometric project icon.
  It is covered by GPL-3.0-or-later and contains no embedded manufacturer
  photograph or external asset.
- The UI captures in `docs/screenshots/` use an original neutral schematic.
  These original assets are covered by GPL-3.0-or-later. They illustrate the
  software interface without demonstrating a physical lighting result.
- The six owner-supplied images in [the gallery](docs/gallery/README.md) are
  supplied for public display in this repository and are excluded from the
  project's GPL grant. They show the owner's hardware and working
  application titled **Area-51 Case Lights**, the predecessor to the standalone
  **Area-51 Lighting Studio**. Dell product-reference imagery is visible inside
  the application, including on monitors in the photographs. That imagery
  remains third-party material. Including these captures does not assign a
  redistribution license to the gallery files or underlying artwork.
- Personal map JSON files and other private application state remain excluded.
  No photographs or measured maps are installed as runtime defaults. Gallery
  assets are documentation only.
- Users may import their own case photographs. The application does not
  assign a redistribution license to imported files.

Area-51 Lighting Studio is an independent, unofficial project. Dell,
Alienware, and other product names identify compatibility or dependencies;
their owners have not endorsed this project.
