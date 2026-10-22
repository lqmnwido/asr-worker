"""Expose the selected venv's CUDA libraries before importing the ASR worker."""

import os
from pathlib import Path
import sys

from speaker_subprocess import speaker_environment


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: start_worker.py /path/to/persistent_worker.py")
    script = Path(sys.argv[1]).resolve(strict=True)
    os.execve(sys.executable, [sys.executable, "-u", str(script)],
              speaker_environment(Path(sys.prefix) / "bin/python"))
