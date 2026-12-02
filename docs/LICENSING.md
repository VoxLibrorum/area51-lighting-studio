# License and provenance

Area-51 Lighting Studio is licensed under the **GNU General Public License,
version 3 or any later version (GPL-3.0-or-later)**, as selected by the project
owner. The full terms are in [LICENSE](../LICENSE) and the
[canonical GNU GPL v3 text](https://www.gnu.org/licenses/gpl-3.0.html).

This grant covers the project's original source code, tests, tools,
installation resources, example configurations, documentation text, original
geometric icon, and neutral illustration and UI captures in `docs/screenshots/`.
Retain applicable notices when redistributing or modifying these materials.
The owner-supplied images in `docs/gallery/` are separate documentation assets
and are **not covered by this GPL grant**, as described below.

## What the review established

The application consists of Python modules, tests, installation resources, and
an original geometric SVG icon. The reviewed upstream applications are not
vendored, imported, or executed by the application. Its runtime dependencies
are separately installed system libraries and, optionally, `nvidia-smi`.

Public AW-ELC protocol reports and implementations informed development. The
review found no substantial verbatim implementation copied from the inspected
upstream sources. The local transport, validation, compiler, persistence, and
interface differ structurally from those sources. This is a bounded source
review, not a clean-room provenance certification or proof that no adaptation
occurred during development.

One specific overlap is the animation tempo relationship: duration divided by
20, bounded to 15–250. The same short formula occurs in Alienware Aurora
Lighting, and the development record identifies that upstream timing finding
as an input to smoother transitions. Shared packet constants, field layouts,
and this small formula should be acknowledged without claiming either that
they automatically require a particular license or that every similarity has
been legally resolved.

Pinned public sources and their stated licenses appear in
[THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md). A source's license is
recorded there as provenance; listing it does not mean its code is included in
this project.

## Dependency and asset boundary

System libraries retain their own licenses. This source release does not
bundle Python, GTK, PyGObject, Cairo, GdkPixbuf, HIDAPI, or NVIDIA driver
components. A future binary bundle or installer that redistributes those
components needs its own dependency and license review.

The GPL-covered neutral schematic in `docs/screenshots/` is an original
illustration, not a manufacturer photograph or proof of a physical lighting
effect.

The owner supplied six images in [the gallery](gallery/README.md) and approved
their public display in this repository. They depict the working
**Area-51 Case Lights** application and the owner's hardware. Dell
product-reference imagery visible within those captures remains third-party
material. These six gallery files are excluded from the code's GPL grant;
their inclusion does not assign a redistribution license to the images or
grant rights over the underlying third-party artwork.

Personal map JSON and other private application state are excluded. No case
photograph or measured map is installed by default. Importing a local image
does not convey rights to redistribute it.
