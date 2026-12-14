# Response model

The included response files were estimated from digital input/output measurements of THX Spatial Audio with a BlackShark V3 X reference configuration. They represent one fixed rendering state. They are not a general HRTF dataset or a complete implementation of the reference product.

Low-level isolated noise probes provided the estimation data. Separate higher-level and simultaneous-channel segments were used for validation. Subsequent low-band construction extends seven source responses below the reliably excited range. LFE retains the original response.

Below 40 Hz, the extension is an explicit approximation. A transition runs between 40 and 80 Hz. Calibration gains and source geometry are already represented in the FIR files. The optional center control adds 4 dB to a center response that already contains the earlier calibration gain.

The included limiter is a numerical implementation developed from analysis and validation of the reference algorithm. Runtime source is available in `teknik/source/ozix_limiter.c`. Proprietary binaries are not required at runtime or included in this repository.

Response file checksums and the input channel order are recorded in `teknik/model/channel-contract.json`. Build manifests check local file consistency. They are not signatures from a trusted distribution service.

## Validation scope

An archived 7.1 reference comparison produced approximately 1.085% relative waveform error with the additional center gain disabled. A separate Linux music input/output comparison produced approximately 0.1324% prediction error. These results concern different comparisons. The latter checks that the Linux implementation follows its own model.

Neither figure is a perceptual quality score or a measurement of sound pressure at the ear. They do not establish equivalence for all reference profiles, EQ settings, dynamics, game mixes, hardware modes, or input levels. A small full-band error also does not validate frequencies with little energy in the probe.
