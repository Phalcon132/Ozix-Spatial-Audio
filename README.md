<p align="center"><img src="teknik/icons/128.png" width="96" alt="Ozix cat wearing headphones"></p>

# Ozix Spatial Audio

Spatial headphone audio and a ten-band equalizer for Linux, built on PipeWire.

Ozix exposes a virtual 7.1 output and renders it to stereo headphones. It includes saved EQ profiles, linked stereo peak limiting, and a system tray controller. The interface supports Turkish and English, including the tray menu. Language changes apply immediately and are saved separately from audio profiles.

This is a development version. The current model and device detection target the Razer BlackShark V3 X USB headset. General headphone support remains in progress. A separate experimental Music processor is available.

![Ozix settings with an example saved Music preset](docs/screenshots/settings-en.png)

## Features

- Eight input channels rendered through sixteen FIR paths at 48 kHz.
- Ten-band EQ with saved profiles, preamp attenuation, and automatic EQ headroom.
- A compact settings window with Turkish and English language selection.
- Optional center-channel gain adjustment for multichannel sources.
- Linked stereo limiter and a final sample ceiling.
- Tray controls, a single application instance, and optional startup at login.
- Reconnection between the supported wired and wireless USB identities of the same headset.

## Requirements

Use a Linux desktop with PipeWire and its PulseAudio compatibility service. The current native plugin targets x86-64 Linux with glibc.

The application needs Python 3.11 or later, PySide6 with QtWidgets, a C compiler, and these PipeWire tools on the command path.

```text
pipewire  pactl  pacat  pw-dump  pw-cli  pw-metadata
```

Optional game diagnostics also use `parec`. `amixer` provides hardware PCM information when available. Diagnostics are described in [docs/diagnostics.md](docs/diagnostics.md).

Fedora, Debian, and CachyOS have hosted earlier versions. This repository export has passed local offline checks. The Qt interface has passed local interaction and rendering checks. This interface revision has not yet been verified in a live desktop audio session.

## Build and run

Build the included stereo limiter and generate the runtime file manifests.

```sh
python3 -B build.py
python3 -B run.py --check-files
python3 -B run.py
```

In the window, press **Başlat** to start the audio engine. Choose **Ozix Spatial Audio** in the desktop sound settings or route an application to it. Begin at a comfortable listening level.

The physical headset volume and the Ozix virtual-output volume are separate controls. A running engine with no audible output can also indicate a low hardware PCM setting. See [docs/troubleshooting.md](docs/troubleshooting.md).

## Install for the current account

Close an existing Ozix instance from its tray menu before updating.

```sh
python3 -B install.py
```

Installation places the application in `~/.local/share/ozix-spatial-audio` and adds a desktop launcher and login entry. It starts the application in the tray. To install without login startup or launching it immediately, use `--no-autostart --no-launch`. The installer does not remove a login entry from a previous installation.

Closing the settings window hides it in the tray. **Çıkış** exits the application. If a tray is unavailable, the window stays accessible.

[Turkish setup and controls](docs/kullanim.md) · [Architecture](docs/architecture.md) · [Development](CONTRIBUTING.md)

## Current limitations

The FIR model represents a fixed calibration. Full THX Spatial Audio equivalence has not been established. Deep-bass extension below 40 Hz is an approximation, and the optional center adjustment depends on the reference profile. System volume percentages do not establish equal acoustic loudness across operating systems.

Under **Advanced**, stop the engine and select **Music candidate (experimental)** to try the revised processor. It uses a two-octave EQ curve and streaming peak protection. The mode can sound louder, especially at lower virtual output levels. Start at a comfortable listening level. The ordinary profiles and Classic mode remain available.

The candidate is opt-in and returns to Classic at the next ordinary application launch. It has been compared with archived digital recordings of one song. Live listening and wider content validation remain pending. See [docs/music-candidate.md](docs/music-candidate.md).

## Project scope

Ozix grew out of measurements and numerical analysis of THX Spatial Audio behavior. Its application code, measured response model, and numerical DSP implementation are included here. Proprietary Windows executables, DLLs, research dumps, personal sessions, and commercial reference tracks are excluded. [Model notes](docs/model.md) explain the origins and limits of the included data.

Ozix is an independent project with no affiliation with Razer or THX.

## License

A project-wide license has not yet been selected. See [THIRD_PARTY.md](THIRD_PARTY.md) for runtime dependencies and component origins.
