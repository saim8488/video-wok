#!/usr/bin/env bash
# Downloads raw data into data/raw/. Re-running skips verified files and resumes partial ones.
#   bash data/download_data.sh            # MSR-VTT + FMA (core)
#   bash data/download_data.sh msrvtt     # one dataset only; run msrvtt and fma in parallel to save time
#   bash data/download_data.sh fma
#   bash data/download_data.sh extra      # QVHighlights annotations + RefineCut-Bench metadata
#   bash data/download_data.sh all        # everything
#
# Every checksummed file is verified. A file that exists but fails its checksum, an empty
# file, or a corrupt zip is a hard error naming the file; delete it and re-run. Nothing is
# silently treated as "already downloaded".
set -euo pipefail

RAW="$(cd "$(dirname "$0")" && pwd)/raw"
mkdir -p "$RAW"

need() { command -v "$1" >/dev/null 2>&1 || { echo "error: required command not found: $1" >&2; exit 2; }; }

need curl
need unzip

sha1_ok() {  # sha1 file
  local sha="$1" file="$2"
  if command -v sha1sum >/dev/null 2>&1; then
    echo "$sha  $file" | sha1sum -c --status -
  else
    echo "$sha  $file" | shasum -a 1 -c --status -
  fi
}

fetch() {  # url dest [sha1]
  local url="$1" dest="$2" sha="${3:-}" parent
  parent="$(dirname "$dest")"
  mkdir -p "$parent"
  if [[ -e "$dest" ]]; then
    if [[ ! -s "$dest" ]]; then
      echo "error: $dest exists but is empty; delete it and re-run" >&2
      return 1
    fi
    if [[ -n "$sha" ]] && ! sha1_ok "$sha" "$dest"; then
      echo "error: $dest exists but its SHA-1 does not match $sha" >&2
      echo "       delete $dest (and $dest.part, if present) and re-run" >&2
      return 1
    fi
    echo "cached $dest"
    return 0
  fi
  echo "-> $url"
  # the FMA host drops long connections; retry on any error and resume from the .part
  if ! curl -L --fail --retry 20 --retry-all-errors --retry-delay 5 -C - -o "$dest.part" "$url"; then
    echo "error: download failed for $url" >&2
    echo "       $dest.part is kept so a re-run resumes it" >&2
    return 1
  fi
  if [[ ! -s "$dest.part" ]]; then
    echo "error: downloaded $url but $dest.part is empty" >&2
    rm -f "$dest.part"
    return 1
  fi
  if [[ -n "$sha" ]] && ! sha1_ok "$sha" "$dest.part"; then
    echo "error: SHA-1 mismatch for $url" >&2
    rm -f "$dest.part"
    return 1
  fi
  mv "$dest.part" "$dest"
}

extract_zip() {  # zip dest_dir
  local zip="$1" dest="$2" tmp n only
  if [[ -d "$dest" ]]; then
    echo "cached $dest"
    return 0
  fi
  echo "verifying $zip"
  if ! unzip -tq "$zip" >/dev/null; then
    echo "error: $zip is not a valid archive (truncated or corrupt)" >&2
    echo "       delete $zip and re-run" >&2
    return 1
  fi
  mkdir -p "$(dirname "$dest")"
  tmp="$(mktemp -d "${dest}.tmp.XXXXXX")"
  if ! unzip -q "$zip" -d "$tmp"; then
    echo "error: failed to extract $zip" >&2
    rm -rf "$tmp"
    return 1
  fi
  n="$(find "$tmp" -mindepth 1 -maxdepth 1 | wc -l)"
  if [[ "$n" -eq 1 ]]; then
    only="$(find "$tmp" -mindepth 1 -maxdepth 1)"
    if [[ -d "$only" ]]; then
      mv "$only" "$dest"
      rm -rf "$tmp"
      echo "extracted $dest"
      return 0
    fi
  fi
  mv "$tmp" "$dest"
  echo "extracted $dest"
}

