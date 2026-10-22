#!/bin/sh
# Run one task through the Claude worker. Usage: ./ask.sh "task brief"
# Prints Claude's JSON result (ULTRON_OUT=stream-json streams each step instead, for the talker). Only project settings load, so the Strings gate is the one hook in play.
# Model: ULTRON_MODEL (default haiku), never the account default. ULTRON_TURNS caps agent turns (default 15).
# Subagents always run on Haiku; ULTRON_NO_AGENTS=1 blocks them entirely (used for the cheapest tier).
cd "$(dirname "$0")"
OUT="${ULTRON_OUT:-json}"
[ "$OUT" = stream-json ] && VERBOSE=--verbose
[ "$ULTRON_NO_AGENTS" = 1 ] && set -- "$1" --disallowedTools Agent Task
export CLAUDE_CODE_SUBAGENT_MODEL=haiku CLAUDE_CODE_DISABLE_CLAUDE_MDS=1  # no user CLAUDE.md: it leaked its writing style into reports
brief="$1"; shift
exec claude -p "$brief" --model "${ULTRON_MODEL:-haiku}" --max-turns "${ULTRON_TURNS:-15}" "$@" \
  --output-format "$OUT" $VERBOSE --setting-sources project \
  --append-system-prompt-file worker.md --no-session-persistence < /dev/null
