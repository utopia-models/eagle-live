#!/usr/bin/env bash
# setup-stt.sh: install Eagle Live's bundled local speech-to-text (faster-whisper, CPU) into $EAGLE_LIVE_DATA/stt-venv.
# Eagle Live finds it there by itself (EAGLE_LIVE_STT=local, the default). Optional: --model NAME downloads that model now
# (default base.en) so the first practice answer does not wait for it.
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
data=${EAGLE_LIVE_DATA:-$HOME/.eagle-live}
model=base.en
[ "${1:-}" = "--model" ] && model=${2:?--model NAME}
venv="$data/stt-venv"
python3 -m venv "$venv"
"$venv/bin/python" -m pip install -q --upgrade pip
"$venv/bin/python" -m pip install -q -r "$here/server/requirements-stt.txt"
"$venv/bin/python" -c "from faster_whisper import WhisperModel; WhisperModel('$model', device='cpu', compute_type='int8')"
echo "setup-stt: $venv ready (model $model); Eagle Live uses it with EAGLE_LIVE_STT=local (the default)"
