#!/usr/bin/env bash
# setup-stt.sh: install Vizier's bundled local speech-to-text (faster-whisper, CPU) into $VIZIER_DATA/stt-venv.
# Vizier finds it there by itself (VIZIER_STT=local, the default). Optional: --model NAME downloads that model now
# (default base.en) so the first practice answer does not wait for it.
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
data=${VIZIER_DATA:-$HOME/.vizier}
model=base.en
[ "${1:-}" = "--model" ] && model=${2:?--model NAME}
venv="$data/stt-venv"
python3 -m venv "$venv"
"$venv/bin/python" -m pip install -q --upgrade pip
"$venv/bin/python" -m pip install -q -r "$here/server/requirements-stt.txt"
"$venv/bin/python" -c "from faster_whisper import WhisperModel; WhisperModel('$model', device='cpu', compute_type='int8')"
echo "setup-stt: $venv ready (model $model); Vizier uses it with VIZIER_STT=local (the default)"
