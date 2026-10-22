# Runtime installers

Run from the repository root after installing Python 3.10-3.12 (prefer 3.12),
FFmpeg and FFprobe. Java 21 and Maven are also needed to run the application.
Stop the worker before updating an environment that it currently uses.

## Linux and Windows WSL2

Preview without creating environments or downloading packages:

```bash
bash install/setup_cpu.sh --dry-run
bash install/setup_gpu.sh --dry-run
```

Install both ASR and speaker runtimes, choosing one mode:

```bash
bash install/setup_cpu.sh
```

```bash
bash install/setup_gpu.sh
```

GPU setup queries `nvidia-smi` for every GPU's name, driver and compute capability,
and the driver's advertised maximum CUDA version. It chooses the newest
supported profile compatible with all detected devices: `cu126`, `cu128` or
`cu129`. It does not use `nvcc` or install/change the system NVIDIA driver.
CUDA 13-capable drivers can run the selected CUDA 12 wheels; the installer does
not select CUDA 13 for the current Faster-Whisper stack.

Selection uses conservative full-toolkit driver baselines:

| Profile | Linux minimum driver | WSL Windows minimum driver |
| --- | --- | --- |
| CUDA 12.6 | 560.28.03 | 560.76 |
| CUDA 12.8 | 570.26 | 570.65 |
| CUDA 12.9 | 575.51.03 | 576.02 |

This is deliberately stricter than CUDA minor-version compatibility. The
installer supports NVIDIA compute capability 7.5 and newer; GPUs with capability
10.0 or newer require at least the CUDA 12.8 profile. Unsupported drivers,
unreadable GPU information or older architectures fail before installation;
there is no silent CPU fallback. GPU execution is checked after installation.

You can select an older supported profile explicitly; it must still pass the
same driver/hardware checks:

```bash
bash install/setup_gpu.sh --cuda cu126
```

