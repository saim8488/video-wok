"""
Central VRAM broker.

The pipeline is strictly sequential — script → audio → alignment → background →
render — but every ML service caches its model in a module global and nothing
ever released it. On an 8GB card that left F5-TTS + Whisper + the WhisperX
alignment model resident (~3GB) while the background step tried to load SDXL,
which then OOMed or fell back to painful CPU offload.

Since a stage's models are provably finished with by the time the next stage
runs, each service exposes `unload()` and stages call `free_vram(keep=...)`
before grabbing the GPU. Reloading costs a few seconds on the next job and is
paid only when the user actually loops back to that stage.
"""

# Services that hold GPU models, in the order they run.
_OWNERS = ("tts", "whisper", "image")


def _module(owner: str):
    if owner == "tts":
        from services import tts_service
        return tts_service
    if owner == "whisper":
        from services import whisperx_service
        return whisperx_service
    if owner == "image":
        from services import image_service
        return image_service
    raise ValueError(f"Unknown GPU owner: {owner}")


def vram() -> tuple[float, float]:
    """(allocated, total) VRAM in GB. Zeros when CUDA is unavailable."""
    try:
        import torch
        if not torch.cuda.is_available():
            return 0.0, 0.0
        free, total = torch.cuda.mem_get_info()
        return round((total - free) / 1e9, 2), round(total / 1e9, 2)
    except Exception:
        return 0.0, 0.0


def free_vram(keep: str | None = None, reason: str = "") -> None:
    """
    Unload every cached GPU model except `keep`, then empty the CUDA cache.

    Safe to call when CUDA is absent or a service was never imported — each
    unload is best-effort and a failure to free must never break the pipeline.
    """
    before, total = vram()

    for owner in _OWNERS:
        if owner == keep:
            continue
        try:
            _module(owner).unload()
        except Exception as e:      # noqa: BLE001 — freeing is always optional
            print(f"⚠ could not unload {owner}: {e}")

    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.ipc_collect()
    except Exception:
        pass

    after, _ = vram()
    if total:
        tag = f" for {reason}" if reason else ""
        print(f"🧹 VRAM{tag}: {before:.2f}GB → {after:.2f}GB used of {total:.2f}GB")
