# License review — decision pending

This private review candidate has **no project-wide open-source license grant
yet**. The project owner must select and approve a license before public release.
This document records the engineering provenance review and the available
choices; it is not a license or a legal determination.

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

## Proposed choices

| Choice | Practical intent | Conditions to resolve before applying it |
| --- | --- | --- |
| GPL-3.0-or-later | Keep distributed modifications under the GPL and participate in an established open-source hardware-control ecosystem. | Confirm ownership and any incorporated third-party material; preserve applicable notices and provide the corresponding source required by the chosen terms. |
| MIT | Allow broad reuse, including incorporation into proprietary projects, with attribution and license-notice requirements. | Confirm that all included implementation can be offered under MIT. Any actual GPL-derived implementation requires separate treatment; a new MIT header cannot remove existing obligations. |

**Suggested default for the owner's consideration: GPL-3.0-or-later**, if the
owner wants distributed improvements to remain open. That is a project-policy
recommendation, not a finding that this application is legally required to use
GPL. It also does not cure missing attribution or resolve uncertain origin by
itself. MIT remains a viable option for independently authored material after
the provenance questions have been addressed.

If a later review identifies copied or adapted third-party implementation,
record the affected files, source revisions, original notices, and required
terms before deciding how to distribute those files. Do not replace notices
with a blanket project copyright claim. Selecting a license for newly authored
work does not grant rights over someone else's work.

The [GNU GPL v3 text](https://www.gnu.org/licenses/gpl-3.0.html) describes the
GPL's distribution conditions. The [MIT license text](https://opensource.org/license/mit)
describes its notice and permission terms. [GitHub's licensing guidance](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)
explains why making source publicly visible is not a substitute for choosing
an open-source license.

## Dependency and asset boundary

System libraries retain their own licenses. This source release does not
bundle Python, GTK, PyGObject, Cairo, GdkPixbuf, HIDAPI, or NVIDIA driver
components. A future binary bundle or installer that redistributes those
components needs its own dependency and license review.

The original icon, UI captures, and documentation gallery need a documented
distribution choice alongside the code. The neutral schematic in
`docs/screenshots/` is an illustration, not a manufacturer photograph or proof
of a physical lighting effect.

The owner supplied six images in [the gallery](gallery/README.md) and approved
their inclusion in the private review repository. They depict the working
**Area-51 Case Lights** application and the owner's hardware. Dell
product-reference imagery visible within those captures remains third-party
material. Private-review approval does not grant a new project license or
establish public-release rights for that imagery.

Personal map JSON and other private application state are excluded. No case
photograph or measured map is installed by default. Importing a local image
does not convey rights to redistribute it.

## Before public release

1. Obtain the owner's explicit license choice and confirm the public author or
   maintainer attribution they want to use.
2. Resolve any newly identified third-party implementation or asset rights.
3. Add the approved license text and accurate notices, then review the final
   file list and screenshots.
4. Obtain separate approval before making the repository public or enabling a
   hosted showcase. The owner has authorized upload to the private review
   repository; the project license remains undecided.
