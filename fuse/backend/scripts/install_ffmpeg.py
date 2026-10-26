"""Put an `ffmpeg` on the venv's PATH.

In Fuse's original conda env, conda-forge's ffmpeg sat on PATH, and two callers
still need one by bare name: pydub (narration transcodes) and whisperx's
`load_audio`. A uv venv has none, so copy the static imageio-ffmpeg build (the
libass one config.FFMPEG_EXE already uses for captions) into the venv's
Scripts/bin directory as `ffmpeg`. Rerunnable; `--force` overwrites.

    .venv\\Scripts\\python.exe fuse\\backend\\scripts\\install_ffmpeg.py
"""
import shutil
import sys
import sysconfig
from pathlib import Path

import imageio_ffmpeg


def main() -> int:
    src = Path(imageio_ffmpeg.get_ffmpeg_exe())
    dst = Path(sysconfig.get_path("scripts")) / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")
    if dst.exists() and "--force" not in sys.argv:
        print(f"already present: {dst}")
        return 0
    shutil.copy2(src, dst)
    print(f"copied {src.name} -> {dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
