#!/bin/sh
# Talker benchmark over every 0.7.3 candidate: downloads each model (llama-server -hf, cached in
# ~/Library/Caches/llama.cpp), serves it on its own port, runs server/talker_bench.py, stops it.
# Results: server/talker_bench.log, one JSON line per model. Ultron's own talker can stay running.
#   ./bench_models.sh            all candidates, 3 runs per case
#   ./bench_models.sh 1 Hermes   1 run each, only models whose name contains "Hermes"
# The first run downloads about 25 GB in total. A repo or quant tag that fails is reported and skipped.
cd "$(dirname "$0")/server"
RUNS="${1:-3}"
ONLY="$2"
PORT=8099
BASELINE="$HOME/.lmstudio/models/HauhauCS/Gemma-4-E4B-Uncensored-HauhauCS-Aggressive/Gemma-4-E4B-Uncensored-HauhauCS-Aggressive-Q4_K_M.gguf"

# name|source: a local .gguf path, or repo:quant on Hugging Face
MODELS="Gemma 4 E4B retune (baseline)|$BASELINE
Gemma 4 E4B instruct|unsloth/gemma-4-E4B-it-GGUF:UD-Q4_K_XL
Gemma 4 E2B instruct|unsloth/gemma-4-E2B-it-GGUF:Q4_K_M
Qwen3-4B instruct 2507|unsloth/Qwen3-4B-Instruct-2507-GGUF:Q4_K_M
Hermes 3 8B|NousResearch/Hermes-3-Llama-3.1-8B-GGUF:Q4_K_M
Dolphin 3.0 8B|dphn/Dolphin3.0-Llama3.1-8B-GGUF:Q4_K_M
Stheno v3.2 8B|QuantFactory/L3-8B-Stheno-v3.2-GGUF:Q4_K_M"

PID=""
trap 'kill $PID 2>/dev/null; exit 1' INT TERM
echo "$MODELS" | while IFS='|' read -r NAME SRC; do
  case "$NAME" in *"$ONLY"*) ;; *) continue ;; esac
  case "$SRC" in
    /*) [ -f "$SRC" ] || { echo "skip $NAME: $SRC not found"; continue; }; FROM="-m $SRC" ;;
    *) FROM="-hf $SRC" ;;
  esac
  echo "== $NAME ($SRC)"
  # Same settings as run.sh: thinking off, a voice turn can't wait for hidden reasoning.
  llama-server $FROM --host 127.0.0.1 --port $PORT -ngl 99 -c 8192 -fa on --jinja \
    --reasoning-budget 0 --chat-template-kwargs '{"enable_thinking":false}' > bench-llama.log 2>&1 &
  PID=$!
  until curl -s http://127.0.0.1:$PORT/health | grep -q ok; do
    kill -0 $PID 2>/dev/null || { echo "skip $NAME: llama-server stopped, see server/bench-llama.log"; tail -3 bench-llama.log; PID=""; break; }
    sleep 2
  done
  [ -n "$PID" ] || continue
  ULTRON_LLM_URL="http://127.0.0.1:$PORT/v1" uv run python talker_bench.py "$NAME" "$RUNS"
  kill $PID; wait $PID 2>/dev/null; PID=""
done
echo "All results: talker/server/talker_bench.log"
