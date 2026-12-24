# HyperX NGENUITY Linux

**Control your HyperX headset and HyperX monitor on Linux:** equalizer, spatial sound, battery,
microphone, brightness, color modes, crosshair and more, in one app. It also supports HyperX
mice, keyboards, microphones and mouse pads.

### [⬇ Download](https://github.com/aynmen/hyperx-ngenuity-linux/releases/latest)

![Headset page with battery, volume, spatial sound and equalizer](https://raw.githubusercontent.com/aynmen/hyperx-ngenuity-linux/main/docs/headset.png)

> Unofficial. Not made, supported or endorsed by HP or HyperX. HyperX and NGENUITY are their
> trademarks.

## Why this exists

HyperX NGENUITY is made for Windows, and **there is no official Linux version**. On Linux, HyperX
owners are left without the equalizer, the headset settings and the monitor controls they
have on Windows. This app was made to fill that gap, and is published so that anyone with HyperX
gear on Linux can use it.

## Headset

- Equalizer with 7 presets and your own 10-band presets. Changing it does not pause your music.
- Spatial sound
- Battery level and charging
- Volume, microphone and mic monitoring (hearing yourself)
- Automatic power off

What appears depends on what your headset can do.

## Monitor (Armada 25 and 27)

- Brightness, contrast, sharpness and custom color
- Color modes: Gaming, Standard, Warm, Cool, Cinema, Native and Vivid
- FPS counter and crosshair
- Response time, FreeSync and input source

![Monitor picture settings](https://raw.githubusercontent.com/aynmen/hyperx-ngenuity-linux/main/docs/monitor-picture.png)
![Monitor gaming tools with FPS counter and crosshair](https://raw.githubusercontent.com/aynmen/hyperx-ngenuity-linux/main/docs/monitor-gaming.png)

## Also

- Lighting, DPI and polling rate for many HyperX mice, keyboards, microphones and mouse pads
- Profiles that can switch by themselves when a game starts
- Starts with the computer, hidden in the tray
- 14 languages: English, Arabic, Spanish, French, German, Portuguese, Italian, Russian, Turkish,
  Hindi, Indonesian, Chinese, Japanese and Korean

## Install

![Setup window](https://raw.githubusercontent.com/aynmen/hyperx-ngenuity-linux/main/docs/setup.png)

1. Download `HyperX-NGENUITY-Linux.tar.gz` from the
   [latest release](https://github.com/aynmen/hyperx-ngenuity-linux/releases/latest).
2. Extract it with your file manager.
3. Double-click **HyperX NGENUITY Linux** and press **Install**. If your system asks, choose to
   run it. If nothing opens, right-click the file and choose *Run as a Program*, or allow running
   it in its properties.

Your password is asked for once, to allow access to the devices. To remove the app, open the
file again and press **Remove**.

### Requirements

- A 64-bit Intel or AMD computer
- PipeWire and `pactl`, for the equalizer and spatial sound

| Distribution | Result |
|---|---|
| Ubuntu 24.04, Debian 12 and 13, Fedora, openSUSE Tumbleweed, Arch | Works |
| Ubuntu 22.04 | Works; no equalizer or spatial sound with its default PulseAudio |
| Alpine, NixOS, ARM computers | Not supported |

These were tested in containers with a simulated sound device. On a real computer the app was
tested on CachyOS with KDE Plasma.

## What has really been tested

Only the **Cloud III Wireless** and the **Armada 27** were tested on real hardware. The app
knows 57 other HyperX models and the Armada 25. They follow how NGENUITY talks to them and were
tested only in simulation, so some may not work correctly. If you have one,
please [open an issue](https://github.com/aynmen/hyperx-ngenuity-linux/issues) and say what works.

Not included: firmware updates, key remapping, macros, a color for each key, RAM lighting, the
3-in-1 dongle, and DPI for the wired Pulsefire Haste, Core, Surge, Raid and FPS Pro.

## For developers

- Run from source: install PySide6, then run `gcc -O2 -shared -fPIC -o limiter.so limiter.c -lm`
  in `app/` and start `python3 app/main.py`
- Tests: `python3 tests/test_devices.py` and `python3 tests/test_robust.py`
- Setup file: see [packaging](https://github.com/aynmen/hyperx-ngenuity-linux/blob/main/packaging/README.md)
- Translations: `app/locales/`

The device drawings are original. No HyperX pictures or program files are included.

## Credits and license

- The Cloud III Wireless protocol comes from
  [HyperHeadset](https://github.com/LennardKittner/HyperHeadset) (MIT, © 2023 Lennard Kittner).
- Spatial sound uses the KEMAR measurements by Bill Gardner and Keith Martin, MIT Media Lab.
- The setup file contains Python, Qt and PySide6; see
  [their licenses](https://github.com/aynmen/hyperx-ngenuity-linux/blob/main/packaging/licenses/README.txt).

The app's own code is under the [MIT license](https://github.com/aynmen/hyperx-ngenuity-linux/blob/main/LICENSE).
