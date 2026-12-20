#!/usr/bin/env bash
# Descarga el video "BIP-39 English Wordlist" (paehCmD14dI) en la mejor
# resolucion posible, con cadena de fallbacks. Ejecutar en la instancia Vast.ai:
#   pip install yt-dlp && bash get_video.sh wordlist.mp4
set -u
URL="https://youtu.be/paehCmD14dI"
OUT="${1:-wordlist.mp4}"

try() {
  echo "== $1 =="
  shift
  yt-dlp "$@" -o "$OUT" "$URL" && [ -s "$OUT" ] && { echo "OK: $OUT"; exit 0; }
  rm -f "$OUT" 2>/dev/null
  return 1
}

try "intento 1: 1080p web" \
  -f "bv*[height>=1080]+ba/b[height>=1080]" --merge-output-format mp4

try "intento 2: 1080p client android" \
  --extractor-args "youtube:player_client=android" \
  -f "bv*[height>=1080]+ba/b[height>=1080]" --merge-output-format mp4

try "intento 3: 720p android (suficiente: pitch ~8 px/modulo)" \
  --extractor-args "youtube:player_client=android" \
  -f "bv*[height>=720]+ba/b[height>=720]" --merge-output-format mp4

try "intento 4: la mejor disponible" \
  -f "bv*+ba/b" --merge-output-format mp4

echo "FALLO la descarga automatica."
echo "Plan B: descarga el video en tu PC (1080p/720p) y subelo a la instancia:"
echo "  scp -P 61786 wordlist.mp4 root@153.226.102.43:~/"
exit 1
