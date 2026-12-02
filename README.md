# Area-51 Lighting Studio

Design lighting on Linux, map controller positions onto your own case photographs,
and turn selected zones into a physical visualization of CPU and GPU activity.

Area-51 Lighting Studio is an independently developed, standalone Python/GTK
application created through collaborative human–AI engineering. It grew out of a
practical problem: controlling an Alienware case's lighting on Linux when the
manufacturer's control application is designed for Windows.

**License:** [GNU GPL version 3 or later](LICENSE). You can use, study, modify,
and share the software under those terms. See [license scope and provenance](docs/LICENSING.md).

**Tested hardware is deliberately narrow:** Alienware Area-51 AAT2250 chassis,
AW-ELC USB `187c:0551`, platform `0812`, firmware `2.1.13`, on Pop!_OS 22.04 LTS.
Other firmware and Alienware models are unverified and are rejected by the
current guards. This is not a universal AlienFX driver.

## On the owner's desk

![The working lighting editor beside the owner's tower, with a gold vent outline and purple interior](docs/gallery/case-and-app.jpg)

The owner's real setup: a gold-lit vent outline, purple interior, and the
working editor alongside it. These supplied photographs and screenshots show
the development application, titled **Area-51 Case Lights**. The standalone
release is named **Area-51 Lighting Studio**.

| The illuminated tower | The editor on the monitor |
| --- | --- |
| [![Gold vent lighting and purple interior on the owner's tower](docs/gallery/case-gold-purple.jpg)](docs/gallery/case-gold-purple.jpg) | [![The working lighting editor photographed on the owner's monitor](docs/gallery/app-on-monitor.jpg)](docs/gallery/app-on-monitor.jpg) |

| Mapping the side view | Mapping the angled view |
| --- | --- |
| [![Numbered light controls beside a mapped side-view reference](docs/gallery/app-side-map.png)](docs/gallery/app-side-map.png) | [![The power-button position selected on an angled case reference](docs/gallery/app-angled-map.png)](docs/gallery/app-angled-map.png) |

![Saved theme library with the rainbow design selected](docs/gallery/app-theme-library.png)

Click the gallery images to inspect them at full resolution. Imported Dell
reference artwork is visible inside the owner's app views; it is not installed
as a default map. These still images document appearance and the interface,
not animation timing or a measured CPU/GPU response. See the
[gallery captions and provenance](docs/gallery/README.md).

## What it does

- Select individual controller positions or groups, choose colors with a wheel
  or hex input, and give positions meaningful names.
- Import your own PNG/JPEG photographs; identify a position, place its pin,
  and design with the photo and numbered selector side by side.
- Record positions with no visible response without pretending they are
  independently confirmed physical LEDs.
- Edit drafts without immediately changing the case. Apply explicitly, save
  reusable themes, and restore the pre-identification lighting state.
- Use solid colors, breathing, color cycles, repeating fire patterns, and
  double-pulse heartbeat effects, with separate named zones.
- Follow aggregate CPU utilization with pulse timing and NVIDIA GPU utilization
  with zone brightness. Activity sampling is opt-in and rate-limited.
- Compile and inspect lighting packets without accessing the controller.

![Lighting editor showing a labeled illustrative map](docs/screenshots/editor.png)

This is the actual GTK interface rendered with demonstration data. The imported
schematic and its pins are illustrative, not a photograph or measured hardware
map. Screenshots do not demonstrate a physical lighting result. See
[visual provenance](docs/screenshots/README.md).

## Start here

Install the [documented system dependencies](docs/INSTALL.md), then from this
checkout:

```sh
./bin/area51-lighting-cli plan --color 8000ff --brightness 60
./bin/area51-lighting-studio
```

The first command only prints a packet plan. Opening the editor does not send
lighting commands or start telemetry. A fresh installation starts with an empty
photo map. Click **Import photo** and choose a PNG or JPEG saved on your computer.
Use your own photograph, or look on your case manufacturer's product page for a
reference image; a straight-on side or front view is useful for placing pins.
Imports stay on your computer—nothing is uploaded. No case photograph or
personal map is installed by default; the owner's gallery is documentation.

For a per-user installation with ten starter themes:

```sh
/usr/bin/python3 -B install.py --dry-run --seed-themes
/usr/bin/python3 -B install.py --seed-themes
```

The installer does not install system packages, alter device permissions, start
a service, or launch the app. Device access is a separate, narrowly scoped
[setup step](docs/INSTALL.md#controller-access).

## Documentation

| Topic | Guide |
| --- | --- |
| Install, device access, and removal | [Installation](docs/INSTALL.md) |
| Photos, mapping, themes, zones, and workload lighting | [Usage](docs/USAGE.md) |
| Exact tested hardware and unresolved observations | [Compatibility](docs/HARDWARE.md) |
| Implemented versus physically observed behavior | [Feature inventory](docs/FEATURES.md) |
| Code, packet flow, and storage | [Architecture](docs/ARCHITECTURE.md) |
| Tests, validation, and limits | [Verification](docs/VERIFICATION.md) |
| Owner's app screenshots and illuminated case | [Gallery](docs/gallery/README.md) |
| The problem, process, and outcome | [Project case study](docs/CASE_STUDY.md) |
| Public research and system dependencies | [Third-party notices](THIRD_PARTY_NOTICES.md) |
| GPL-3.0-or-later, scope, and provenance | [Licensing](docs/LICENSING.md) |

## Engineering approach

Public AW-ELC protocol research informed an independent implementation with
strict device identification, scene validation, bounded packet construction,
reply checks, and local operation receipts. The human collaborator supplied the
problem, design priorities, physical observations, light mapping, and visual
acceptance. AI assistance supported research, implementation, debugging,
documentation, and tests. Iterative observations—including commands that produced
no visible change—helped keep compatibility claims grounded.

The heartbeat visualizes computational activity. It is a smoothed, approximate
indicator, not a precision instrument. Decorative lighting does not change fan
speed, thermal limits, or workload behavior.

## Limitations

This program is distributed without any warranty, including the implied
warranties of merchantability or fitness for a particular purpose. See the
[GNU General Public License](LICENSE) for details.

The controller exposes 101 positions; that does not establish 101 separately
visible bulbs. Native animations have a selection budget, fades can visibly
step, and complex designs can be rejected. Stopping activity leaves the last
native effect running; use Apply or Off to change it. Power cycles may require
reapplying a design.

Stop other RGB applications before writing. This app serializes its own commands
but cannot coordinate with other tools. A timeout or rejected transaction can
leave the lights partially updated. Only volatile lighting commands are used;
firmware flashing, controller reset, and saved startup profiles are not exposed.

This independent, unofficial project is not affiliated with or endorsed by Dell
or Alienware. Manufacturer names identify tested hardware. Dell reference
imagery visible inside the owner's captures remains third-party material;
see [asset provenance](docs/gallery/README.md#provenance-and-review-status).