Sources: [PyTorch 2.8 wheel profiles](https://pytorch.org/get-started/previous-versions/),
[CUDA 12.6 drivers](https://docs.nvidia.com/cuda/archive/12.6.0/cuda-toolkit-release-notes/index.html),
[CUDA 12.8 drivers](https://docs.nvidia.com/cuda/archive/12.8.0/cuda-toolkit-release-notes/index.html),
[CUDA 12.9 drivers](https://docs.nvidia.com/cuda/archive/12.9.0/cuda-toolkit-release-notes/index.html),
and [Faster-Whisper GPU requirements](https://github.com/SYSTRAN/faster-whisper#gpu).

## macOS

On Apple Silicon, install prerequisites with Homebrew and use the CPU installer:

```bash
brew install python@3.12 ffmpeg libsndfile
bash install/setup_cpu.sh --dry-run
bash install/setup_cpu.sh
```

It selects native macOS PyTorch wheels and CPU execution. NVIDIA CUDA and Apple
MPS are not enabled by this installer. Intel Macs need the Linux container or VM
route because the pinned PyTorch 2.8 speaker runtime has no native Intel Mac wheel.
See the main [README](../README.md#operating-system-tutorials) for Java, Maven,
service endpoints and the container tutorial.

## Windows PowerShell

These wrappers run the same installers **inside an existing WSL2 Ubuntu**. They
do not create native Windows virtual environments or install WSL automatically.
Install Ubuntu first from an administrator PowerShell:

```powershell
wsl --install -d Ubuntu-24.04
```

After completing its first-run setup and installing the Linux prerequisites,
preview from a Windows checkout accessible to that distribution:

```powershell
.\install\setup_cpu.ps1 -DryRun
.\install\setup_gpu.ps1 -DryRun
```

Install one mode:

```powershell
.\install\setup_cpu.ps1
.\install\setup_gpu.ps1
```

Choose your installed distribution if it has a different name:

```powershell
.\install\setup_gpu.ps1 -Distribution Ubuntu -Cuda cu128 -Component diarization
```

If local PowerShell execution policy blocks the script, a process-scoped command
can run it without changing the machine-wide policy:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\install\setup_gpu.ps1 -DryRun
```

The worker must subsequently run in that same WSL environment, with Linux `.env`
paths. A checkout under `~/Projects` inside WSL is preferable for actual work;
run the Bash installers directly from its Ubuntu terminal in that case. The
PowerShell wrappers require that their checkout can be translated by `wslpath`.

## Components and environment locations

Both components are installed by default. To update only one:

```bash
bash install/setup_cpu.sh --component asr
bash install/setup_gpu.sh --component diarization
```

The defaults remain `python/venv` for ASR and `python/diarization-venv` for
speakers. They are separate because their NumPy requirements differ. To use
other directories or an explicit interpreter:

```bash
SETUP_PYTHON=/usr/bin/python3.12 bash install/setup_gpu.sh \
  --asr-venv /path/to/asr-venv --diarization-venv /path/to/speaker-venv
```

The installer can update matching existing environments. It refuses an existing
environment created with a different Python minor version: select that interpreter
or a new directory. It does not delete environments or modify `.env`. If pip or
verification fails, the command exits with an error; package updates already
performed are not rolled back automatically.

## Requirements files and manual pip installation

The scripts install the selected PyTorch profile and application requirements in
one pip operation per environment, preventing application dependencies from
silently replacing the CPU/CUDA selection.

| File | Purpose |
| --- | --- |
| `requirements.txt` | Includes the main ASR dependencies from `python/requirements.txt`. |
| `requirements-diarization.txt` | Includes the speaker dependencies from `python/requirements-diarization.txt`. |
| `requirements-pytorch-cpu.txt` | Explicit PyTorch/TorchAudio 2.8 CPU packages; macOS ARM64 uses native wheels. |
| `requirements-pytorch-gpu.txt` | Manual default alias for CUDA 12.6. Does not detect hardware. |
| `requirements-pytorch-gpu-cu126.txt`, `-cu128.txt`, `-cu129.txt` | Matching GPU PyTorch/TorchAudio and CUDA 12/cuDNN 9 libraries. |
| `requirements-diarization-pytorch-cpu.txt` | CPU PyTorch profile plus matching TorchCodec 0.7. |
| `requirements-diarization-pytorch-gpu.txt` | Manual speaker alias for CUDA 12.6. |
| `requirements-diarization-pytorch-gpu-cu126.txt`, `-cu128.txt`, `-cu129.txt` | GPU profiles plus matching TorchCodec 0.7. |

For requirements-only installation, first create the separate environments, then
select the appropriate files. This CPU example supports Linux/WSL2 and Apple
Silicon macOS:

```bash
python3.12 -m venv python/venv
python3.12 -m venv python/diarization-venv
python/venv/bin/python -m pip install \
  -r install/requirements-pytorch-cpu.txt -r install/requirements.txt
python/diarization-venv/bin/python -m pip install \
  -r install/requirements-diarization-pytorch-cpu.txt -r install/requirements-diarization.txt
```

For GPU, run the GPU dry-run first to identify the profile; substitute its matching
GPU files in those pip commands. The manual commands do not run the installer's
post-install checks and do not automatically detect a compatible CUDA version.

## Checks and `.env` after installation

The installer checks package dependencies, component imports and, in GPU mode,
actual PyTorch matrix execution on each visible device plus ASR CUDA library
loading. It does not download transcription/speaker model weights or benchmark
recognition accuracy. Those still need the short-recording check in the main README.

### Hugging Face token and model downloads

`HF_TOKEN` is **not required to install packages** with these scripts. Import
verification does not call `Pipeline.from_pretrained`, so it does not download
pyannote model weights. The first speaker-detection job loads Community-1 and
downloads any weights that are missing from the selected runtime user's cache.
Before that job, accept the Community-1 access conditions and set your own
`HF_TOKEN` in the worker's `.env`.

Once all required model files are cached, the token is not needed for computation
itself. Do not assume a single completed download makes every future load offline:
model configuration, submodels or cache changes may still require Hub access.
You can check cache-only loading without supplying an explicit or implicitly
saved token, from Linux/WSL or macOS Bash:

```bash
env -u HF_TOKEN HF_HUB_OFFLINE=1 HF_HUB_DISABLE_IMPLICIT_TOKEN=1 \
  python/diarization-venv/bin/python -c \
  'import os; from pyannote.audio import Pipeline; Pipeline.from_pretrained(os.environ.get("DIARIZATION_MODEL", "pyannote/speaker-diarization-community-1")); print("Offline model loading OK")'
```

This check actually loads cached model weights and can take time, but cannot
download missing Hub files in offline mode. A successful check establishes local
loading for that user/cache/model configuration, not another machine or a future
model version. Before removing `HF_TOKEN`, verify an actual short job in the
same offline configuration. For offline deployment, retain the complete cache
and export `HF_HUB_OFFLINE=1`, or use a complete tested local model directory
through `DIARIZATION_MODEL`. Removing `HF_TOKEN` from `.env` also requires clearing
any already-exported token and restarting the worker. A fresh container/user or
cleared cache needs the files transferred or authenticated downloads again.

Set these values in the worker's `.env` (use the printed paths for custom locations):

```dotenv
PYTHON_EXECUTABLE=python/venv/bin/python
DIARIZATION_PYTHON=python/diarization-venv/bin/python
DIARIZATION_DEVICE=cpu
```

For GPU setup, use `DIARIZATION_DEVICE=cuda` instead. Supply your own `HF_TOKEN`
and configure Temporal, MinIO and Ollama as described in the main README. Export
`.env` and restart the worker. The legacy `python/setup_diarization.sh` still
exists for old deployments; the new installers do not require it.
