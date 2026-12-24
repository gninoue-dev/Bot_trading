#!/bin/sh
# Sous Linux : installe ce qu'il faut la première fois, puis ouvre l'interface.
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/goldbot ]; then
  python3 -m venv .venv || { echo "Installe d'abord : sudo apt install python3-venv"; exit 1; }
  .venv/bin/python -m pip install -q -e . || exit 1
fi
exec .venv/bin/goldbot agent interface "$@"
