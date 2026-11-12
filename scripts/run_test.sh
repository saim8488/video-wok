#!/usr/bin/env bash
# One-time test-split evaluation of the policies chosen on validation (2026-11-12).
# The test split is not used for any choice; run this once. One job at a time on
# the GPU. Outputs: runs/eval_test/<name>_predictions.jsonl, runs/eval_test/<name>/,
# runs/eval_test/paired/, runs/eval_test.log.
cd "$(dirname "$0")/.." || exit 1
PY=.venv/Scripts/python
CFG=configs/train.yaml
OUT=runs/eval_test
mkdir -p "$OUT"
POLICIES=(base dpo_s0 dpo_s1 dpo_s2 grpo_sum grpo_mo)

for name in "${POLICIES[@]}"; do
  if [ -f "$OUT/$name/report.json" ]; then echo "$(date +%T) skip $name"; continue; fi
  echo "$(date +%T) start $name"
  adapter=(); [ "$name" = base ] || adapter=(--adapter "runs/$name")
  if $PY -m train.predict --config $CFG "${adapter[@]}" --split test \
        --out "$OUT/${name}_predictions.jsonl" >> "$OUT/$name.log" 2>&1 &&
     $PY -m eval.report --records data/processed/test.pkl \
        --predictions "$OUT/${name}_predictions.jsonl" --out "$OUT/$name" >> "$OUT/$name.log" 2>&1; then
    echo "$(date +%T) done  $name"
  else
    echo "$(date +%T) FAILED $name (see $OUT/$name.log)"
  fi
done

args=()
for name in "${POLICIES[@]}"; do args+=(--policy "$name=$OUT/${name}_predictions.jsonl"); done
for name in "${POLICIES[@]:1}"; do args+=(--pair "$name:base"); done
args+=(--pair dpo_s0:grpo_sum --pair dpo_s0:grpo_mo --pair grpo_mo:grpo_sum)
$PY -m eval.compare --records data/processed/test.pkl --out "$OUT/paired" "${args[@]}"
echo "$(date +%T) test split finished"
