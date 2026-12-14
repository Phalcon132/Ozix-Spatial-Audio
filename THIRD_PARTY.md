# Component origins

Ozix integrates with PipeWire through its filter-chain and command-line interfaces. Python, Tk, Qt through PySide6, and the system C runtime remain external dependencies governed by their respective licenses. The public source tree does not bundle these runtimes.

The LADSPA interface is used by the stereo limiter adapter. The repository includes its local descriptor declaration and implementation. The limiter was developed through numerical analysis and validation of reference behavior. The response files come from reference input/output measurements and a documented low-band approximation. See [docs/model.md](docs/model.md).

The cat artwork was created for the Ozix project. Razer, BlackShark, and THX product names identify the hardware and research reference. No affiliation or endorsement is claimed.
