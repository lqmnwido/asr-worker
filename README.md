# Temporal worker

Spring Boot worker for audio transcription, speaker detection and meeting
analysis using Temporal, MinIO, Faster-Whisper and pyannote.

Copy `.env.example` to `.env` and supply your service credentials and Hugging Face
token. The example includes the ASR model, language, diarization, audio cleanup
and optional proofreading settings. `TRANSCRIPTION.md` is kept as local notes
and excluded from Git.

## Setup and loading `.env`

Run from the repository root. Use Java 21, Maven, FFmpeg/FFprobe and Python 3.12
for the current local runtime. Temporal, MinIO and Ollama must be reachable from
the worker host. Their servers are separate from this application.

For a new checkout, create `.env` once:

```bash
cp -n .env.example .env
```

For an existing installation, merge the settings below into your existing
`.env`; do not replace working service addresses or credentials with example
values. `.env` is ignored by Git. `.env.example` contains placeholders only.

Set up the main ASR environment and the separate speaker environment:

```bash
python3.12 -m venv python/venv
python/venv/bin/python -m pip install -r python/requirements.txt
bash python/setup_diarization.sh
```

The speaker installer defaults to CPU PyTorch. Keep these two environments
separate: the speaker runtime uses NumPy 2 and newer PyTorch, while the main ASR
requirements use NumPy below 2. First use may download model weights.

Spring Boot does not automatically load this repository's `.env`. The persistent
Python worker does, but Java also needs the service addresses, tool paths and
audio filter. Export the file before starting Maven so both processes use the
same settings:

```bash
set -a
source .env
set +a
mvn spring-boot:run
```

Keep `.env` shell-compatible for this command: quote values containing spaces
or shell characters, for example `MINIO_SECRET_KEY='your-secret'`. An exported
environment variable takes precedence over Python's `.env` loading. Stop the
worker, reload the edited file and restart it after changing settings. For
containers or service managers, pass these variables through their environment
configuration instead; `127.0.0.1` then refers to that container or host.

## Required `.env` edits

These are the settings to check before running a job:

| Setting | Example/default | What to edit |
| --- | --- | --- |
| `SERVER_PORT` | `8082` | Change if the worker HTTP port is already occupied. |
| `TEMPORAL_TARGET` | `127.0.0.1:7233` | Temporal server gRPC address, without `http://`. Use the deployment's reachable hostname and port. |
| `TEMPORAL_NAMESPACE` | `default` | An existing namespace on that Temporal server. |
| `TEMPORAL_WORKFLOW_TASK_QUEUE` | `ASR_WORKFLOW_QUEUE` | Must match the workflow starter's task queue. |
| `TEMPORAL_MEDIA_TASK_QUEUE` | `MEDIA_TASK_QUEUE` | Must match the job's media task queue. |
| `TEMPORAL_ASR_TASK_QUEUE` | `ASR_TASK_QUEUE` | Must match the job's ASR/analysis task queue. |
| `MINIO_URL` | `http://127.0.0.1:9000` | MinIO S3 API URL, **not** the browser console URL. |
| `MINIO_ACCESS_KEY` | Example development credential | Set the access key for your MinIO instance. |
| `MINIO_SECRET_KEY` | Example development credential | Set its corresponding secret key. Keep real credentials only in `.env` or your deployment's secret configuration. |
| `MINIO_BUCKET` | `asr-poc` | Bucket used by the application and submitted jobs. The worker also uses the bucket supplied in each job. |
| `OLLAMA_HOST` | `http://127.0.0.1:11434` | Ollama endpoint reachable from the worker. |
| `OLLAMA_MODEL` | `llama3.2:3b` | A model installed in that Ollama service, used for analysis and, by default, proofreading. |
| `HF_TOKEN` | Empty | Your Hugging Face token for downloading gated Community-1 weights, after accepting the model's access conditions. Never put a real token in `.env.example`. |
| `PYTHON_EXECUTABLE` | `python/venv/bin/python` | Main ASR Python executable; relative paths assume startup from the repository root. |
| `DIARIZATION_PYTHON` | `python/diarization-venv/bin/python` | Separate speaker Python executable created by the setup script. |
| `FFMPEG_PATH` | `/usr/bin/ffmpeg` | Actual FFmpeg executable path. |
| `FFPROBE_PATH` | `/usr/bin/ffprobe` | Actual FFprobe executable path. |
| `ASR_WORK_DIR` | `/tmp/temporal-asr-poc` | Writable location with room for downloads, WAVs, chunks and checkpoints. |

