#!/usr/bin/env bash
# shot-diff.sh BEFORE AFTER [OUT.png]: how different two screenshots are (UI work: a before/after of the same tab at the same size).
# Prints SSIM (1.000 = identical; ffmpeg's ssim filter, https://ffmpeg.org/ffmpeg-filters.html#ssim) and writes OUT.png (default
# shot-diff.png), a difference image where black = unchanged. Works on frames from `fast.py eagle-live OUT.jpg` and scripts/shots.py.
# Prior art: ffmpeg ssim + blend=difference (no extra install: ffmpeg is on Ra).
set -euo pipefail
a=${1:?usage: shot-diff.sh BEFORE AFTER [OUT.png]}; b=${2:?usage: shot-diff.sh BEFORE AFTER [OUT.png]}; out=${3:-shot-diff.png}
ffmpeg -hide_banner -loglevel info -i "$a" -i "$b" -lavfi "[0:v][1:v]scale2ref[x][y];[x][y]ssim" -f null - 2>&1 | grep -o 'All:[0-9.]*' | tail -1 | sed 's/All:/SSIM /'
ffmpeg -hide_banner -loglevel error -y -i "$a" -i "$b" -lavfi "[0:v][1:v]scale2ref[x][y];[x][y]blend=all_mode=difference,eq=brightness=0.2:contrast=4" -frames:v 1 "$out"
echo "difference image: $out"
