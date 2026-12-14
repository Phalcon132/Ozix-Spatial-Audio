# Troubleshooting

## No supported headset

The main application currently recognizes BlackShark V3 X USB product IDs 057d and 057c from vendor 1532. Choose a stereo profile in the desktop sound settings. Bluetooth and other headset families need separate device support.

## Engine running, no sound

Check the application's output route, both physical and virtual mute controls, and the headset's hardware PCM level. On some setups, PCM may return at a low value after startup or reconnection. Ozix records the observed PCM state when `amixer` is available. It does not alter it.

If both direct headset output and Ozix remain silent, check the headset's own power and connection state. A running graph only confirms the software path exists.

## EQ or volume differs between applications

Verify the selected profile, the source application's own EQ and volume, and both output levels. Another effects application on the same route can apply additional processing. The optional center adjustment affects multichannel sources with an active center input.

## Limiter cannot load

Run `python3 -B build.py` with an x86-64 Linux C compiler. The current native build expects glibc. A checkout without the built plugin is not ready to install.

## Tray unavailable

The settings window stays visible if the tray helper cannot connect to a tray host. PySide6 QtWidgets is required for the helper. Complete exit is available from the settings window.
