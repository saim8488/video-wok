"""
Local AI backgrounds: SDXL + a 4-step distillation LoRA, animated with Ken Burns.

WHY SDXL AND NOT Z-IMAGE / FLUX: a background has to cover the whole narration,
so a 60s video needs ~12 stills, not one. At 4 steps SDXL renders each in a few
seconds on an 8GB Ampere card; a 6B/12B model at 25-40s per image would take
several minutes per video — slower than the Kling API it exists to replace.

VRAM: the pipeline is sequential, so gpu_service.free_vram() evicts F5-TTS and
WhisperX before the UNet loads. Model CPU offload keeps steady state near 5.5GB
so this still works if something else is holding memory.
"""
import math
import subprocess
from pathlib import Path

from config import (
    FFMPEG_EXE, OUTPUTS_DIR, VIDEO_WIDTH, VIDEO_HEIGHT,
    IMAGE_WIDTH, IMAGE_HEIGHT, IMAGE_SECONDS_EACH, IMAGE_MAX_COUNT, IMAGE_STEPS,
    SPLIT_TOP_FRACTION, SPLIT_IMAGE_SIZE,
)

# Layouts the background step can produce.
#   "images" — stills fill the whole 9:16 frame
#   "split"  — stills on top, looping gameplay underneath
LAYOUTS = ("images", "split")

_pipe = None
_lora_kind = None      # "dmd2" | "lightning" — they need different schedulers

SDXL_REPO = "stabilityai/stable-diffusion-xl-base-1.0"
VAE_REPO  = "madebyollin/sdxl-vae-fp16-fix"
LORA_CANDIDATES = [
    ("dmd2",      "tianweiy/DMD2",            "dmd2_sdxl_4step_lora_fp16.safetensors"),
    ("lightning", "ByteDance/SDXL-Lightning", "sdxl_lightning_4step_lora.safetensors"),
]

# DMD2 is distilled onto these fixed timesteps; passing them beats letting the
# scheduler pick its own 4 from 1000. LCMScheduler warns that 749 and 249 are
# off its default 50-step grid — expected and harmless, this is DMD2's own
# documented schedule, not a misconfiguration.
_DMD2_TIMESTEPS = [999, 749, 499, 249]

NEGATIVE_PROMPT = (
    "text, watermark, signature, letters, words, logo, ui, caption, "
    "blurry, low quality, jpeg artifacts, deformed, extra limbs, "
    "people staring at camera, close-up face"
)


def _load_pipe():
    """Build the SDXL pipeline once and cache it (see unload())."""
    global _pipe, _lora_kind
    if _pipe is not None:
        return _pipe

    import torch
    from diffusers import AutoencoderKL, StableDiffusionXLPipeline
    from huggingface_hub import hf_hub_download

    if not torch.cuda.is_available():
        raise RuntimeError(
            "AI backgrounds need a CUDA GPU. Use a preset category instead."
        )

    # SDXL's own VAE overflows in fp16 and renders black frames — this is the fix.
    print("Loading SDXL (fp16)…")
    vae = AutoencoderKL.from_pretrained(VAE_REPO, torch_dtype=torch.float16)
    pipe = StableDiffusionXLPipeline.from_pretrained(
        SDXL_REPO,
        vae=vae,
        torch_dtype=torch.float16,
        variant="fp16",
        use_safetensors=True,
        add_watermarker=False,
    )

    for kind, repo, fname in LORA_CANDIDATES:
        try:
            pipe.load_lora_weights(hf_hub_download(repo, fname))
            pipe.fuse_lora()          # fused weights are faster than a live adapter
            _lora_kind = kind
            print(f"✅ {kind} 4-step LoRA fused")
            break
        except Exception as e:        # noqa: BLE001
            print(f"⚠ {repo} LoRA unavailable ({type(e).__name__})")
    else:
        raise RuntimeError(
            "No 4-step LoRA found — run backend/scripts/download_image_models.py"
        )

    # Each distillation wants its own sampler; both run at guidance_scale=0.
    if _lora_kind == "dmd2":
        from diffusers import LCMScheduler
        pipe.scheduler = LCMScheduler.from_config(pipe.scheduler.config)
    else:
        from diffusers import EulerDiscreteScheduler
        pipe.scheduler = EulerDiscreteScheduler.from_config(
            pipe.scheduler.config, timestep_spacing="trailing"
        )

    # Text encoders live on CPU until needed — the UNet gets the headroom.
    pipe.enable_model_cpu_offload()
    pipe.set_progress_bar_config(disable=True)

    _pipe = pipe
    return _pipe


