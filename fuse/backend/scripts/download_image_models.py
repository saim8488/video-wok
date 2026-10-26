"""
Download the local image-generation models into .cache/huggingface.

Rerunnable — anything already cached is skipped (pass --force to re-fetch).

    .venv\\python.exe backend/scripts/download_image_models.py

Downloads (~7.7GB total):
  * SDXL base 1.0, fp16 variant only          ~6.9GB
  * sdxl-vae-fp16-fix                         ~335MB
  * DMD2 4-step LoRA                          ~394MB

WHY the separate VAE: SDXL's shipped VAE overflows in fp16 and renders pure
black frames. madebyollin/sdxl-vae-fp16-fix is the standard drop-in.

WHY DMD2 over SDXL-Lightning: same 4-step budget, noticeably less of the
plastic/over-sharpened look at cfg 1.0. Lightning is the automatic fallback
if the DMD2 repo is unreachable.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import config  # noqa: F401,E402 — sets HF_HOME to .cache/ before hub imports

from huggingface_hub import hf_hub_download, snapshot_download  # noqa: E402

SDXL_REPO = "stabilityai/stable-diffusion-xl-base-1.0"
VAE_REPO  = "madebyollin/sdxl-vae-fp16-fix"

# (repo_id, filename) tried in order — first success wins.
LORA_CANDIDATES = [
    ("tianweiy/DMD2",          "dmd2_sdxl_4step_lora_fp16.safetensors"),
    ("ByteDance/SDXL-Lightning", "sdxl_lightning_4step_lora.safetensors"),
]

# fp16 weights only — the fp32 duplicates would double the download for nothing.
SDXL_PATTERNS = [
    "*.json", "*.txt",
    "*.fp16.safetensors",
    "tokenizer/*", "tokenizer_2/*", "scheduler/*",
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="re-download even if cached")
    args = ap.parse_args()
    kw = {"force_download": True} if args.force else {}

    print(f"Cache: {config.CACHE_DIR / 'huggingface'}\n")

    print(f"[1/3] {SDXL_REPO} (fp16 variant)…")
    snapshot_download(SDXL_REPO, allow_patterns=SDXL_PATTERNS, **kw)

    print(f"\n[2/3] {VAE_REPO}…")
    snapshot_download(VAE_REPO, allow_patterns=["*.json", "*.fp16.safetensors", "*.safetensors"], **kw)

    print("\n[3/3] 4-step distillation LoRA…")
    for repo, fname in LORA_CANDIDATES:
        try:
            path = hf_hub_download(repo, fname, **kw)
            print(f"  ✅ {repo}/{fname}")
            print(f"     {path}")
            break
        except Exception as e:  # noqa: BLE001
            print(f"  ⚠ {repo} unavailable ({type(e).__name__}); trying next…")
    else:
        sys.exit("❌ Could not fetch any 4-step LoRA — check your connection.")

    print("\n✅ Image models ready.")


if __name__ == "__main__":
    main()
