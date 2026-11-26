#!/bin/sh
# Brand images for the page, cut from the project logo (web/S.A.V.I.O.R. Strategic Rescue Logo.png,
# 2172x724, white/silver/red on near-black). The logo is treated as light on black: alpha = the
# pixel's brightness (above the background), colour un-premultiplied, so the transparent cut-outs
# look the same as the original on any dark surface. Needs ffmpeg and cwebp.
#   public/brand/logo.webp     the full logo with its tagline (intro and closing cards)
#   public/brand/mark.webp     the emblem (top bar on phones, next to the letters elsewhere)
#   public/brand/letters.webp  "S.A.V.I.O.R" (top bar, loader)
#   src/app/icon.png           favicon
set -e
cd "$(dirname "$0")/.."
SRC="S.A.V.I.O.R. Strategic Rescue Logo.png"
OUT=public/brand
TMP=$(mktemp -d)
mkdir -p "$OUT"
M='max(max(r(X,Y),g(X,Y)),b(X,Y))'
A="format=rgba,geq=r='clip(r(X,Y)*255/max($M,1),0,255)':g='clip(g(X,Y)*255/max($M,1),0,255)':b='clip(b(X,Y)*255/max($M,1),0,255)':a='clip(($M-12)*255/228,0,255)'"
ffmpeg -loglevel error -y -i "$SRC" -vf "crop=1720:344:234:195,$A,scale=1120:-1:flags=lanczos" "$TMP/logo.png"
ffmpeg -loglevel error -y -i "$SRC" -vf "crop=450:450:244:142,$A,scale=192:192:flags=lanczos" "$TMP/mark.png"
ffmpeg -loglevel error -y -i "$SRC" -vf "crop=1206:118:735:242,$A,scale=640:-1:flags=lanczos" "$TMP/letters.png"
ffmpeg -loglevel error -y -i "$SRC" -vf "crop=450:450:244:142,$A,scale=64:64:flags=lanczos" src/app/icon.png
for f in logo mark letters; do cwebp -quiet -q 92 -alpha_q 100 "$TMP/$f.png" -o "$OUT/$f.webp"; done
rm -r "$TMP"
echo "brand images -> $OUT, src/app/icon.png"
