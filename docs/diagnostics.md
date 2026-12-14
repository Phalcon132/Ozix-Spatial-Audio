# Diagnostics

Normal playback writes local status and routing information to `teknik/sessions`. These logs can identify applications, devices, and local paths. Review archives before sharing them.

The optional **Oyunu izle** control watches Guild Wars 2 audio using digital monitor streams. It keeps up to 60 seconds of stereo output and eight-channel input in memory. **Son anı kaydet** saves the retained audio locally. Microphone capture is not used. Other applications routed into the same monitors can be included.

In this repository export, an interrupted watch or a change in EQ preserves diagnostics without writing audio. Saving audio requires a valid explicit save request. No upload service is included.

The historical music measurement used a commercial reference track. That track is excluded from this repository, and the music measurement button is hidden when `teknik/reference-music.wav` is absent. The optional measurement code remains available for development with a separately provided, appropriately licensed 48 kHz float32 stereo WAV.
