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
# A distro Python without ensurepip (Debian/Ubuntu with no python3-venv package) cannot make a venv with pip in it;
# then the venv is made bare and the host's own pip (>= 22.3, --python) installs into it.
if python3 -m venv "$venv" 2>/dev/null && "$venv/bin/python" -m pip --version >/dev/null 2>&1; then
  pip=("$venv/bin/python" -m pip)
  "${pip[@]}" install -q --upgrade pip
else
  rm -rf "$venv"
  python3 -m venv --without-pip "$venv"
  python3 -m pip --version >/dev/null 2>&1 || { echo "setup-stt: need python3-venv or pip for python3" >&2; exit 1; }
  pip=(python3 -m pip --python "$venv/bin/python")
fi
"${pip[@]}" install -q -r "$here/server/requirements-stt.txt"
"$venv/bin/python" -c "from faster_whisper import WhisperModel; WhisperModel('$model', device='cpu', compute_type='int8')"
echo "setup-stt: $venv ready (model $model); Vizier uses it with VIZIER_STT=local (the default)"
