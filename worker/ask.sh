#!/bin/sh
# Run one task through the Claude worker. Usage: ./ask.sh "task brief"
# Prints Claude's JSON result. Only project settings load, so the Strings gate is the one hook in play.
cd "$(dirname "$0")"
exec claude -p "$1" --output-format json --setting-sources project \
  --append-system-prompt-file worker.md --no-session-persistence < /dev/null
