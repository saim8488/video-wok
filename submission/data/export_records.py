"""Export the decision records to a plain JSONL file for submission.

Run from the repository root on the machine that holds data/processed/:

    python submission/data/export_records.py --processed data/processed --out submission/data

Writes one file per split (train/val/test_records.jsonl). Each line holds the
visible prompt fields, the source ids of the four candidate videos and the
track, and the target index, so every record can be rebuilt from the public
MSR-VTT and FMA-small datasets. Embeddings and motion curves are left out: they
are large and can be recomputed with the feature scripts. Field meanings are in
submission/codebook.md.

The data has no personal information: MSR-VTT and FMA are public research
datasets, so there is nothing to anonymise beyond keeping only these ids.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repository root
from rewards.schema import RecordStore  # noqa: E402


def export(processed: Path, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for split in ("train", "val", "test"):
        store = RecordStore.from_pickle(processed / f"{split}.pkl")
        path = out / f"{split}_records.jsonl"
        with open(path, "w", encoding="utf-8") as f:
            for r in store.records():
                row = {
                    "record_id": r.record_id,
                    "split": split,
                    **r.visible_view(),
                    "candidate_video_ids": [c.clip_id for c in r.candidates],
                    "track_id": r.meta.get("track"),
                    "segment_start": r.meta.get("segment_start"),
                    "target_video_id": r.meta.get("target_video"),
                    "target_index": r.meta.get("target_index"),
                }
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"{split}: {len(store)} records -> {path}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--processed", type=Path, default=Path("data/processed"))
    ap.add_argument("--out", type=Path, default=Path("submission/data"))
    args = ap.parse_args()
    export(args.processed, args.out)
