"""SigLIP embeddings as a second, independent encoder for the semantic reward.

Two steps. `videos` embeds every clip (mean over sampled frames, same sampling
as features.clip_embed). `records` copies an existing processed dataset and
swaps only the hidden embeddings: each candidate's clip embedding and each
record's storyboard-text embedding. Prompts, candidates, targets and record ids
are unchanged, so predictions exported for the original dataset can be scored
against the copy without re-running any model.

Usage:
    python -m features.siglip_embed videos data/raw/msrvtt/videos features/cache/siglip/videos.npz
    python -m features.siglip_embed records --videos features/cache/siglip/videos.npz \
        --processed data/processed --out data/processed_siglip

Requires torch and transformers. The model is loaded from the local Hugging Face
cache only; nothing is downloaded.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

import numpy as np

from features.cache_io import CacheError, find_sources, load_npz, report, save_npz_atomic
from features.clip_embed import sample_frames

MODEL = "google/siglip-base-patch16-224"
SPLITS = ("train", "val", "test")


class Encoder:
    def __init__(self, device: str):
        import torch
        from tokenizers import Tokenizer
        from transformers import AutoImageProcessor, AutoModel
        from transformers.utils import cached_file

        self.torch, self.device = torch, device
        try:
            self.model = AutoModel.from_pretrained(MODEL, local_files_only=True).to(device).eval()
            self.image_processor = AutoImageProcessor.from_pretrained(MODEL, local_files_only=True)
            # The fast tokenizer file carries SigLIP's lowercasing/punctuation rules and
            # the trailing </s>; reading it directly avoids the sentencepiece dependency.
            self.tokenizer = Tokenizer.from_file(
                cached_file(MODEL, "tokenizer.json", local_files_only=True))
        except OSError as e:
            raise CacheError(f"{MODEL} is not in the local Hugging Face cache: {e}") from e
        # SigLIP was trained with every text padded to 64 tokens using </s> (id 1)
        self.tokenizer.enable_truncation(max_length=64)
        self.tokenizer.enable_padding(length=64, pad_id=1, pad_token="</s>")

    def _unit(self, out) -> np.ndarray:
        x = out if self.torch.is_tensor(out) else out.pooler_output
        x = x.float()
        return (x / x.norm(dim=-1, keepdim=True)).cpu().numpy()

    def images(self, frames: list) -> np.ndarray:
        with self.torch.no_grad():
            px = self.image_processor(images=frames, return_tensors="pt")["pixel_values"].to(self.device)
            return self._unit(self.model.get_image_features(pixel_values=px))

    def texts(self, texts: list[str], batch_size: int = 256) -> np.ndarray:
        out = []
        with self.torch.no_grad():
            for i in range(0, len(texts), batch_size):
                ids = [e.ids for e in self.tokenizer.encode_batch(texts[i : i + batch_size])]
                ids = self.torch.tensor(ids, device=self.device)
                out.append(self._unit(self.model.get_text_features(input_ids=ids)))
        return np.concatenate(out)


def embed_videos(paths: list[Path], enc: Encoder, n_frames: int = 8):
    ids, embs, failures = [], [], []
    for i, path in enumerate(paths):
        frames = sample_frames(path, n_frames)
        if not frames:
            failures.append((path, ValueError("no decodable frames")))
            continue
        e = enc.images(frames).mean(0)
        embs.append(e / np.linalg.norm(e))
        ids.append(path.stem)
        if (i + 1) % 500 == 0:
            print(f"{i + 1}/{len(paths)} videos", flush=True)
    if not embs:
        raise CacheError("no video produced an embedding; check the video directory")
    return ids, np.stack(embs).astype(np.float16), failures


def reembed_records(videos_npz: Path, processed: Path, out: Path, enc: Encoder) -> dict:
    from rewards.schema import RecordStore

    cache = load_npz(videos_npz, ("ids", "embs"))
    by_id = dict(zip((str(v) for v in cache["ids"].tolist()), cache["embs"].astype(np.float32)))
    out.mkdir(parents=True, exist_ok=True)
    counts = {}
    for split in SPLITS:
        src = processed / f"{split}.pkl"
        if not src.exists():
            continue
        records = RecordStore.from_pickle(src).records()
        missing = sorted({c.clip_id for r in records for c in r.candidates} - set(by_id))
        if missing:
            raise CacheError(f"{len(missing)} clip(s) in {src} have no embedding in "
                             f"{videos_npz} (e.g. {missing[:5]})")
        text = enc.texts([r.storyboard_text for r in records]).astype(np.float32)
        for r, t in zip(records, text):
            r.text_emb = t
            for c in r.candidates:
                c.clip_emb = by_id[c.clip_id]
        RecordStore(records).to_pickle(out / f"{split}.pkl")
        shutil.copyfile(processed / f"{split}.jsonl", out / f"{split}.jsonl")
        counts[split] = len(records)
    if not counts:
        raise CacheError(f"no split pickles found in {processed}")
    manifest = {"source": str(processed), "encoder": MODEL, "videos": str(videos_npz),
                "splits": counts,
                "note": "same records and prompts as the source; only clip_emb and text_emb replaced"}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    v = sub.add_parser("videos")
    v.add_argument("video_dir")
    v.add_argument("out")
    v.add_argument("--frames", type=int, default=8)
    v.add_argument("--max-failures", type=int, default=0)
    v.add_argument("--limit", type=int, default=None, help="embed only the first N videos (smoke test)")
    r = sub.add_parser("records")
    r.add_argument("--videos", required=True)
    r.add_argument("--processed", default="data/processed")
    r.add_argument("--out", default="data/processed_siglip")
    ap.add_argument("--device", default=None)
    args = ap.parse_args()

    try:
        import torch

        device = args.device or ("cuda" if torch.cuda.is_available() else "cpu")
        enc = Encoder(device)
        if args.mode == "videos":
            paths = find_sources(args.video_dir, "*.mp4", "video")[: args.limit]
            ids, embs, failures = embed_videos(paths, enc, args.frames)
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            save_npz_atomic(args.out, ids=np.array(ids), embs=embs)
            code = report("siglip videos", args.out, len(ids), 0, failures, args.max_failures)
            if code:
                raise SystemExit(code)
        else:
            print(json.dumps(reembed_records(Path(args.videos), Path(args.processed),
                                             Path(args.out), enc), indent=2))
    except CacheError as e:
        print(f"error: {e}", file=sys.stderr)
        raise SystemExit(2) from e
    print(f"device: {device}")


if __name__ == "__main__":
    main()
