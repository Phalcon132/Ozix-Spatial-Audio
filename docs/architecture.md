# Audio architecture

The engine runs a separate PipeWire filter-chain process. The Qt settings window sends validated parameter requests to the engine. A Qt helper owns the tray icon. File-based requests and process identity checks restrict parameter updates to the owned filter.

```mermaid
flowchart LR
    A[7.1 virtual sink] --> B[Optional center gain]
    B --> C[Sixteen FIR paths]
    C --> D[Stereo sum]
    D --> E[EQ headroom and preamp]
    E --> F[Ten peaking filters per ear]
    F --> G[Output attenuation]
    G --> H[Linked stereo limiter]
    H --> I[Final sample clamp]
    I --> J[Physical stereo sink]
```

## Channel contract

| Input index | PipeWire position | FIR file |
|---|---|---|
| 0 | FL | FL.wav |
| 1 | FR | FR.wav |
| 2 | FC | FC.wav |
| 3 | LFE | LFE.wav |
| 4 | RL | BL.wav |
| 5 | RR | BR.wav |
| 6 | SL | SL.wav |
| 7 | SR | SR.wav |

Each WAV holds two ear responses at 48 kHz with 16,384 taps per path. Stereo source material usually occupies FL and FR. Upmix is disabled on the virtual sink, although source routing and channel conversion depend on the desktop audio stack.

The EQ uses standard peaking filters with Q=1.4. Automatic headroom estimates their combined frequency-response peak. It does not bound the combined peak of arbitrary multichannel input.

The limiter uses a shared 80-frame peak window, attack and release smoothing, a delayed read of 79 frames, and a 0.95 sample ceiling. Its added delay at 48 kHz is approximately 1.65 ms. The FIR and the audio stack add further delay. The current limiter does not guarantee an intersample true-peak ceiling.

## Device lifecycle

Device detection accepts USB vendor 1532 with product 057d or 057c and a stereo output. Reconnection checks headset serial identity and the engine's PipeWire object identity before retargeting its own output. The engine does not rewrite the default output or device volumes. A reconnection timeout stops the engine and reports the error.

## Known work

Music processing needs better consistency between quiet and dense passages. Extreme finite inputs can cause prolonged shared limiter attenuation. Recovery of the entire FIR and EQ state after invalid input still needs validation. Real-time execution of the separate music experiment remains future work.

## Experimental Music path

Music mode keeps the sixteen source response paths and channel contract. The first two EQ centers become 37 and 64 Hz, and peaking-filter Q values correspond to a two-octave bandwidth. The automatic fixed EQ headroom subtraction is replaced by a linked stereo peak guard. Manual preamp attenuation remains effective. Output attenuation is applied after the candidate limiter.

The streaming guard combines a four-phase 32-tap interpolation estimate, a centered 129-frame maximum, and two 64-frame moving averages. Its lookahead is 143 frames. With the earlier 79-frame detector delay, total limiter delay is 222 frames, approximately 4.63 ms at 48 kHz. FIR and audio-stack latency are additional. Final samples are limited to ±0.92. This is not a guaranteed true-peak limiter.

Music mode runs only at 48 kHz. Invalid float samples are replaced by zero and finite amplitudes outside ±64 are bounded before entering detector state. These are fault-handling limits, not listening-volume settings.
