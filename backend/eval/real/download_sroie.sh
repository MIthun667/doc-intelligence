#!/usr/bin/env bash
# Download SROIE receipt photos and their answer files (public dataset, GitHub zzzDavid/ICDAR-2019-SROIE).
# Usage: bash eval/real/download_sroie.sh [first] [last]   (defaults 0 107)
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p files sroie_keys
GH=https://raw.githubusercontent.com/zzzDavid/ICDAR-2019-SROIE/master/data
for n in $(seq "${1:-0}" "${2:-107}"); do
  i=$(printf "%03d" "$n")
  curl -sSfL -o "files/receipt_$i.jpg" "$GH/img/$i.jpg"
  curl -sSfL -o "sroie_keys/receipt_$i.json" "$GH/key/$i.json"
done
echo "done: $(ls files/receipt_*.jpg | wc -l) receipts"
