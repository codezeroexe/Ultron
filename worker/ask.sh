#!/bin/sh
# Run one task through the Claude worker. Usage: ./ask.sh "task brief"
# Prints Claude's JSON result (ULTRON_OUT=stream-json streams each step instead, for the talker). Only project settings load, so the Strings gate is the one hook in play.
cd "$(dirname "$0")"
OUT="${ULTRON_OUT:-json}"
[ "$OUT" = stream-json ] && VERBOSE=--verbose
exec claude -p "$1" --output-format "$OUT" $VERBOSE --setting-sources project \
  --append-system-prompt-file worker.md --no-session-persistence < /dev/null
