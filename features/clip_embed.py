"""CLIP embeddings for clips (mean over sampled frames) and captions, cached to .npz.

Usage:
    python -m features.clip_embed videos data/raw/msrvtt/videos features/cache/clip/videos.npz
    python -m features.clip_embed captions data/raw/msrvtt/msrvtt_train_9k.json data/raw/msrvtt/msrvtt_test_1k.json \
        --out features/cache/clip/captions.npz

Requires torch/open_clip (see README). Decoding a video with no usable frames is reported
and makes the command exit non-zero unless --max-failures allows it.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

from features.cache_io import CacheError, find_sources, report, save_npz_atomic

MODEL, PRETRAINED = "ViT-B-32", "laion2b_s34b_b79k"
CAPTION_KEYS = ("video_ids", "captions", "embs")
VIDEO_KEYS = ("ids", "embs")


def _torch():
    try:
        import torch
    except ImportError as e:  # optional dependency: keep the error actionable
        raise CacheError(
            "CLIP features need torch; install it from pytorch.org and then "
            "`pip install open_clip_torch` (see README, Features)"
        ) from e
    return torch


def load_model(device: str):
    import open_clip

    model, _, preprocess = open_clip.create_model_and_transforms(MODEL, pretrained=PRETRAINED, device=device)
    model.eval()
    return model, preprocess, open_clip.get_tokenizer(MODEL)


def sample_frames(path: str | Path, n: int = 8) -> list:
    """n frames at evenly spaced positions, skipping the first and last 5%."""
    cap = cv2.VideoCapture(str(path))
    try:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        frames = []
        for idx in np.linspace(total * 0.05, total * 0.95, n).astype(int) if total > 0 else []:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
            ok, frame = cap.read()
            if ok:
                from PIL import Image

                frames.append(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
        return frames
    finally:
        cap.release()


def _l2(x):
    return x / x.norm(dim=-1, keepdim=True)


def embed_videos(
    paths: list[Path], device: str, n_frames: int = 8
) -> tuple[list[str], np.ndarray, list[tuple[Path, Exception]]]:
    torch = _torch()
    model, preprocess, _ = load_model(device)
    ids, embs, failures = [], [], []
    with torch.no_grad():
        for i, path in enumerate(paths):
            frames = sample_frames(path, n_frames)
            if not frames:
                failures.append((path, ValueError("no decodable frames")))
                continue
            batch = torch.stack([preprocess(f) for f in frames]).to(device)
            with torch.autocast(device_type="cuda", enabled=device == "cuda"):
                e = _l2(model.encode_image(batch).float())
            embs.append(_l2(e.mean(0)).cpu().numpy())
            ids.append(path.stem)
            if (i + 1) % 500 == 0:
                print(f"{i + 1}/{len(paths)} videos")
    if not embs:
        raise CacheError("no video produced an embedding; check the video directory")
    return ids, np.stack(embs).astype(np.float16), failures


def embed_texts(texts: list[str], device: str, batch_size: int = 512) -> np.ndarray:
    torch = _torch()
    if not texts:
        raise CacheError("no captions to embed")
    model, _, tokenizer = load_model(device)
    out = []
    with torch.no_grad():
        for i in range(0, len(texts), batch_size):
            tokens = tokenizer(texts[i : i + batch_size]).to(device)
            with torch.autocast(device_type="cuda", enabled=device == "cuda"):
                out.append(_l2(model.encode_text(tokens).float()).cpu().numpy())
    return np.concatenate(out).astype(np.float16)


def load_msrvtt_captions(json_paths: list[str]) -> dict[str, list[str]]:
    """video_id -> captions. Train files hold a list per video, test_1k a single string."""
    caps: dict[str, list[str]] = {}
    blank = 0
    for p in json_paths:
        path = Path(p)
        if not path.exists():
            raise CacheError(f"caption file not found: {path}")
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))
        except Exception as e:
            raise CacheError(f"caption file {path} is not valid JSON: {e}") from e
        if not isinstance(rows, list):
            raise CacheError(f"caption file {path} must contain a JSON list, got {type(rows).__name__}")
        for i, row in enumerate(rows):
            if not isinstance(row, dict) or "video_id" not in row or "caption" not in row:
                raise CacheError(f"{path}: row {i} needs 'video_id' and 'caption'")
            c = row["caption"]
            items = c if isinstance(c, list) else [c]
            kept = []
            for text in items:
                if not isinstance(text, str):
                    raise CacheError(f"{path}: row {i} caption is {type(text).__name__}, not str")
                if text.strip():
                    kept.append(text.strip())
                else:
                    blank += 1
            if kept:
                caps.setdefault(str(row["video_id"]), []).extend(kept)
    if not caps:
        raise CacheError(f"no captions found in {json_paths}")
    if blank:
        print(f"warning: dropped {blank} blank caption(s)", file=sys.stderr)
    return {k: list(dict.fromkeys(v)) for k, v in caps.items()}  # dedupe, keep order


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    v = sub.add_parser("videos")
    v.add_argument("video_dir")
    v.add_argument("out")
    v.add_argument("--frames", type=int, default=8)
    v.add_argument("--max-failures", type=int, default=0)
    c = sub.add_parser("captions")
    c.add_argument("json", nargs="+")
    c.add_argument("--out", required=True)
    args = ap.parse_args()

    torch = _torch()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    if args.mode == "videos":
        try:
            paths = find_sources(args.video_dir, "*.mp4", "video")
        except CacheError as e:
            print(f"error: {e}", file=sys.stderr)
            raise SystemExit(2) from e
        ids, embs, failures = embed_videos(paths, device, args.frames)
        save_npz_atomic(args.out, ids=np.array(ids), embs=embs)
        code = report("clip videos", args.out, len(ids), 0, failures, args.max_failures)
        if code:
            raise SystemExit(code)
    else:
        try:
            caps = load_msrvtt_captions(args.json)
        except CacheError as e:
            print(f"error: {e}", file=sys.stderr)
            raise SystemExit(2) from e
        vids = [vid for vid, cs in caps.items() for _ in cs]
        texts = [t for cs in caps.values() for t in cs]
        embs = embed_texts(texts, device)
        if not (len(vids) == len(texts) == len(embs)):
            raise CacheError(f"caption cache length mismatch: {len(vids)} ids, {len(texts)} texts, {len(embs)} rows")
        save_npz_atomic(args.out, video_ids=np.array(vids), captions=np.array(texts), embs=embs)
        print(f"wrote {args.out}: {len(vids)} captions over {len(caps)} videos")
    print(f"device: {device}")


if __name__ == "__main__":
    main()
