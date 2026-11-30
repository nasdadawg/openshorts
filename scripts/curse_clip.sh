#!/bin/bash
# Curse a clip: apply the comedy bot's "cursed POV" preset to an OpenShorts-rendered clip.
#
# OpenShorts finds + cuts + reframes the moment; this adds the human-feel layer —
# SFX (Openverse/local), Whisper word-level captions, profanity censor, demon-voice
# turn, invert flash and the cold-teal grade.
#
# Usage:
#   scripts/curse_clip.sh /path/to/clip.mp4
#   scripts/curse_clip.sh /path/to/clip.mp4 --preset cursed_pov --vertical
#
# Output lands next to the input as <name>_cursed.mp4 (+ a <19 MiB Discord preview).
set -euo pipefail

COMEDY_BOT="${COMEDY_BOT:-$HOME/comedy-bot}"

if [ $# -lt 1 ]; then
  echo "Usage: $0 <clip.mp4> [extra sfx_bot.py args...]" >&2
  exit 2
fi

CLIP="$1"
shift

if [ ! -f "$CLIP" ]; then
  echo "clip not found: $CLIP" >&2
  exit 1
fi

if [ ! -x "$COMEDY_BOT/.venv/bin/python" ]; then
  echo "comedy bot not found at $COMEDY_BOT (or .venv missing)" >&2
  exit 1
fi

echo "[curse] running comedy bot on: $CLIP"
cd "$COMEDY_BOT"
exec .venv/bin/python sfx_bot.py run --preset cursed_pov --vertical "$@" "$CLIP"
