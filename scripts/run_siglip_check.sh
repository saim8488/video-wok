#!/usr/bin/env bash
# Robustness check: rescore every exported validation prediction with the
# semantic reward computed from SigLIP instead of CLIP. No model is retrained;
# records and prompts are identical (see features/siglip_embed.py).
# Outputs: features/cache/siglip/videos.npz, data/processed_siglip/, runs/eval_v3_siglip/.
cd "$(dirname "$0")/.." || exit 1
PY=.venv/Scripts/python
OUT=runs/eval_v3_siglip
mkdir -p "$OUT"
set -e
[ -f features/cache/siglip/videos.npz ] ||
  $PY -m features.siglip_embed videos data/raw/msrvtt/videos features/cache/siglip/videos.npz
[ -f data/processed_siglip/val.pkl ] ||
  $PY -m features.siglip_embed records --videos features/cache/siglip/videos.npz \
      --processed data/processed --out data/processed_siglip
set +e
for f in runs/eval_v2/{base,sft,grpo_v2}_predictions.jsonl runs/eval_v3_relcut/*_predictions.jsonl; do
  [ -f "$f" ] || continue
  name=$(basename "$f" _predictions.jsonl)
  $PY -m eval.report --records data/processed_siglip/val.pkl --predictions "$f" --out "$OUT/$name" \
    > /dev/null 2>&1 && echo "scored $name" || echo "FAILED $name"
done
echo "$(date +%T) siglip check finished"
