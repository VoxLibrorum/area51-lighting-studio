# Using Lighting Studio

## Design, then apply

The wheel, hex field, numbered positions, and photo pins edit a draft. Choose
one or more positions, set a paint color, and use Paint selected. Pattern tools
prepare solid, alternating, rainbow, or gradient colors. Adjust global brightness
and effect timing, then Apply draft to write the controller.

Opening the app, changing selections, saving a theme, or placing a pin does not
program the lights. The draft autosaves separately from the last-applied record.
The latter records what the app sent; it is not a readback of actual light output.

## Identify and name positions

Select one numbered position and use Identify selected. This temporarily turns
the other positions off and highlights the selection in white. Enter a name
based on what you see. Restore lighting returns to the state recorded before the
first identification in that sequence. With no previously recorded state, the
fallback is the default purple design at 60%; the app cannot recover unknown
settings sent by another tool.

Apply or Off ends identification. Restoration replays a recorded design; it does
not restore the exact animation phase or an ongoing activity sampling session.

## Map your case

Bring your own case image. Take a photograph, or look on your case manufacturer's
product page for a useful reference image and save it locally as PNG or JPEG.
A straight-on side or front view makes pin placement easier. The app imports
from your computer and keeps the image locally; it does not upload it or fetch
stock images. You can also use the numbered controls without an image.

1. Import your own PNG or JPEG into Case photo. A fresh installation has no
   manufacturer picture or preassigned physical positions.
2. Select an address in the numbered selector and identify it on the case.
3. Enable Tag selected and click the observed location on the picture.
4. Turn tagging off to select pins normally. Ctrl-click toggles multiple pins.
5. Use Next unplaced to continue. Identification remains a separate explicit
   action; advancing does not flash a light automatically.

Zoom, pan, show pin numbers, remove a pin, or undo recent map edits as needed.
Each image has its own positions. Mark No visible effect when a command has no
visible result; that is an observation, not proof of a missing or defective LED.
The numbered selector's loop arrangement is an approximation, not a stock wiring
diagram. Custom mappings record what is actually visible on your unit.

Imported originals are copied into the map folder. The app does not strip EXIF
metadata; review photos and metadata separately before sharing them. Image size
and decoded dimensions are bounded. Concurrent map edits from another window
are rejected rather than silently replacing each other.

## Themes and zones

Themes opens the local collection. Load into draft, then Apply draft when ready.
Saving an existing title creates a numbered copy. Loading a theme preserves your
current position names; the theme's archived names remain in its JSON file.
Save design file/Open design exchange scenes without using the theme library.

Zones assigns an effect, brightness, timing, and activity source to selected
positions. Select positions in either main view and choose New from selection.
Use current selection explicitly replaces a zone's membership; browsing other
positions does not. Save zone to draft, then apply the complete draft.

Zones cannot overlap. Unassigned positions use the global effect. Zone brightness
multiplies global brightness. Up to 32 named zones are supported, but native
animation compilation has a stricter budget of 13 selections, each holding up to
25 positions. Different colors/effects/timings can consume additional selections.
An over-budget design is rejected before device access.

## Effects

| Effect | Behavior |
| --- | --- |
| Solid | A separate steady RGB color for each position |
| Breathe | Fade toward black and back |
| Color cycle | A repeating palette sequence |
| Living fire | A deterministic, repeating uneven flicker; not a random fire simulation |
| Heartbeat | A stronger pulse, softer second pulse, and low-glow pause |

Native effects continue in the controller after the app closes. Slower periods
can make stepping less conspicuous. The period controls the complete sequence,
not a guaranteed number of visually perfect heartbeats per minute.

## Physical workload display

For a zone, choose Fixed, CPU, or GPU. CPU adjusts its effect period; GPU adjusts
its brightness. Heartbeat makes CPU activity visible as a changing pulse rhythm.
GPU means utilization, not VRAM allocation, temperature, or electrical watts.

Check usage reads sensors without changing lights. Start activity explicitly
enables monitoring and hardware updates while this GUI stays open. It samples
approximately every three seconds, smooths changes, and writes changed designs
at most once every 15 seconds. This is a rate-limited visualization of current
activity, not a frame-by-frame performance meter.

CPU timing ranges from the configured period at idle toward 40% of that period
at full utilization, with a two-second minimum. GPU brightness ranges roughly
from 35% to 100% of the configured zone peak, in quantized steps. Global brightness
remains the cap. With multiple NVIDIA GPUs, the busiest reporting device is used.
Unavailable readings are shown and use the configured fixed setting, not zero.

Stop activity or close the window to stop following usage. The last native effect
keeps running. Apply draft returns to the configured fixed settings; Off sends
black and full dimming. Manual lighting actions stop activity monitoring.

## Command line

The following are planning commands and do not access hardware:

```sh
area51-lighting-cli plan --color 8000ff --brightness 60
area51-lighting-cli plan-scene --file examples/purple-heartbeat.json
```

These commands **do write physical lighting**; use them only when ready:

```sh
area51-lighting-cli apply --color 8000ff --brightness 60
area51-lighting-cli scene --file examples/purple-heartbeat.json
area51-lighting-cli identify-led --zone 47
area51-lighting-cli restore
area51-lighting-cli off
```

On error, read the reported operation receipt. A failed transaction may have
partially changed the case; no automatic rollback is claimed. Do not run another
RGB writer concurrently. Known unresolved physical observations are documented
in [HARDWARE.md](HARDWARE.md).