def unload():
    """Release the SDXL pipeline (called via gpu_service.free_vram())."""
    global _pipe, _lora_kind
    if _pipe is not None:
        print("Unloading SDXL pipeline…")
        _pipe = None
        _lora_kind = None


def image_count(duration: float) -> int:
    """How many stills cover `duration` seconds of narration."""
    return max(1, min(IMAGE_MAX_COUNT, round(duration / IMAGE_SECONDS_EACH)))


def _split_dims() -> tuple[int, int, int]:
    """(top_height, bottom_height, total) for the split layout, both even."""
    top = int(VIDEO_HEIGHT * SPLIT_TOP_FRACTION) // 2 * 2   # h264 needs even dims
    return top, VIDEO_HEIGHT - top, VIDEO_HEIGHT


def generate_images(prompts: list[str], job_id: str, seed: int | None = None,
                    layout: str = "images") -> list[Path]:
    """Render one still per prompt into the job dir. Returns their paths.

    Split-layout stills are generated square: the top half is roughly 9:8, and
    cropping a 1024² render to that beats asking SDXL for an aspect ratio
    outside its training buckets.
    """
    import torch
    from services import gpu_service, progress_service

    gpu_service.free_vram(keep="image", reason="SDXL backgrounds")
    pipe = _load_pipe()

    job_dir = OUTPUTS_DIR / job_id / "images"
    job_dir.mkdir(parents=True, exist_ok=True)

    paths: list[Path] = []
    total = len(prompts)
    for i, prompt in enumerate(prompts):
        progress_service.report(
            job_id, "background",
            round(i / total * 80),
            f"Painting image {i + 1} of {total}…",
        )
        gen = None
        if seed is not None:
            gen = torch.Generator(device="cuda").manual_seed(seed + i)

        w, h = ((SPLIT_IMAGE_SIZE, SPLIT_IMAGE_SIZE) if layout == "split"
                else (IMAGE_WIDTH, IMAGE_HEIGHT))
        kwargs = {
            "prompt":          prompt,
            "negative_prompt": NEGATIVE_PROMPT,
            "width":           w,
            "height":          h,
            "guidance_scale":  0.0,      # both distillations are cfg-free
            "generator":       gen,
        }
        if _lora_kind == "dmd2":
            kwargs["timesteps"] = _DMD2_TIMESTEPS
        else:
            kwargs["num_inference_steps"] = IMAGE_STEPS

        image = pipe(**kwargs).images[0]
        path = job_dir / f"scene{i + 1:02d}.png"
        image.save(path)
        paths.append(path)

    return paths


def _segment_inputs(path: Path, seg_seconds: float, ken_burns: bool) -> list[str]:
    """
    ffmpeg input args for one still, which differ by mode.

    Ken Burns needs a SINGLE input frame (zoompan expands it to `frames`);
    a static hold needs a looped stream of the right length instead.
    """
    if ken_burns:
        return ["-i", str(path)]
    return ["-loop", "1", "-t", f"{seg_seconds:.3f}", "-i", str(path)]


def _segment_filter(index: int, frames: int, out_w: int, out_h: int,
                    ken_burns: bool, src_w: int, src_h: int) -> str:
    """
    Filter chain turning one still into `frames` frames at out_w x out_h.

    With ken_burns off it's a plain cover-crop hold — cheaper to encode and the
    right choice when the stills carry detail the motion would fight.
    """
    if not ken_burns:
        return (
            f"scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
            f"crop={out_w}:{out_h},fps=30,setsar=1"
        )

    # zoompan's `d` is frames output PER INPUT FRAME, so this chain must be fed
    # exactly ONE frame — see _segment_inputs(). Feeding it a looped stream
    # instead makes the first still expand into the entire video, restarting its
    # zoom over and over while the later stills never appear.
    #
    # It also samples the SOURCE pixel grid, so zooming at native size produces
    # visible stair-stepping. Pre-scaling 2x gives it enough grid to interpolate
    # smoothly, which is why the scale comes first.
    zoom_rate = 0.0009
    if index % 2 == 0:                      # push in from 1.0
        z = f"min(zoom+{zoom_rate},1.25)"
        x, y = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    else:                                   # pull out from 1.25, drifting
        sign = "+" if index % 4 == 1 else "-"
        drift = f"{sign}(on/{frames})*(iw*0.04)"
        z = f"if(eq(on,0),1.25,max(zoom-{zoom_rate},1.0))"
        x, y = f"iw/2-(iw/zoom/2){drift}", "ih/2-(ih/zoom/2)"

    # Cover-crop to the target aspect BEFORE zooming, or a square still in a
    # 9:8 slot would be letterboxed by zoompan's own scaling.
    return (
        f"scale={out_w * 2}:{out_h * 2}:force_original_aspect_ratio=increase,"
        f"crop={out_w * 2}:{out_h * 2},"
        f"zoompan=z='{z}':d={frames}:x='{x}':y='{y}'"
        f":s={out_w}x{out_h}:fps=30,setsar=1"
    )


