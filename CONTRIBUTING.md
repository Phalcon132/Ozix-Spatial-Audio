# Development

Keep changes focused and describe the behavior they change. Include the affected playback path, relevant settings, and reproducible evidence for audio changes.

Run the offline checks before submitting changes.

```sh
python3 -B build.py
python3 -B -m unittest discover -s tests -v
```

Tests do not require a live sound server. Listening tests and hardware checks should be documented separately from synthetic tests. A successful route check does not establish that the output waveform is correct.

Write documentation around setup, behavior, limitations, and validation. Keep conversation transcripts, personal accounts of test sessions, local paths, private media, and research dumps out of the repository. Development notes should explain the change and its evidence.

The source export keeps the existing runtime module layout. A future packaging change can introduce a conventional Python package without mixing that migration with DSP changes.
