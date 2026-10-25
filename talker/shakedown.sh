#!/bin/sh
# 0.13 shakedown: one pass over everything built since 0.7.4, on the Mac. Read-only: it changes no setting.
#   ./talker/shakedown.sh            build, self-checks, ultronctl reads, try_tools, idle cost
#   ./talker/shakedown.sh --live     also the end-to-end checks (start Ultron first: the app, or talker/run.sh)
# Everything goes to talker/shakedown.log; paste that file back. Each step prints ok or FAIL and carries on.
cd "$(dirname "$0")/.." || exit 1
REPO="$PWD"
LOG="$REPO/talker/shakedown.log"
: > "$LOG"
say() { echo "$*" | tee -a "$LOG"; }
step() {  # step "name" command...: runs it, keeps the last lines of its output in the log
  name="$1"; shift
  out=$("$@" 2>&1); rc=$?
  echo "$out" | tail -25 >> "$LOG"
  if [ $rc -eq 0 ]; then say "ok   $name"; else say "FAIL $name (exit $rc)"; fi
}

say "== Ultron shakedown $(date '+%Y-%m-%d %H:%M')  commit $(git rev-parse --short HEAD)  macOS $(sw_vers -productVersion)  $(sysctl -n machdep.cpu.brand_string)"

say "== 1. build"
step "mac/build.sh (app, ultronctl, brightness)" sh mac/build.sh
CTL="$REPO/mac/build/ultronctl"

say "== 2. backend self-checks (no Mac changes, temp state dir)"
cd "$REPO/talker/server" || exit 1
export ULTRON_STATE_DIR="$(mktemp -d)"
for f in test_tools.py when.py mac_actions.py personality.py place.py helpers.py gate.py router.py listen.py local.py \
         memory.py turnlog.py routines.py briefing.py stats.py health.py phone.py taskmarker.py; do
  [ -f "$f" ] && step "$f" uv run python "$f"
done
step "tasks.py --offline" uv run python tasks.py --offline
for f in power.py calls.py context.py undo.py writing.py messages.py proactive.py fm.py; do  # 0.14-0.19, when present
  [ -f "$f" ] && step "$f" uv run python "$f"
done
step "Strings gate bypass suite" python3 "$REPO/worker/test_strings.py"
unset ULTRON_STATE_DIR

say "== 3. ultronctl reads (the first run asks for Calendar, Reminders, Contacts, Accessibility: allow them)"
if [ -x "$CTL" ]; then
  today=$(date '+%Y-%m-%dT00:00:00'); tomorrow=$(date -v+1d '+%Y-%m-%dT00:00:00')
  step "bluetooth status" "$CTL" bluetooth status
  step "nightshift status" "$CTL" nightshift status
  step "keylight status" "$CTL" keylight status
  step "events today" "$CTL" events "$today" "$tomorrow"
  step "reminders" "$CTL" reminders
  step "contact (your own first name)" "$CTL" contact "$(id -F | cut -d' ' -f1)"
  step "define" "$CTL" define serendipity
  step "app list" "$CTL" app list
  step "app read Finder" "$CTL" app read Finder
else
  say "FAIL ultronctl missing: the build step failed"
fi

say "== 4. read-only tools, as Ultron would answer"
step "try_tools.py" uv run python try_tools.py

say "== 5. idle cost (60 s, nothing touched; leave the Mac alone)"
say "power source: $(pmset -g batt | head -1 | sed 's/.*from //')"
# top's POWER column is Activity Monitor's energy impact. Samples 2-7 (the first is since boot).
top -l 7 -s 10 -o cpu -stats pid,command,cpu,mem,power 2>/dev/null \
  | awk '/^PID/ {n++; next} n > 1' | grep -iE "Ultron|llama-server|python|WebKit|kokoro" > /tmp/ultron-idle.txt
if [ -s /tmp/ultron-idle.txt ]; then
  awk '{c[$2]+=$3; p[$2]+=$5; n[$2]++} END {for (k in c) printf "  %-22s cpu %5.1f%%  power %5.1f  (avg of %d)\n", k, c[k]/n[k], p[k]/n[k], n[k]}' \
    /tmp/ultron-idle.txt | tee -a "$LOG"
else
  say "  no Ultron processes running: start the app and run this again for the idle baseline"
fi

if [ "$1" = "--live" ]; then
  say "== 6. end-to-end (talks to the running Ultron; wear headphones or mute the speakers)"
  if curl -s --max-time 2 http://localhost:7860/ >/dev/null; then
    step "test_e2e.py --speed" uv run python test_e2e.py --speed
    step "test_e2e.py --personality" uv run python test_e2e.py --personality
    step "test_e2e.py --listen" uv run python test_e2e.py --listen
  else
    say "FAIL Ultron isn't running on localhost:7860"
  fi
fi

say "== done: $(grep -c '^FAIL' "$LOG") failed. Log: $LOG"
