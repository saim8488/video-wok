"""CLIP embeddings for clips (mean over sampled frames) and captions, cached to .npz.

Usage:
    python -m features.clip_embed videos data/raw/msrvtt/videos features/cache/clip/videos.npz
    python -m features.clip_embed captions data/raw/msrvtt/msrvtt_train_9k.json data/raw/msrvtt/msrvtt_test_1k.json \
        --out features/cache/clip/captions.npz
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
import torch
from PIL import Image

MODEL, PRETRAINED = "ViT-B-32", "laion2b_s34b_b79k"


def load_model(device: str):
    import open_clip

    model, _, preprocess = open_clip.create_model_and_transforms(MODEL, pretrained=PRETRAINED, device=device)
    model.eval()
    return model, preprocess, open_clip.get_tokenizer(MODEL)


def sample_frames(path: str | Path, n: int = 8) -> list[Image.Image]:
    """n frames at evenly spaced positions, skipping the first and last 5%."""
    cap = cv2.VideoCapture(str(path))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    frames = []
    for idx in np.linspace(total * 0.05, total * 0.95, n).astype(int) if total > 0 else []:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
        ok, frame = cap.read()
        if ok:
            frames.append(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
    cap.release()
    return frames


def _l2(x: torch.Tensor) -> torch.Tensor:
    return x / x.norm(dim=-1, keepdim=True)


@torch.no_grad()
def embed_videos(paths: list[Path], device: str, n_frames: int = 8) -> tuple[list[str], np.ndarray]:
    model, preprocess, _ = load_model(device)
    ids, embs = [], []
    for i, path in enumerate(paths):
        frames = sample_frames(path, n_frames)
        if not frames:
            print(f"skip {path.name}: no frames")
            continue
        batch = torch.stack([preprocess(f) for f in frames]).to(device)
        with torch.autocast(device_type="cuda", enabled=device == "cuda"):
            e = _l2(model.encode_image(batch).float())
        embs.append(_l2(e.mean(0)).cpu().numpy())
        ids.append(path.stem)
        if (i + 1) % 500 == 0:
            print(f"{i + 1}/{len(paths)} videos")
    return ids, np.stack(embs).astype(np.float16)


@torch.no_grad()
def embed_texts(texts: list[str], device: str, batch_size: int = 512) -> np.ndarray:
    model, _, tokenizer = load_model(device)
    out = []
    for i in range(0, len(texts), batch_size):
        tokens = tokenizer(texts[i : i + batch_size]).to(device)
        with torch.autocast(device_type="cuda", enabled=device == "cuda"):
            out.append(_l2(model.encode_text(tokens).float()).cpu().numpy())
    return np.concatenate(out).astype(np.float16)


def load_msrvtt_captions(json_paths: list[str]) -> dict[str, list[str]]:
    """video_id -> captions. Train files hold a list per video, test_1k a single string."""
    caps: dict[str, list[str]] = {}
    for p in json_paths:
        for row in json.loads(Path(p).read_text(encoding="utf-8")):
            c = row["caption"]
            caps.setdefault(row["video_id"], []).extend(c if isinstance(c, list) else [c])
    return {k: list(dict.fromkeys(v)) for k, v in caps.items()}  # dedupe, keep order


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    v = sub.add_parser("videos")
    v.add_argument("video_dir")
    v.add_argument("out")
    v.add_argument("--frames", type=int, default=8)
    c = sub.add_parser("captions")
    c.add_argument("json", nargs="+")
    c.add_argument("--out", required=True)
    args = ap.parse_args()

    device = "cuda" if torch.cuda.is_available() else "cpu"
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    if args.mode == "videos":
        paths = sorted(Path(args.video_dir).rglob("*.mp4"))
        ids, embs = embed_videos(paths, device, args.frames)
        np.savez(args.out, ids=np.array(ids), embs=embs)
    else:
        caps = load_msrvtt_captions(args.json)
        vids = [vid for vid, cs in caps.items() for _ in cs]
        texts = [t for cs in caps.values() for t in cs]
        np.savez(args.out, video_ids=np.array(vids), captions=np.array(texts), embs=embed_texts(texts, device))
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
