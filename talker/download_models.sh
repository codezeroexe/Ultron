#!/bin/sh
# Download the talker candidates in models.txt (about 25 GB) into ~/.lmstudio/models/<repo>, where LM Studio
# and run.sh look. Already downloaded files are skipped. A repo or pattern that fails is reported and skipped.
#   ./download_models.sh           all
#   ./download_models.sh Hermes    only names containing "Hermes"
cd "$(dirname "$0")"
DEST="$HOME/.lmstudio/models"
grep -v '^#' models.txt | while IFS='|' read -r NAME REPO PATTERN; do
  case "$NAME" in *"$1"*) ;; *) continue ;; esac
  echo "== $NAME ($REPO, $PATTERN)"
  uvx --from huggingface_hub hf download "$REPO" --include "$PATTERN" --local-dir "$DEST/$REPO" </dev/null \
    || { echo "failed: $NAME"; continue; }
  ls "$DEST/$REPO"/$PATTERN >/dev/null 2>&1 || echo "failed: $NAME: no file matched $PATTERN in $REPO"
done
