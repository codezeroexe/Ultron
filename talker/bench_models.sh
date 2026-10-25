#!/bin/sh
# Talker benchmark over every candidate in models.txt (download them first: ./download_models.sh): serves each
# model on its own port, runs server/talker_bench.py, stops it.
# Results: server/talker_bench.log, one JSON line per model. Ultron's own talker can stay running.
#   ./bench_models.sh            all candidates, 3 runs per case
#   ./bench_models.sh 1 Hermes   1 run each, only models whose name contains "Hermes"
cd "$(dirname "$0")/server"
RUNS="${1:-3}"
ONLY="$2"
PORT=8099
DEST="$HOME/.lmstudio/models"

PID=""
trap 'kill $PID 2>/dev/null; exit 1' INT TERM
# The loop reads the file directly (not through a pipe) so it runs in this shell and the trap can stop the server.
while IFS='|' read -r NAME REPO PATTERN; do
  case "$NAME" in '#'*|'') continue ;; *"$ONLY"*) ;; *) continue ;; esac
  SRC=$(ls "$DEST/$REPO"/$PATTERN 2>/dev/null | head -1)
  [ -n "$SRC" ] || { echo "skip $NAME: not downloaded (./download_models.sh)"; continue; }
  echo "== $NAME ($SRC)"
  # Something else on the port (a server left over from an interrupted run) would answer in place of this model.
  if curl -s --max-time 2 http://127.0.0.1:$PORT/health >/dev/null; then
    echo "stop: port $PORT is already in use. Free it with: kill \$(lsof -t -iTCP:$PORT -sTCP:LISTEN)"; exit 1
  fi
  # Same settings as run.sh: thinking off, a voice turn can't wait for hidden reasoning.
  llama-server -m "$SRC" --host 127.0.0.1 --port $PORT -ngl 99 -c 8192 -fa on --jinja \
    --reasoning-budget 0 --chat-template-kwargs '{"enable_thinking":false}' </dev/null > bench-llama.log 2>&1 &
  PID=$!
  until curl -s http://127.0.0.1:$PORT/health | grep -q ok; do
    kill -0 $PID 2>/dev/null || { echo "skip $NAME: llama-server stopped, see server/bench-llama.log"; tail -3 bench-llama.log; PID=""; break; }
    sleep 2
  done
  [ -n "$PID" ] || continue
  kill -0 $PID 2>/dev/null || { echo "stop: the server answering on port $PORT is not this model"; exit 1; }
  ULTRON_LLM_URL="http://127.0.0.1:$PORT/v1" uv run python talker_bench.py "$NAME" "$RUNS" </dev/null
  kill $PID; wait $PID 2>/dev/null; PID=""
done < ../models.txt
echo "All results: talker/server/talker_bench.log"