Community-1 access conditions are on its
[model page](https://huggingface.co/pyannote/speaker-diarization-community-1).
An existing local model directory can instead be supplied through
`DIARIZATION_MODEL`. To install the example Ollama model locally:

```bash
ollama pull llama3.2:3b
```

Run that command on the Ollama server if it is hosted elsewhere. Merely setting
`OLLAMA_MODEL` does not install the model.

## ASR and audio settings

These defaults can normally stay as shown:

```dotenv
WHISPER_MODEL=large-v3
ASR_LANGUAGE=ms
ASR_CHUNK_SECONDS=30
ASR_AUDIO_FILTER=auto
ASR_HOTWORDS=
ASR_REVIEW_MODEL=
ASR_MAX_REVIEW_SEGMENTS=8
```

| Setting | Effect and when to change it |
| --- | --- |
| `WHISPER_MODEL` | Main Faster-Whisper checkpoint or local model directory. Explicit `large-v3` keeps model selection consistent across CPU/GPU hosts. Without the variable, current code selects `large-v3` on CPU and `turbo` on CUDA. |
| `ASR_LANGUAGE` | `ms` selects Malay-first decoding; `auto` enables language detection. Compare multilingual recordings before changing it. This is a language setting, not a spelling correction list. |
| `ASR_CHUNK_SECONDS` | Audio chunk length. Chunks overlap by two seconds, so the value must exceed two. Keep `30` unless evaluating another chunk size. |
| `ASR_AUDIO_FILTER` | `auto` enables gentle cleanup and measured loudness normalization. The previous default `loudnorm=I=-23:TP=-2:LRA=11` also selects this profile. Other strings replace the ASR filter only; quote a custom chain when sourcing `.env`. |
| `ASR_HOTWORDS` | Optional decoding hints. Leave empty for automatic contextual proofreading; no manual corrections are required here. Hints can bias recognition. |
| `ASR_REVIEW_MODEL` | Empty reuses the main Whisper checkpoint for suspicious segments. A different Whisper checkpoint/path may be supplied, with extra model loading and memory costs. Agreement between Whisper passes does not prove correctness. |
| `ASR_MAX_REVIEW_SEGMENTS` | Maximum review attempts per audio chunk. Raising it increases processing time. Long suspicious segments can remain pending review. |

ASR device selection is automatic: CUDA when available to the main Python
environment, otherwise CPU. Current compute types are `int8_float16` on CUDA and
`int8` on CPU. There is no `ASR_DEVICE` setting in this implementation. Verify
the main PyTorch runtime with:

```bash
python/venv/bin/python -c 'import torch; print("CUDA available:", torch.cuda.is_available())'
```

Do not add CUDA flags to `.env` expecting them to install drivers or CUDA-enabled
packages. The main ASR environment and isolated speaker environment each need
their own compatible runtime.

## Speaker detection settings

Portable CPU configuration:

```dotenv
ASR_DIARIZATION_BACKEND=pyannote
DIARIZATION_PYTHON=python/diarization-venv/bin/python
DIARIZATION_MODEL=pyannote/speaker-diarization-community-1
DIARIZATION_DEVICE=cpu
DIARIZATION_BATCH_SIZE=1
DIARIZATION_TIMEOUT_SECONDS=5400
DIARIZATION_WINDOW_SECONDS=600
DIARIZATION_OVERLAP_SECONDS=15
DIARIZATION_SPEAKER_THRESHOLD=0.70
DIARIZATION_SPEAKER_MARGIN=0.10
PYANNOTE_METRICS_ENABLED=0
NUM_SPEAKERS=
MIN_SPEAKERS=
MAX_SPEAKERS=
```

| Setting | Effect and when to change it |
| --- | --- |
| `ASR_DIARIZATION_BACKEND` | Keep `pyannote` for the recording-wide timeline. `ecapa` explicitly selects the legacy path; failures do not silently switch backends. |
| `DIARIZATION_MODEL` | Community-1 model ID or existing local model directory. |
| `DIARIZATION_DEVICE` | `cpu` is the portable default. Use `cuda` only after verifying CUDA in the isolated speaker environment. |
| `DIARIZATION_BATCH_SIZE` | Segmentation/embedding batch size. Keep `1` for limited GPU memory; increasing it can cause out-of-memory errors. |
| `DIARIZATION_TIMEOUT_SECONDS` | Speaker subprocess timeout **per window**, not the whole recording. Default `5400` is 90 minutes. This differs from Temporal's activity timeout. |
| `DIARIZATION_WINDOW_SECONDS` | Ten-minute core windows by default, checkpointed independently. Smaller windows reduce individual work units but add overhead and speaker matching boundaries. |
| `DIARIZATION_OVERLAP_SECONDS` | Context on each side of each core window, in seconds. Keep `15` initially. |
| `DIARIZATION_SPEAKER_THRESHOLD` | Minimum embedding similarity for matching speakers across windows. Higher values are more conservative and may split one person into several labels. |
| `DIARIZATION_SPEAKER_MARGIN` | Required separation from an alternative speaker match. Higher values leave more uncertain matches unresolved. |
| `PYANNOTE_METRICS_ENABLED` | `0` disables pyannote metrics reporting. |
| `NUM_SPEAKERS` | Leave empty to estimate. In the windowed pipeline it supplies an upper bound per window when `MAX_SPEAKERS` is empty, rather than forcing every window to contain that many people. |
| `MIN_SPEAKERS` | Used only by standalone full-recording diarization; ignored in windowed mode. |
| `MAX_SPEAKERS` | Optional upper bound per window. Leave empty unless the meeting provides a justified bound. |

For a host with a compatible NVIDIA driver, the setup script accepts a PyTorch
wheel index. For example, the following selects its CUDA 12.6 packages:

```bash
DIARIZATION_TORCH_INDEX=https://download.pytorch.org/whl/cu126 bash python/setup_diarization.sh
python/diarization-venv/bin/python -c 'import torch; print("CUDA available:", torch.cuda.is_available())'
```

After that check reports `True`, change `.env` to `DIARIZATION_DEVICE=cuda` and
restart the worker. Select a wheel index compatible with the actual deployment;
changing the device alone cannot turn CPU-only PyTorch into a CUDA build.
`DIARIZATION_TORCH_INDEX`, `DIARIZATION_SETUP_PYTHON` and `DIARIZATION_VENV_DIR`
are setup-script inputs, not runtime device selectors. For nondefault environment
directories, also update `DIARIZATION_PYTHON`.

## Automatic proofreading settings

```dotenv
ASR_PROOFREAD_ENABLED=true
ASR_PROOFREAD_MODEL=
ASR_PROOFREAD_BUDGET_SECONDS=300
```

No `.env` spelling replacement list is needed. Suggestions use transcript
context and repeated vocabulary, followed by a fresh audio check before an edit
is accepted. This is an additional check, not a guarantee of correct words.

| Setting | Effect and when to change it |
| --- | --- |
| `ASR_PROOFREAD_ENABLED` | `true` enables proofreading before publication; `false` disables it. |
| `ASR_PROOFREAD_MODEL` | Empty inherits `OLLAMA_MODEL`. Set only if another installed Ollama model should handle proofreading. |
| `ASR_PROOFREAD_BUDGET_SECONDS` | Overall proposal/audio-check budget, default five minutes. At most 32 proposals are handled per pass. More time may complete more checks but does not guarantee acceptance. |

Unavailable proofreading leaves the recognized text unchanged and records its
status. Proposed changes and original ASR evidence remain in the detailed process
artifact. Optional meeting context can be supplied as UTF-8 text at
`results/<jobId>/meeting-context.txt` in the job bucket, up to 64 KB; this is not a
PDF or DOCX upload interface.

## Optional speaker names

Leave these empty/default unless you have verified voice samples:

```dotenv
SPEAKER_REFERENCES_PATH=
SPEAKER_IDENTITY_THRESHOLD=0.75
SPEAKER_IDENTITY_MARGIN=0.10
```

`SPEAKER_REFERENCES_PATH` points to a local JSON manifest. Each key is a person's
name and each value is a list of clean mono 16 kHz WAV samples, at least three
seconds each. Sample paths are relative to the manifest:

```json
{
  "Speaker name": ["voices/sample-1.wav", "voices/sample-2.wav"]
}
```

The identity threshold is the minimum similarity for a candidate name; the margin
separates that match from alternatives. These are starting settings requiring
evaluation, not verified identities. Speaker detection works without enrollment
and publishes numbered speaker labels. Recognized words alone do not establish
who spoke them.

## Script path settings

Keep these paths unless relocating the scripts. They are relative to the worker's
startup directory, so start it from the repository root or use absolute paths.

| Variable | Default path |
| --- | --- |
| `DIARIZE_SCRIPT_PATH` | `python/diarize_and_match.py` |
| `SUMMARIZE_SCRIPT_PATH` | `python/summarize_malay.py` |
| `TRANSLATE_SUMMARY_SCRIPT_PATH` | `python/translate_summary.py` |
| `FINALIZE_SUMMARY_SCRIPT_PATH` | `python/finalize_summary.py` |
| `THEMATIC_SCRIPT_PATH` | `python/thematic.py` |
| `TRANSLATE_THEMATIC_SCRIPT_PATH` | `python/translate_thematic.py` |
| `TOPIC_SCRIPT_PATH` | `python/topic.py` |
| `TRANSLATE_TOPIC_SCRIPT_PATH` | `python/translate_topic.py` |
| `REFINE_SCRIPT_PATH` | `python/refine_speakers.py` |
| `CHUNK_TRANSCRIPT_SCRIPT_PATH` | `python/chunk_transcript.py` |
| `MERGE_TOPICS_SCRIPT_PATH` | `python/merge_topics.py` |
| `MERGE_SUMMARIES_SCRIPT_PATH` | `python/merge_summaries.py` |
| `MERGE_THEMES_SCRIPT_PATH` | `python/merge_thematics.py` |

Audio enhancement currently invokes `python/enhance_audio.py` directly; there is
no enhancement-script path variable.

## Applying changes and checking setup

1. Update your existing `.env` with the relevant values above.
2. Install missing environments/models on the worker or Ollama host as appropriate.
3. Stop the worker, export `.env` again and restart it from the repository root.
4. Confirm logs show the expected Whisper checkpoint and `Python Worker is READY`.
5. Run a short recording before submitting a long meeting. Check the transcript
   against the audio and confirm the expected output objects exist in MinIO.

Model, language, audio and speaker settings do not rewrite completed jobs.
Audio cleanup requires normalization to run again; ASR settings require new
transcription; proofreading changes require finalization to run again. Speaker
checkpoints include an audio/settings fingerprint, so compatible windows may be
reused. Editing `.env` does not change the Temporal timeout already scheduled in
an existing activity history.

Common setup symptoms:

| Symptom | Check |
| --- | --- |
| Java connects to an unexpected server | Export `.env` before starting Maven; Python loading it does not configure Java. |
| MinIO browser works but object access fails | Use the S3 API endpoint in `MINIO_URL`; check the job bucket and credentials. |
| `NoSuchKey` for a transcript chunk | The requested object is absent in the specified bucket. Check the chunk-producing activity and actual keys; changing the audio filter will not recreate it. |
| Community-1 authorization/download error | Model access conditions, `HF_TOKEN`, connectivity or a valid local model directory. |
| CUDA unavailable or CPU-only runtime error | Check CUDA inside the exact Python environment selected for that component. |
| Long `NORMALIZING` stage | Check speaker-window logs: this label also covers `PrepareRecording`, not just FFmpeg. |
| Missing spoken text | Inspect `transcript.process.json` and `review.json` for withheld segments, then compare the audio. |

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
