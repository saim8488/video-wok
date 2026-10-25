#!/usr/bin/env bash
# Downloads raw data into data/raw/. Re-running skips files that already exist.
#   bash data/download_data.sh            # MSR-VTT + FMA (core, ~9.7 GB)
#   bash data/download_data.sh --all      # also QVHighlights annotations + RefineCut-Bench metadata
set -euo pipefail

RAW="$(cd "$(dirname "$0")" && pwd)/raw"
mkdir -p "$RAW"

fetch() {  # url dest [sha1]
  local url="$1" dest="$2" sha="${3:-}"
  if [[ ! -f "$dest" ]]; then
    echo "-> $url"
    curl -L --fail --retry 3 -C - -o "$dest.part" "$url"
    mv "$dest.part" "$dest"
  fi
  if [[ -n "$sha" ]]; then
    echo "$sha  $dest" | sha1sum -c -
  fi
}

# --- MSR-VTT: Hugging Face mirror friedrichor/MSR-VTT (videos 2.2 GB + caption JSONs).
# No license on the mirror; the original MSR-VTT terms apply (research use).
HF=https://huggingface.co/datasets/friedrichor/MSR-VTT/resolve/main
mkdir -p "$RAW/msrvtt"
for f in msrvtt_train_9k.json msrvtt_train_7k.json msrvtt_test_1k.json MSRVTT_Videos.zip; do
  fetch "$HF/$f" "$RAW/msrvtt/$f"
done
[[ -d "$RAW/msrvtt/videos" ]] || { unzip -q "$RAW/msrvtt/MSRVTT_Videos.zip" -d "$RAW/msrvtt/videos_tmp" && mv "$RAW/msrvtt/videos_tmp" "$RAW/msrvtt/videos"; }

# --- FMA (github.com/mdeff/fma). Metadata CC BY 4.0; audio under each artist's CC license.
mkdir -p "$RAW/fma"
fetch https://os.unil.cloud.switch.ch/fma/fma_metadata.zip "$RAW/fma/fma_metadata.zip" f0df49ffe5f2a6008d7dc83c6915b31835dfe733
fetch https://os.unil.cloud.switch.ch/fma/fma_small.zip    "$RAW/fma/fma_small.zip"    ade154f733639d52e35e32f5593efe5be76c6d70
[[ -d "$RAW/fma/fma_metadata" ]] || unzip -q "$RAW/fma/fma_metadata.zip" -d "$RAW/fma"
[[ -d "$RAW/fma/fma_small" ]]    || unzip -q "$RAW/fma/fma_small.zip"    -d "$RAW/fma"

if [[ "${1:-}" == "--all" ]]; then
  # --- QVHighlights annotations (CC BY-NC-SA 4.0). Raw videos are a separate large tarball,
  # see the "Prerequisites" section of github.com/jayleicn/moment_detr.
  mkdir -p "$RAW/qvhighlights"
  QV=https://raw.githubusercontent.com/jayleicn/moment_detr/main/data
  for f in highlight_train_release.jsonl highlight_val_release.jsonl highlight_test_release.jsonl; do
    fetch "$QV/$f" "$RAW/qvhighlights/$f"
  done

  # --- RefineCut-Bench metadata only (CC BY-NC 4.0; no raw media). Useful as a comparison
  # point and for its 499 music tracks with beat times. Needs `pip install huggingface_hub`.
  huggingface-cli download Randallhy/RefineCut-Bench --repo-type dataset --local-dir "$RAW/refinecut_bench"
fi

echo "done: $RAW"
