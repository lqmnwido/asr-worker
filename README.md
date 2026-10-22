# Temporal worker

Spring Boot worker for audio transcription, speaker detection and meeting
analysis using Temporal, MinIO, Faster-Whisper and pyannote.

Copy `.env.example` to `.env` and supply your service credentials and Hugging Face
token. The example includes the ASR model, language, diarization, audio cleanup
and optional proofreading settings. `TRANSCRIPTION.md` is kept as local notes
and excluded from Git.

## Audio enhancement

Normalization now creates a gently cleaned ASR WAV and a separate listening
copy with speech EQ, compression and measured loudness normalization. The
original upload is preserved, and neither copy removes silence or changes
playback speed.

Each new normalization writes these objects to MinIO:

- `normalized/<jobId>/audio.wav`: mono 16 kHz input for ASR and diarization.
- `normalized/<jobId>/audio-enhanced.m4a`: enhanced listening download.
- `normalized/<jobId>/audio-enhancement.json`: processing measurements and settings.

The default profile works without editing `.env`, downloading models or using
additional GPU memory. Existing recordings need normalization to run again.
Clearer sound does not guarantee more accurate recognition; compare the original
and enhanced recording when reviewing uncertain words.

## Workflow status labels

Both preparation activities use `"currentStep": "NORMALIZING"`:

| Temporal activity | Work performed | Current step |
| --- | --- | --- |
| `ValidateAndNormalize` | Validate input and normalize audio | `NORMALIZING` |
| `PrepareRecording` | Prepare the recording's speaker timeline using pyannote | `NORMALIZING` |

Previously, `PrepareRecording` reported `DETECTING_SPEAKERS`.
`ValidateAndNormalize` already reported `NORMALIZING`. The shared label changes
the reported workflow status; the activities retain their names and behavior.
Temporal's activity history still distinguishes the two activities.

After preparation, the workflow reports `CHUNKING`, then `TRANSCRIBING` and
`DIARIZING` while processing audio chunks.

Restart the worker after source changes to load the updated status labels.
