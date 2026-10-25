#!/bin/sh
# Start Ultron's voice loop: the talker model (llama.cpp), then the Pipecat server.
# Open http://localhost:7860 afterwards, allow the microphone, wear headphones.
set -e
# ULTRON_TALKER_MODEL swaps the talker (a .gguf path), e.g. for talker_bench.py.
# Gemma 4 E2B instruct: won the 0.7.3 talker benchmark (twice as fast as the E4B retune, same markers). Get it with
# ./download_models.sh E2B. The old talker: ULTRON_TALKER_MODEL=$HOME/.lmstudio/models/HauhauCS/Gemma-4-E4B-Uncensored-HauhauCS-Aggressive/Gemma-4-E4B-Uncensored-HauhauCS-Aggressive-Q4_K_M.gguf
TALKER_MODEL="${ULTRON_TALKER_MODEL:-$HOME/.lmstudio/models/unsloth/gemma-4-E2B-it-GGUF/gemma-4-E2B-it-Q4_K_M.gguf}"
cd "$(dirname "$0")/server"

# Port: ULTRON_LLM_PORT wins. Else 8080 if free or already llama-server, else first free 8081-8090.
if [ -n "$ULTRON_LLM_PORT" ]; then
  PORT="$ULTRON_LLM_PORT"
elif curl -s --max-time 2 http://127.0.0.1:8080/v1/models | grep -q '\.gguf'; then
  PORT=8080
elif ! lsof -nP -iTCP:8080 -sTCP:LISTEN >/dev/null 2>&1; then
  PORT=8080
else
  PORT=""
  for p in 8081 8082 8083 8084 8085 8086 8087 8088 8089 8090; do
    if ! lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null 2>&1; then PORT=$p; break; fi
  done
  [ -n "$PORT" ] || { echo "No free port 8080-8090 for the talker model." >&2; exit 1; }
fi
export ULTRON_LLM_URL="http://127.0.0.1:$PORT/v1"

# Stop only what this script started (an attached llama-server is left alone).
BOT_PID=""
LLAMA_PID=""
cleanup() { kill $BOT_PID $LLAMA_PID 2>/dev/null; }
trap 'cleanup; exit 0' INT TERM
trap cleanup EXIT

# health.py (1.4) restarts the talker only when this script started it, with the same command line (keep in step).
export ULTRON_LLAMA_OWNED=0
if ! curl -s http://127.0.0.1:$PORT/v1/models | grep -q gguf; then  # llama-server specifically, not any app answering /health
  # Thinking off: a voice turn can't wait for hidden reasoning.
  llama-server -m "$TALKER_MODEL" --host 127.0.0.1 --port $PORT -ngl 99 -c 8192 -fa on --jinja \
    --reasoning-budget 0 --chat-template-kwargs '{"enable_thinking":false}' > llama-server.log 2>&1 &
  LLAMA_PID=$!
  export ULTRON_LLAMA_OWNED=1 ULTRON_LLAMA_PID=$LLAMA_PID ULTRON_LLAMA_MODEL="$TALKER_MODEL"
  echo "Starting talker model on port $PORT..."
  until curl -s http://127.0.0.1:$PORT/health | grep -q ok; do sleep 1; done
fi

echo "Ultron is starting. Open http://localhost:7860 when you see 'Uvicorn running'."
# Background + wait, so a SIGTERM reaches the trap at once instead of after bot.py exits.
HF_HUB_OFFLINE=1 uv run bot.py &
BOT_PID=$!
wait $BOT_PID
