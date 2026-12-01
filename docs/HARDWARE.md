# Hardware compatibility

Support is intentionally limited to the controller configuration actually used during development. This is an independent, unofficial project and is not affiliated with or endorsed by Dell or Alienware.

## Confirmed development system

| Item | Observed configuration |
| --- | --- |
| Case | Alienware Area-51 AAT2250 tower |
| Lighting controller | Alienware AW-ELC USB `187c:0551` |
| Platform reply | `0812` |
| Reported controller positions | 101, numbered `0`–`100` |
| Firmware | `2.1.13` |
| Operating system | Pop!_OS 22.04 LTS |
| Python | System Python 3.10.12 |
| Local modifications | Replacement motherboard and replacement non-RGB fans |

The working application was exercised on this system before standalone release preparation. The staged distribution's tests and screenshots can verify software behavior without writing to the controller. They do not constitute a new hardware validation of the packaged release.

The exact required HID report descriptor is:

```text
0600ff0901a101150026ff00750895210901810009019100c0
```

The transport requires exactly one matching controller, rejects a different descriptor or an unexpected device node, and checks the platform, count and firmware before transmitting lighting changes. A similarly named Alienware case, a matching vendor ID, or a different firmware version is insufficient evidence of compatibility. Other Area-51 generations, Aurora systems, other controllers, other firmware, and other operating systems have not been validated for this release.

## Addresses are not a universal physical map

The controller reports 101 addressable positions. That does not establish 101 independently observed physical bulbs. A position may represent a light or fixture, an unconnected output, or an address whose behavior is not yet understood.

On the development case, the operator assigned photograph positions to 91 distinct IDs. Ten were marked **No visible effect** during that mapping:

```text
53, 59, 71, 77, 83, 89, 95, 98, 99, 100
```

These are observations from one modified case, not a universal exclusion list. The application does not disable these IDs or omit them from a whole-case Off command. A new installation starts without those personal mappings or annotations. Identify each address on your own hardware and record what you see.

The numbered grid and predefined ordering are a convenient approximation, not an electrical diagram or a verified physical topology. For example, the development map placed a power-button light at ID 65. Do not assume every ID below 96 belongs to a continuous vent strip. Photograph pins and operator observations supply the physical meaning.

## Recorded limitations and unsuccessful experiments

- Native programs have a 13-selection limit, and each selection contains at most 25 IDs. Static colors avoid the selection limit through direct-color commands after a valid anchor program. Animated designs must fit the limit.
- An empty native animation was not a working basis for direct colors on the tested controller. The implementation retains a valid anchor instead.
- Animated transitions can show hardware stepping. Slower timing improved the observed appearance; frame-perfect fades and arbitrary video-rate streaming are not provided.
- The compiler bounds selections and report sizes. Acceptance of every possible combination of native animation steps is not established. Controller rejections are reported rather than treated as success.
- Seven extremely dim blue points were observed near the front vent and remained visible during ordinary lighting Off, sleep and shutdown. Their physical positions have **not** been assigned to controller IDs. Native red, green and blue tests on seven candidate IDs produced no visible change, while a known address responded separately. These observations do not establish additional addresses, a second controller, defective components or a software remedy. Visibility with mains power disconnected was not reported.

## Access and operational behavior

Use the supplied narrow udev rule for this VID/PID and an active local desktop session. Do not make all hidraw devices world-writable or run the whole GUI as root. The rule grants access only to the matching USB device; it does not grant access to other motherboard, fan, hub, mouse or keyboard controllers.

The application sends volatile lighting settings and reads controller identity. It does not modify controller firmware or persistent startup profiles. Settings may need to be reapplied after a power cycle. Whole-case Off requests black and full dimming for all 101 known positions; it cannot guarantee that every visible source of light in the chassis is controlled by this device.

Stop other RGB control software before sending commands. Transfer failures or process interruption may leave partially applied lighting. The application's saved last-applied state is a record of accepted commands, not independent confirmation of every physical light.

## Reporting another configuration

For a compatibility report, provide the operating system, application version, exact case/controller identity, firmware and the error text. Remove personal paths and other unrelated information from reports or photographs. Do not bypass identity guards or scan unknown addresses merely to make a different device pass. A new configuration needs protocol inspection and separately authorized physical testing before it can be called supported.
