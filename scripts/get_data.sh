#!/usr/bin/env bash
# Download the three public benchmarks into data/raw/ (gitignored; each dataset keeps its own license).
#   scripts/get_data.sh                 # -> data/raw/
#   DEST=/tmp/raw scripts/get_data.sh   # somewhere else
set -euo pipefail
cd "$(dirname "$0")/.."
DEST="${DEST:-data/raw}"
mkdir -p "$DEST/simpleqa" "$DEST/hotpotqa" "$DEST/freshqa"

# SimpleQA: the official test set (4,326 questions) from OpenAI simple-evals
curl -fsSL -o "$DEST/simpleqa/simple_qa_test_set.csv" \
  https://openaipublic.blob.core.windows.net/simple-evals/simple_qa_test_set.csv

# HotpotQA: first 500 dev questions (distractor config) via the Hugging Face datasets-server rows API
for off in 0 100 200 300 400; do
  curl -fsSL -o "$DEST/hotpotqa/rows_${off}.json" \
    "https://datasets-server.huggingface.co/rows?dataset=hotpotqa%2Fhotpot_qa&config=distractor&split=validation&offset=${off}&length=100"
done

# FreshQA: the 2026-04-21 release (the FreshQA authors publish one sheet per release)
curl -fsSL -o "$DEST/freshqa/freshqa_2026-04-21.csv" \
  "https://docs.google.com/spreadsheets/d/1_8mi-yuK30mvoDJu1KQXD6ODem7MKMcIgVAwDSzJkjM/export?format=csv"

echo "datasets written to $DEST"
