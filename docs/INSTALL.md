# Installation

## Environment

The working application was tested on Pop!_OS 22.04 LTS with system Python 3.10.12,
GTK 3, and the exact controller described in [HARDWARE.md](HARDWARE.md).
Other distributions have not been verified. Python 3.10 or newer is the intended
baseline; newer interpreter versions have not been tested in this preparation.

On a compatible Debian/Ubuntu-derived desktop, the dependencies are:

```sh
sudo apt install python3 python3-gi python3-cairo python3-gi-cairo gir1.2-gtk-3.0 libhidapi-hidraw0
```

Use `/usr/bin/python3`, which can access the distribution's GI bindings. This
source release has no pip dependency or wheel. A virtual environment without
system packages may not find GTK. NVIDIA GPU telemetry optionally uses the
existing driver's `nvidia-smi`; it does not require CUDA, a model, or internet.
CPU telemetry reads `/proc/stat`. Missing GPU readings do not prevent editing.

## Run from a checkout

```sh
./bin/area51-lighting-cli plan --color 8000ff --brightness 60
./bin/area51-lighting-studio
```

`plan` and `plan-scene` never open the controller. Opening the GUI does not change
the lights. There is no automatic service or startup registration.

## Install for your desktop user

```sh
/usr/bin/python3 -B install.py --dry-run --seed-themes
/usr/bin/python3 -B install.py --seed-themes
```

The default prefix is `~/.local`. The installer writes:

| Location under the prefix | Purpose |
| --- | --- |
| `lib/area51-lighting-studio/` | Ten runtime Python modules |
| `bin/area51-lighting-studio` | GUI launcher |
| `bin/area51-lighting-cli` | CLI launcher |
| `share/applications/area51-lighting-studio.desktop` | Application menu entry |
| `share/icons/hicolor/scalable/apps/area51-lighting-studio.svg` | Original geometric icon |

If `~/.local/bin` is not on your PATH, launch using the complete path. The menu
entry may require a desktop session refresh. A custom `--prefix /absolute/path`
is supported, including paths containing spaces. A custom prefix's menu entry is
not automatically discovered unless its `share` directory is included in
`XDG_DATA_DIRS`, or you install that entry in the desktop's application directory.
The launcher itself can always be run by its complete path. Run as a regular user.

The installer refuses to overwrite an existing installation. It does not upgrade
or uninstall automatically. Inspect and remove only the five installation items
above before reinstalling, keeping your separate data folders. An interrupted
installation may leave some of those items and will require the same review.
No user data is removed by the installer.

`--seed-themes` explicitly writes ten starter themes to the user's data directory.
It preserves existing files by choosing numbered filenames. Without that flag,
no themes are installed; example files can be opened directly from `examples/`.

## Controller access

The packaged rule grants access to the **active local desktop session** for
`187c:0551` only. It neither grants access to every HID device nor uses mode 0666.
Review `packaging/70-area51-lighting-studio.rules`, then install it if needed:

```sh
sudo install -m 0644 packaging/70-area51-lighting-studio.rules /etc/udev/rules.d/70-area51-lighting-studio.rules
sudo udevadm control --reload-rules
```

Reboot normally to have the rule applied to the internal device. No live device
rebind is necessary. If another rule is already installed for this controller,
review it before adding a duplicate. The application itself runs without sudo
and stores no credentials. No permission changes were performed during release
preparation.

This setup depends on udev/logind. A remote SSH session alone may not receive the
active-seat ACL. Remote operation and headless deployment are not validated;
do not solve that limitation by granting every user unrestricted HID access.

After access is configured, `area51-lighting-cli info` queries the device identity.
It sends query reports and creates a receipt but does not program lighting.
The app rejects unexpected descriptors, platform IDs, firmware, or position count.

## Settings and backups

| Default location | Contents |
| --- | --- |
| `~/.local/state/area51-lighting-studio/` | Draft, names, last-applied record, identification checkpoint, operation receipts, lock |
| `~/.local/share/area51-lighting-studio/themes/` | Named theme JSON files |
| `~/.local/share/area51-lighting-studio/case-map/` | Map JSON and copied imported images |

Absolute `XDG_STATE_HOME` and `XDG_DATA_HOME` override the respective base
directories. Relative overrides are ignored per the XDG convention. Back up both
the state and data directories. Themes do not replace photo positions.

Earlier local prototypes used different paths. This release does not read or
migrate their data automatically. Use Open design for selected JSON files and
import your own photos; retaining an existing map requires copying its entire
folder, including images, into the new map directory while the app is closed.
Stop other RGB tools before applying from this version: separate versions do
not share a lock.
