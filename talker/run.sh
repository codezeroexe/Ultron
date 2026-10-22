#!/bin/sh
# Start Ultron's voice loop: the talker model (llama.cpp), then the Pipecat server.
# Open http://localhost:7860 afterwards, allow the microphone, wear headphones.
set -e
TALKER_MODEL="$HOME/.lmstudio/models/HauhauCS/Gemma-4-E4B-Uncensored-HauhauCS-Aggressive/Gemma-4-E4B-Uncensored-HauhauCS-Aggressive-Q4_K_M.gguf"
cd "$(dirname "$0")/server"
PORT="${ULTRON_LLM_PORT:-8080}"  # another app on 8080? ULTRON_LLM_PORT=8081 ./run.sh
export ULTRON_LLM_URL="http://127.0.0.1:$PORT/v1"

if ! curl -s http://127.0.0.1:$PORT/v1/models | grep -q gguf; then  # llama-server specifically, not any app answering /health
  # Thinking off: a voice turn can't wait for hidden reasoning.
  llama-server -m "$TALKER_MODEL" --host 127.0.0.1 --port $PORT -ngl 99 -c 8192 -fa on --jinja \
    --reasoning-budget 0 --chat-template-kwargs '{"enable_thinking":false}' > llama-server.log 2>&1 &
  LLAMA_PID=$!
  trap 'kill $LLAMA_PID 2>/dev/null' EXIT INT TERM
  echo "Starting talker model..."
  until curl -s http://127.0.0.1:$PORT/health | grep -q ok; do sleep 1; done
fi

echo "Ultron is starting. Open http://localhost:7860 when you see 'Uvicorn running'."
HF_HUB_OFFLINE=1 uv run bot.py
