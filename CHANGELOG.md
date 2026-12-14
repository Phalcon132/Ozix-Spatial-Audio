# Changelog

## Unreleased

- Added an opt-in streaming Music processor with a two-octave EQ and linked peak guard.
- Added stopped-engine mode selection under Advanced, with unchanged audio profile values.
- Kept the Classic graph configuration unchanged and placed Music output attenuation after protection.

- Replaced the Tk frontend with a Qt window, custom half-dB sliders and pill switches.
- Consolidated engine controls and moved presets into the EQ card.
- Removed the main scrollbar while retaining the existing audio process controller.

- Added a compact dark settings layout with grouped EQ, levels, and profiles.
- Added persistent Turkish and English interface languages with live tray translation.
- Removed music measurement from the interface and moved game diagnostics under Advanced.
- Kept preset names and audio preferences independent of the interface language.

## 0.1.0-dev

Initial source export with the existing FIR renderer, ten-band EQ, linked stereo limiter, tray integration, and per-account installer.

- Excluded recordings, reference music, proprietary binaries, and local research archives.
- Disabled music measurement when its optional reference file is absent.
- Required an explicit save request before retrospective diagnostics write audio.
- Preserved the profile collection when saving a new profile fails validation.
- Added a source build, offline regression checks, and component documentation.

The separate music-processing experiment is not included in this version.
