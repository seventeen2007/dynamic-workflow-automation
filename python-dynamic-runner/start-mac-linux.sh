#!/usr/bin/env bash
set -u
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3.10 atau lebih baru belum terpasang."
  exit 1
fi
exec python3 launcher.py "$@"
