# From inaccessible case lighting to a physical workload display

An Alienware Area-51 case had functioning lighting hardware, but its owner used
Linux while the manufacturer's lighting application targeted Windows. The goal
was practical: regain control of the existing lights and make the interface
flexible enough to experiment with individual colors, spatial patterns, and
workload-responsive effects.

The project was developed through collaborative human–AI engineering. The human
collaborator supplied the hardware, described the problem, made design decisions,
observed physical results, and manually mapped the visible lights. AI assistance
supported public protocol research, code development, debugging, test design,
and documentation. Decisions were checked against device replies and repeated
physical observations rather than assuming a successful USB write guaranteed the
intended visible effect.

The resulting standalone Python/GTK application connects a draft editor to a
strictly identified USB HID controller. Users can select numbered positions,
name them, import their own case photographs, and place pins where they observe
each light. Photo mapping is separate from themes, so visual designs can change
without losing the physical layout. Individual colors, grouped zones, saved
themes, and controller-native effects make the interface useful beyond a single
color-setting command.

The workload feature extends that same design: CPU utilization adjusts zone
timing, while NVIDIA GPU utilization adjusts brightness. A double-pulse heartbeat
turns selected case lights into a physical visualization of computational activity.
The signals are smoothed and rate-limited; the application does not claim
precision monitoring or modify the workload itself.

The original working version produced user-observed full-case colors, individual
identification, color cycles, fire patterns, and a visible heartbeat on the tested
unit. Manual mapping associated 91 of the controller's 101 positions with visible
locations; ten were recorded as having no visible effect. Seven faint blue points
that persist through Off and reportedly through sleep/shutdown remain unresolved.
Their physical presence does not establish an address mapping or a software fix.

Preparing the project for release adds another engineering dimension: isolating
the working app from the distribution copy, excluding private state and default
photograph maps from the installed application, providing reproducible
installation, and distinguishing prior hardware observations from new
software-only checks. See
[verification](VERIFICATION.md) for measured test results and limitations.

The owner later supplied a [documentation gallery](gallery/README.md) for private
review, showing the working **Area-51 Case Lights** interface and the physical
case. The standalone release is named **Area-51 Lighting Studio**. Dell reference
imagery visible in those captures remains third-party material under public-release
review; the gallery does not install a default map or constitute a new hardware test.

The work demonstrates hardware integration, bounded protocol implementation,
desktop interaction design, data validation, persistent configuration, automated
testing, privacy-conscious release preparation, and clear communication between
physical observations and software changes. It does not claim support for other
Alienware models, undiscovered lighting channels, or proposed rotating displays.