def build_background(prompts: list[str], duration: float, job_id: str,
                     seed: int | None = None, layout: str = "images",
                     ken_burns: bool = True, category: str | None = None,
                     clip: str | None = None) -> dict:
    """
    Full AI-background step: render stills, animate them, assemble the frame.

    layout="images" fills the frame with the stills; layout="split" stacks them
    over looping gameplay from `category`. Mirrors preset_service.stitch_preset()
    with the same 1.5s tail so the render never runs out of background before
    the audio ends.
    Returns: { background_path, background_url, image_urls }
    """
    from services import ffmpeg_service, preset_service, progress_service

    if layout not in LAYOUTS:
        raise ValueError(f"Unknown layout: {layout}")
    if layout == "split" and not category:
        raise ValueError("Split layout needs a gameplay category")

    total  = duration + 1.5
    is_split = layout == "split"

    # Stitch the gameplay first: it's a fast stream copy, and failing here
    # (bad category) should not cost the user a minute of image generation.
    stitched = preset_service.build_stitched(category, job_id, clip) if is_split else None

    images = generate_images(prompts, job_id, seed=seed, layout=layout)

    seg_seconds = total / len(images)
    frames = max(2, math.ceil(seg_seconds * 30))

    job_dir = OUTPUTS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)   # don't depend on an earlier step having made it
    background = job_dir / "background.mp4"

    stage_msg = "Assembling the split screen…" if is_split else "Animating the stills…"
    progress_service.report(job_id, "background", 80, stage_msg)

    if is_split:
        top_h, bottom_h, _ = _split_dims()
        img_w, img_h = SPLIT_IMAGE_SIZE, SPLIT_IMAGE_SIZE
    else:
        top_h, bottom_h = VIDEO_HEIGHT, 0
        img_w, img_h = IMAGE_WIDTH, IMAGE_HEIGHT

    cmd = [FFMPEG_EXE, "-y"]
    for path in images:
        cmd += _segment_inputs(path, seg_seconds, ken_burns)
    if is_split:
        cmd += ["-stream_loop", "-1", "-i", str(stitched)]

    # Each still becomes a segment, then they concat into the top strip.
    chains = "".join(
        f"[{i}:v]{_segment_filter(i, frames, VIDEO_WIDTH, top_h, ken_burns, img_w, img_h)}[v{i}];"
        for i in range(len(images))
    )
    concat_inputs = "".join(f"[v{i}]" for i in range(len(images)))
    filter_complex = f"{chains}{concat_inputs}concat=n={len(images)}:v=1:a=0"

    if is_split:
        gameplay_idx = len(images)
        filter_complex += (
            f"[top];"
            f"[{gameplay_idx}:v]scale={VIDEO_WIDTH}:{bottom_h}"
            f":force_original_aspect_ratio=increase,"
            f"crop={VIDEO_WIDTH}:{bottom_h},fps=30,setsar=1[bottom];"
            f"[top][bottom]vstack=inputs=2[out]"
        )
    else:
        filter_complex += "[out]"

    cmd += [
        "-filter_complex", filter_complex,
        "-map", "[out]",
        "-t", f"{total:.3f}",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-pix_fmt", "yuv420p",
        str(background),
    ]

    ffmpeg_service.run_ffmpeg_with_progress(
        cmd, total_seconds=total,
        on_pct=lambda p: progress_service.report(
            job_id, "background", 80 + round(p * 0.2), stage_msg
        ),
    )
    progress_service.clear(job_id)

    return {
        "background_path": str(background),
        "background_url":  f"/outputs/{job_id}/background.mp4",
        "image_urls":      [f"/outputs/{job_id}/images/{p.name}" for p in images],
    }
