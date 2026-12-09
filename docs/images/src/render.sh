#!/usr/bin/env bash
# Renders README hero banners: render.sh <art> <id> <title> <tagline> [main]  -> ../banner-<art>.jpg
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
art="$1"; id="$2"; title="$3"; tagline="$4"; main="${5:-}"
enc() { python3 -c 'import sys,urllib.parse;print(urllib.parse.quote(sys.argv[1]))' "$1"; }
url="file://$here/hero.html?art=$(enc "$art")&id=$(enc "$id")&title=$(enc "$title")&tagline=$(enc "$tagline")&main=$main"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
google-chrome --headless=new --disable-gpu --hide-scrollbars --allow-file-access-from-files \
  --virtual-time-budget=3000 --window-size=1584,672 --screenshot="$tmp/h.png" "$url" 2>/dev/null
python3 -c 'import sys;from PIL import Image;Image.open(sys.argv[1]).convert("RGB").save(sys.argv[2],quality=88,optimize=True,progressive=True)' "$tmp/h.png" "$here/../banner-$art.jpg"
echo "rendered $here/../banner-$art.jpg"
