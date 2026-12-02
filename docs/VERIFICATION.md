# Verification record

Prepared on 2026-12-01 using Pop!_OS 22.04 LTS and system Python 3.10.12.
This record distinguishes software checks of the standalone copy from physical
observations made during development of the original working application.

## Automated checks

The standalone source passed **128 unit tests** in the final release-preparation
run (8.722 seconds). The inherited suite contains 123 tests; five additional
release tests exercise installation, duplicate-install rejection, dry-run
behavior, isolated XDG storage, and literal special characters in install paths.
No real HID library is opened by the mocked
transport tests.

Run from the repository root:

```sh
PYTHONPATH=src /usr/bin/python3 -B -m unittest discover -s tests -v
```

The install tests create and remove temporary directories. They install to a
prefix containing spaces, seed themes only in temporary XDG data, execute the
installed CLI from an unrelated directory, and confirm planning creates no
hardware-state directory. They do not modify the active installation, system
packages, udev rules, or desktop launcher.

Additional checks during preparation:

- Python source and tests parsed successfully with the interpreter's AST parser.
- Both checkout shell launchers passed `sh -n`.
- Generated desktop entries passed `desktop-file-validate` with seven path
  variations including spaces, quotes, percent signs, and backslashes.
- All 11 example JSON designs normalized and compiled into 34-byte packets.
- The original geometric SVG parsed successfully.
- Original application file hashes matched the pre-preparation baseline.

## GUI verification and presentation

`tools/verify_gui.py` launches its own actual GTK window with fresh temporary XDG
data, state, config and cache directories. HOME is unchanged. It refuses to
construct the window if application storage escapes those directories, and
blocks transport discovery, hardware operations, subprocess launching and sensor
sampling. Blocked operations raise; no successful hardware response or measured
utilization is invented.

The helper exercises synchronized numbered/photo selection, painting, naming,
pin placement, zoom, theme loading and zone-editor presentation. It renders the
allocated GTK widgets into Cairo PNGs using an original, labeled illustration.
It does not capture unrelated desktop pixels. See
[the screenshot record](screenshots/README.md) and `screenshots/verify-gui.json`
for the actual result and source hashes.

To repeat from a desktop session:

```sh
/usr/bin/python3 -B tools/verify_gui.py --output /tmp/area51-ui-review
```

The helper does not need physical lighting access. An optional
`--session-environment` reads only the desktop connection variables from the
user's systemd manager; it does not print the environment.

## What these checks do not establish

- No physical lighting writes were performed for release preparation. The
  staged transport differs from the original in its state-path import; packet
  behavior remains covered by the inherited tests.
- Installation was isolated into a temporary prefix on the existing host,
  not validated on a freshly provisioned OS or another distribution.
- Dependency installation and udev setup instructions were reviewed, not run.
- The software tests do not establish new firmware or hardware compatibility.
- CPU/GPU parsing and adaptation are tested; these runs do not benchmark live
  telemetry or prove an instantaneous physical response under every workload.
- The isolated UI captures in `docs/screenshots/` show real widgets with
  illustrative data. The separate [owner-supplied gallery](gallery/README.md)
  contains three photographs and three screenshots of the working prototype
  titled **Area-51 Case Lights**. Adding those owner-supplied gallery images
  did not involve new hardware writes or tests. Stills do not establish
  animation timing or workload response, and no video is included.
- Pattern-based confidentiality scans and manual review reduce exposure risk
  but cannot provide an absolute guarantee about every possible secret format.

No unit-test failure was observed in the recorded runs. Review did uncover and
correct an installer desktop-entry quoting defect for literal backslashes and
a photo-pin drawing defect that could join consecutive pins with stray lines.
Both fixes are confined to the staged release. Remaining product and
hardware limitations are listed in [HARDWARE.md](HARDWARE.md) and
[FEATURES.md](FEATURES.md). The owner selected GPL-3.0-or-later and authorized
public repository visibility. See [license scope](LICENSING.md).
