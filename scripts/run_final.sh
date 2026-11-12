#!/usr/bin/env bash
# Final training queue under the clip-relative cut reward (2026-11-12).
# Runs one job at a time on the single GPU; every policy is exported and scored
# on the validation split right after it trains. A failed step is logged and the
# queue moves on. Outputs: runs/<name>/, runs/<name>.log, runs/eval_v3_relcut/.
#
#   bash scripts/run_final.sh            # everything
#   bash scripts/run_final.sh dpo_s0     # only the named step(s)
cd "$(dirname "$0")/.." || exit 1
PY=.venv/Scripts/python
CFG=configs/train.yaml
EVAL=runs/eval_v3_relcut
mkdir -p "$EVAL"

evaluate() {  # name
  local name=$1
  $PY -m train.predict --config $CFG --adapter "runs/$name" --split val \
      --out "$EVAL/${name}_predictions.jsonl" >> "runs/$name.log" 2>&1 &&
  $PY -m eval.report --records data/processed/val.pkl \
      --predictions "$EVAL/${name}_predictions.jsonl" --out "$EVAL/$name" >> "runs/$name.log" 2>&1
}

step() {  # name, then the training command
  local name=$1; shift
  if [ -f "$EVAL/$name/report.json" ]; then echo "$(date +%T) skip $name (already scored)"; return; fi
  echo "$(date +%T) start $name"
  if "$@" > "runs/$name.log" 2>&1 && evaluate "$name"; then
    echo "$(date +%T) done  $name"
  else
    echo "$(date +%T) FAILED $name (see runs/$name.log)"
  fi
}

dpo()  { $PY -m train.dpo  --config $CFG --output-dir "runs/$1" --seed "$2"; }
grpo() { local name=$1 seed=$2 agg=$3; shift 3
         $PY -m train.grpo --config $CFG --output-dir "runs/$name" --seed "$seed" --aggregation "$agg" "$@"; }

run() {
  case $1 in
    dpo_s0)       step dpo_s0 dpo dpo_s0 0 ;;
    dpo_s1)       step dpo_s1 dpo dpo_s1 1 ;;
    dpo_s2)       step dpo_s2 dpo dpo_s2 2 ;;
    # MO-GRPO continuing from the DPO adapter: DPO sets clip choice, GRPO tunes on top
    grpo_mo_dpo)  step grpo_mo_dpo  grpo grpo_mo_dpo  0 normalize_then_sum --init-adapter runs/dpo_s0 ;;
    # MO-GRPO from the base model, and the same run with TRL's default aggregation
    grpo_mo)      step grpo_mo      grpo grpo_mo      0 normalize_then_sum ;;
    grpo_sum)     step grpo_sum     grpo grpo_sum     0 sum_then_normalize ;;
    *) echo "unknown step: $1"; exit 2 ;;
  esac
}

steps=("$@")
[ ${#steps[@]} -eq 0 ] && steps=(dpo_s0 grpo_mo_dpo grpo_mo dpo_s1 dpo_s2 grpo_sum)
for s in "${steps[@]}"; do run "$s"; done
echo "$(date +%T) queue finished"
