#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Build the Decal Press reel.
#   demo/reel/make.sh capture [seg ...]    # play the segments in Blender, save frames
#   demo/reel/make.sh edit                 # cards, captions, pointer -> out/decal-press-reel.mp4
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/.." && pwd)
REPO=$(cd "$ROOT/.." && pwd)
CACHE=$ROOT/cache/reel
REF=${DP_REF:-origin/main}          # film a clean snapshot, never the working tree
MF_REF=${MF_REF:-test-all-prs}      # blender-3mf-io fork branch for the 3MF round trip
mkdir -p "$CACHE"
case ${1:-} in
  capture)
    shift
    rm -rf "$CACHE/addon" "$CACHE/mf"
    mkdir -p "$CACHE/addon" "$CACHE/mf"
    git -C "$REPO" archive "$REF" decal_press | tar -x -C "$CACHE/addon"
    git -C "$HOME/dev/blender-3mf-io" archive "$MF_REF" io_mesh_3mf | tar -x -C "$CACHE/mf"
    [[ -e $ROOT/stickers/camo.png ]] || python3 "$ROOT/stickers/make_stickers.py"
    [[ -e $ROOT/stickers/qr_sn-0001.png ]] || python3 "$ROOT/stickers/make_stickers.py" qr
    flock /tmp/bb-blender-gui.lock "$ROOT/lib/blender.sh" --addon decal_press="$CACHE/addon/decal_press" \
      --window-fullscreen --enable-event-simulate --python "$HERE/shots.py" -- "$@" ;;
  edit)
    python3 "$HERE/edit.py" "${@:2}" ;;
  *)
    sed -n 3,5p "$0"; exit 1 ;;
esac
