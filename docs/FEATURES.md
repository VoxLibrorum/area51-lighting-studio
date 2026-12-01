# Features and evidence

The working application was developed and observed on one modified Alienware Area-51 AAT2250. This document separates implemented functionality, observations from that hardware, and tests performed while preparing the standalone distribution. Successful software tests do not turn unobserved addresses into confirmed bulbs.

| Feature | Implementation and evidence | Boundary |
| --- | --- | --- |
| Individual RGB colors | Exactly 101 controller positions; static anchor plus direct-color packets. The operator observed split colors, individual identification and a rainbow on the development case. | Not all 101 positions produced separately observed physical lights. |
| Selection and paint controls | Numbered grid, multi-selection, color wheel, hexadecimal input, fill and preview patterns. | Grid ordering is an approximation. Painting remains a draft until Apply. |
| Photograph mapping | User-imported PNG/JPEG views, normalized pins, zoom, names, next-unplaced navigation and no-visible-effect annotations. The development map contains 91 distinct positioned IDs. | No photograph or measured map is installed by default. Documentation captures show the owner's working map; its private JSON files are not included. Users map their own hardware. |
| Names and themes | Local names, JSON designs, duplicate-safe theme saves, theme browsing and loading without immediate lighting writes. | Loading a theme keeps current names; opening a design can import its embedded names. Review files before sharing personal labels. |
| Draft persistence | Separate editor draft, local last-applied record and theme/map storage. | Last-applied is not hardware readback. Names/drafts do not have map-style concurrent-edit conflict detection. |
| Identify and Restore | Isolated white preview and restoration of the saved design from before the first preview. The operator observed successful single-position identification. | With no previously recorded design, restoration uses the application's default scene; it cannot recover an unknown preexisting controller program. |
| Solid, breathe and cycle | Native controller effects with adjustable brightness and periods. Color cycling and improved transition timing were observed on the development case. | Hardware transitions may visibly step. |
| Living fire | Seven phase-offset, repeating flicker sections in starter fire palettes. The operator observed and positively assessed the fire effect. | Deterministic repeating animation, not a random physical simulation or streamed video. |
| Named zones | Up to 32 disjoint regions with separate effects, periods, brightness and activity sources. | At most 13 compiled animated selections; custom designs can exceed the controller limit. |
| Double-beat heartbeat | Six-step waveform with a stronger first pulse, softer second pulse and low-glow pause. The operator confirmed a heartbeat around the main vent. | Different physical arrangements and every mixed-effect combination have not been visually validated. |
| CPU/GPU-responsive lighting | Explicit sampling, smoothed CPU-driven timing and NVIDIA GPU-driven brightness; parsing and adaptation have automated coverage. | This is a qualitative workload visualization, not calibrated performance, power, temperature or VRAM measurement. |
| Off | Explicit black and full dimming across all known positions. | Seven faint blue points on the development case remain unresolved; their controlling addresses are unknown. |
| CLI planning and receipts | Hardware-free packet plans; exact-device checks, bounded operations and JSON exchange receipts for real commands. | A receipt establishes accepted communication, not visible appearance or compatibility with another device. |

The [owner-supplied gallery](gallery/README.md) adds three photographs and three
screenshots of the working version titled **Area-51 Case Lights**, before the
standalone **Area-51 Lighting Studio** release. These still images show the
interface and visible lighting at capture time. They do not establish animation
timing, telemetry response, or a new hardware test of the standalone release.

## Automated coverage

The inherited test suite checks:

- Scene validation, exact address coverage, selection limits and volatile-only report construction.
- Partial reads/writes, wrong replies, rejected programs, subprocess timeouts and preserved last-successful state.
- Repeated Identify operations and successful or failed Restore behavior.
- Theme round trips, concurrent duplicate saves, malformed files and unsafe filenames.
- Map round trips, normalized positions, image validation, path containment, concurrent edits and undo.
- CPU intervals, missing or malformed GPU data, timeouts, multiple GPUs, smoothing and bounded scene adaptation.

The hardware tests substitute a fake HID transport and forbid native HID library loading. Fresh standalone installation, launch, screenshot and other release-specific results are recorded separately in the release review. No new physical lighting writes are part of release preparation unless explicitly approved.

## Not implemented or not established

- Support for other Alienware controller models, firmware revisions, operating systems or non-NVIDIA GPU telemetry.
- Automatic firmware flashing, reset, saved controller profiles or startup activation.
- Guaranteed recovery of an unknown hardware state or physical rollback after a partial transfer.
- Independently verified physical bulbs for every reported address or control of the unresolved blue points.
- Rotating-fan displays, persistence-of-vision rendering or holographic effects.
- Video-rate rendering, precision monitoring, automated optical verification or automatic case-map discovery.

The next useful hardware contribution is a carefully documented observation on the exact supported configuration, with an explicit test design and a visual result. Broader compatibility claims should follow separate validation rather than similarity of product names.
