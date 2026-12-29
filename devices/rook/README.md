# Echo Spot 1st gen, 2017 (`rook`)

**Installed and running on one Echo Spot** (2026-11-20; "What works and what is open" below): voice in Home Assistant,
wake word, replies, volume, mic mute. Tracked in [#69](https://github.com/Gamer92000/echo-dot-assist/issues/69). The
Spot has the SoC of the Echo Show 5 and 8 (`checkers`, `crown`) but an older Android: Fire OS 5.5.6.9 is Android 5.1.1
(API 22) on a 3.18.19 kernel with a 32-bit userland, and the install is the Shows' (`INSTALL=boot`, through
`scripts/install-system.sh`, which hands over to `scripts/install-boot.sh`). Porting guide:
[devices/README.md](../README.md); what [crown's page](../crown/README.md) says about the install holds here too.

Model VN94DQ, MediaTek MT8163, round 480 x 480 touchscreen, 2 microphones, camera with a shutter, volume keys, mic mute
(a key on `mtk-kpd` and a latch). No light ring: hassmic draws it as a band along the bottom of the screen. No action
button. Broadcom Wi-Fi and Bluetooth.

## Firmware

Pinned: `update-kindle-rook-304.6.9.0_user_690918120.bin`, Fire OS 5.5.6.9 (`ro.build.display.id` is `LVY48F` on every
5.5.x build; the build is told apart by `ro.build.version.incremental`, `304.6.9.0_user_690918120`), sha256 `616db16d…5aa`
(full value in `device.conf`). The system partition must be exactly this build's: the boot image is made from its
`boot.img` and hassmic links against its libraries.

## Unlock (public: amonet-rook)

By hand, as the [XDA thread](https://xdaforums.com/t/unlock-root-twrp-unbrick-amazon-echo-spot-2017-rook.4754878/)
(R0rt1z2) says: [`unlock.md`](unlock.md). The files of this project's steps go into `firmware/rook/` (not in git):

| File | Source | sha256 |
|---|---|---|
| `update-kindle-rook-304.6.9.0_user_690918120.bin` | Amazon | `616db16d…5aa` |
| `magiskpolicy32` | `lib/armeabi-v7a/libmagiskpolicy.so` of [Magisk v30.7](https://github.com/topjohnwu/Magisk/releases/tag/v30.7)'s APK; the guided setup fetches it | `e5fafc1f…f3a` |
| `firmware/crown/rootfs/` (or checkers', donut's) | another model's unpacked firmware, only for its linker and libc: the policy tool does not start on Fire OS 5.5's (`SEPOLICY_ROOTFS` in `device.conf`; unpack as in [crown's page](../crown/README.md)) | |
| `adbd` | `sbin/adbd` of Google's Android 7.1.1 emulator image (see [crown's page](../crown/README.md)); the guided setup fetches it | see `device.conf` |

**Stop once TWRP shows on the Echo's screen**, and tap **Keep Read Only** if it asks. Nothing of the install writes
`/system` from TWRP except the system image's `dd` below.

**Never write lk, preloader, tee1/tee2 (tz) or any other bootloader partition, and never flash the `.bin` in TWRP**: its
updater-script writes them. An install for this model touches `system` and `boot` only.

## Install

The guided setup does all of it: `scripts/setup.sh rook` (`--dry-run` walks the steps without running any). By hand:

1. **Unpack the firmware**, build: `make DEVICE=rook` (see below).
2. **System partition**: must be 304.6.9.0's (`adb shell getprop ro.build.version.incremental`). Else write
   `firmware/rook/images/system.img` (sha256 `f14d0493…ce8da67`, 1744723968 bytes) to
   `/dev/block/platform/mtk-msdc.0/by-name/system` from TWRP with `dd`, and read it back (`setup.sh` does it in 64 MB
   pieces with a check of each). Wipe cache and data first.
3. **Root boot image**: `scripts/install-boot.sh --boot-only`: the firmware's `boot.img` with root adb, `verify` out of
   the fstab, the policy patched by `sepolicy.rules`, and `hassmic.rc` appended to `init.rook.rc` (Android 5.1's init reads
   rc files from the boot ramdisk only: `RAMDISK_RC` in `device.conf`). Flashed in amonet's hacked fastboot.
4. **Lock down, join Wi-Fi, install**: `scripts/device/lockdown.sh`, then `scripts/wifi-join.sh` (do not join before the
   lockdown: Fire OS would reach Amazon), then `DEVICE=rook scripts/install-system.sh`.

`hassmic.rc` lives in the boot ramdisk here, so an update (push or online) cannot change it: a release that changes
`hassmic.rc` needs `scripts/install-boot.sh --boot-only` again (a bundle's copy in `/system/etc/init` is not read).

Updating later: `scripts/ota-push.sh <echo-ip>` (`DEVICE=rook`). `scripts/install-system.sh --uninstall` turns Alexa's apps
back on and takes hassmic off `/system`.

## What works and what is open

Works on the Echo Spot (2026-11-20): boot into hassmic (40-50 s), Wi-Fi, Home Assistant (ESPHome, encrypted), wake word
"alexa", replies, volume keys, mic mute, the light band. Mute, volume, Bluetooth, Drop In, timer and alarm sounds come
from the stock APKs (`board.earcon_zip`); the wake sound is the built-in blip (as on `crown`, `SpeechInteractionManager`
has only an empty `ban_ui_wakesound`, unless a custom WAV is uploaded on the settings page). Android 5.1 is old: its toolbox lacks `sed`, `tr`, `cut`, `head`, `tail`, `wc`, `pkill`,
`pidof`, `timeout`, `awk`, so the build ships a toybox (`tools/toybox.sh`, `TOYBOX := 1` in `device.mk`) that `main.sh`
puts on the PATH.

So is its way of writing settings. As the user hassmic runs as (uid 1000, `DAEMON_USER`), `settings put system
screen_off_timeout 300000` writes nothing: the command names the provider no calling package to note the write against, and
AppOps answers `java.lang.SecurityException: null from uid 1000 not allowed to perform WRITE_SETTINGS` - on stderr as
"Error while accessing settings provider", with the command exiting 0 (measured 2026-12-27). root and adb's shell get past
it, which is why `ANDROID_SETTINGS` above works and the band's own timeout did not. The band therefore writes it through
`scripts/device/settingsctl.dex` - the same command with the package named, `android`, which uid 1000 holds
(`tools/mksettingsctl.py`, `SETTINGSCTL=1` here; `ring_band.c` asks for it only up to API 22, since the plain command has
always worked on the newer Android Echos, the Shows on 7.1 and 9).

The light band is an arc along the lower edge of the round glass (`board.round_px`), 10 rows by default, up to 120
("Light band" on the settings page).

With hassmic's own screen running on the Spot (`SCREEN` here, `src/ui/`), that same setting is how thick the light
along the edge of the glass is rather than how many rows of strip it takes: `screen.c` hands `board.round_px` to the UI
as `HMUI_ROUND`, and `android.c` then lays the row of colours the core sends each frame round the edge of that glass -
`gfx_ring()` in `src/ui/gfx.c`, index 0 at six o'clock and the rest clockwise, every pixel as bright as it is lit and
no brighter, so a part of the ring that is dark lets what is under it show through. It draws that on a square
translucent layer above every window (`RING_LAYER`: the light crosses the grip's rows at the top of the glass), and
says once at start, as `rd <cx> <cy> <r>` (`src/ui/scene.h`), the circle inside the ring where content may go - which it
logs (`screen: round glass of ...`). The face's clock, its captions and its music bar, the drawer's rows and the
satellite's own pages lay themselves out inside that circle: the music rail as two columns about its middle rather than
one down a masked edge, every row of the search keyboard within the chord its own rows leave, and a page's header below
where the circle begins to cover what stands past the rail. So do the words over every window, what was said and the
reply and the timers: there they grow from the middle of the glass outwards, centred - a round glass has no straight edge
to stand text against - every line as wide as the chord its own rows leave and no wider, and the bar along the reply's
left edge become the same mark along its top. A rectangular Show is given no `rd` at all and keeps its strip of rows along
the bottom, every one of these exactly where it was. `make unit-ui` checks the ring's pixels and all of these layouts, on
the Spot's own numbers (`rd 240 224 230` under a 10-row band, so 480 x 454) - measured 2026-12-28 with the rail stood as
it was, its tiles reached radius 318 where 230 is allowed, which is why none of the five could be read or touched, and
2026-12-29 on the Spot itself with the words laid out by the panel's box: an ordinary question and reply had 131 px of
text standing past the safe circle and a long reply 1091, its line ends under the mask, where every case drawn now keeps
to it (the same pictures, old library and new, photographed off the screen).

The band's rows are still asked for as overscan on a round panel even though our own content no longer needs them: they
keep another app's buttons above the part of the glass nearest the mask, and swiping along them is how Back works. What
they cost is `light_band` rows of the UI layer's height.

The panel speaks multitouch protocol A where every Show's speaks B (measured 2026-12-28 with `getevent -lt
/dev/input/event5`): `mtk-tpd` has no `ABS_MT_SLOT`, reports one contact, and repeats in every report the tracking id it
gave the first finger — `-1` never comes, which is not even in its declared range (0..10).  Whether a finger is down at
all is what `BTN_TOUCH` says, and its lift arrives alone in a report.  Read as protocol B the first lift is unseen and
that gesture never ends, so every touch after it arrives as a move of that one: nothing anywhere can be tapped, and with
the top edge latched as the drawer's, the panel follows the finger wherever it goes (a `DOWN` only ever comes with the
first touch after the UI starts).  `touch.c` takes such a panel by its `BTN_TOUCH` (`proto_a`, which its open decides
from the absbit, `EVIOCGBIT(EV_ABS)` — not from `EVIOCGABS(ABS_MT_SLOT)`, which on this kernel answers an axis the driver
has not with zeroes instead of an error, so by that the panel looks like protocol B); `make unit-touch` covers both
protocols, and the Shows' protocol B path is as it was.

Still open on the round screen:

- toasts and the action sheet still lay out by the panel's box (`widgets.c`).
- what a list carries past the circle - a row's far end, an album grid's outer column - shows only as it scrolls into it.
  That is allowed on purpose: a person reaches it by scrolling, and nothing that stays put does.
- `tools/uishot.c` draws rectangular panels only, so no PC picture shows a round one (it would take an `rd` of its own
  and a mask to draw).

**Known limits**: Amazon's newer Alexa wake word model (the one with a `DETECTION_AUXILIARY` spotter) does not load
here, the page's copy refuses it ("does not load here"): this firmware's `libpryon` predates it. Its own stock "Alexa" and
the Echo model work, as do sound detection and whisper copied from other Echos.

**Open**: the volume curve (the Dot 2's stands in), light sensor, speaker gain, Wi-Fi motion (Broadcom: no module),
Bluetooth (no `/dev/stpbt`; `ttyMT1`), Wi-Fi setup from a phone (Improv needs Bluetooth), "Download from Amazon" (no
device attestation token yet), hassmic's own screen and Kiosk Satellite (Android 5.1).

## Files here

| File | State |
|---|---|
| `device.mk` | OpenSL ES, Pryon, light band, API 22 (`armv7a-linux-androideabi22`), toybox |
| `board.c` | as the Shows', probed on the Echo; speaker gain `HP Driver Gain Volume` stock 9 |
| `device.conf` | 5.5.6.9 pins, `INSTALL=boot`, `RAMDISK_RC`, `SEPOLICY_ROOTFS`, Alexa's packages; `STOCK_APPS_OUT`: System UI and Amazon Communication Services (`tcomm`), the two persistent apps that crash without Alexa's client; the rest of Amazon's apps are only disabled |
| `sepolicy.rules`, `hassmic.rc` | the Shows', appended to `init.rook.rc` |
| `probe.md5`, `stubs/` | from the pinned firmware |
| `setup.sh` | the guided steps, as crown's |

## Unpack the firmware

```sh
unzip firmware/rook/update-kindle-*.bin -d firmware/rook/
mkdir -p firmware/rook/images firmware/rook/rootfs/system
mv firmware/rook/boot.img firmware/rook/images/
python3 tools/sdat2img.py firmware/rook/system.transfer.list firmware/rook/system.new.dat firmware/rook/images/system.img
debugfs -R "rdump / firmware/rook/rootfs/system" firmware/rook/images/system.img   # ownership errors are harmless
```