require_nonempty() {  # path description
  if [[ ! -s "$1" ]]; then
    echo "error: expected $2 at $1, but it is missing or empty" >&2
    return 1
  fi
}

msrvtt() {
  # Hugging Face mirror friedrichor/MSR-VTT (videos 2.2 GB + caption JSONs).
  # No license on the mirror; the original MSR-VTT terms apply (research use).
  local hf=https://huggingface.co/datasets/friedrichor/MSR-VTT/resolve/main
  local f
  mkdir -p "$RAW/msrvtt"
  for f in msrvtt_train_9k.json msrvtt_train_7k.json msrvtt_test_1k.json MSRVTT_Videos.zip; do
    fetch "$hf/$f" "$RAW/msrvtt/$f"
  done
  extract_zip "$RAW/msrvtt/MSRVTT_Videos.zip" "$RAW/msrvtt/videos"
  require_nonempty "$RAW/msrvtt/msrvtt_train_9k.json" "MSR-VTT train captions"
  require_nonempty "$RAW/msrvtt/msrvtt_test_1k.json" "MSR-VTT test captions"
  if ! find "$RAW/msrvtt/videos" -maxdepth 1 -name '*.mp4' -print -quit | grep -q .; then
    echo "error: no .mp4 files under $RAW/msrvtt/videos after extraction" >&2
    return 1
  fi
}

fma() {
  # github.com/mdeff/fma. Metadata CC BY 4.0; audio under each artist's CC license.
  mkdir -p "$RAW/fma"
  fetch https://os.unil.cloud.switch.ch/fma/fma_metadata.zip "$RAW/fma/fma_metadata.zip" f0df49ffe5f2a6008d7dc83c6915b31835dfe733
  fetch https://os.unil.cloud.switch.ch/fma/fma_small.zip    "$RAW/fma/fma_small.zip"    ade154f733639d52e35e32f5593efe5be76c6d70
  extract_zip "$RAW/fma/fma_metadata.zip" "$RAW/fma/fma_metadata"
  extract_zip "$RAW/fma/fma_small.zip"    "$RAW/fma/fma_small"
  require_nonempty "$RAW/fma/fma_metadata/tracks.csv" "FMA metadata table"
  if ! find "$RAW/fma/fma_small" -name '*.mp3' -print -quit | grep -q .; then
    echo "error: no .mp3 files under $RAW/fma/fma_small after extraction" >&2
    return 1
  fi
}

extra() {
  # QVHighlights annotations (CC BY-NC-SA 4.0). Raw videos are a separate large tarball,
  # see the "Prerequisites" section of github.com/jayleicn/moment_detr.
  mkdir -p "$RAW/qvhighlights"
  local qv=https://raw.githubusercontent.com/jayleicn/moment_detr/main/data f
  for f in highlight_train_release.jsonl highlight_val_release.jsonl highlight_test_release.jsonl; do
    fetch "$qv/$f" "$RAW/qvhighlights/$f"
    require_nonempty "$RAW/qvhighlights/$f" "QVHighlights annotation"
  done
  # RefineCut-Bench metadata only (CC BY-NC 4.0; no raw media).
  need huggingface-cli
  if [[ ! -d "$RAW/refinecut_bench" ]]; then
    huggingface-cli download Randallhy/RefineCut-Bench --repo-type dataset --local-dir "$RAW/refinecut_bench"
  else
    echo "cached $RAW/refinecut_bench"
  fi
  require_nonempty "$RAW/refinecut_bench/README.md" "RefineCut-Bench README"
}

case "${1:-core}" in
  core)   msrvtt; fma ;;
  msrvtt) msrvtt ;;
  fma)    fma ;;
  extra)  extra ;;
  all)    msrvtt; fma; extra ;;
  -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
  *) echo "unknown target: $1 (expected core, msrvtt, fma, extra or all)" >&2; exit 2 ;;
esac

echo "done: $RAW"
