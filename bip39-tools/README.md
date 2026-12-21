# bip39-tools

Herramientas para el video "BIP-39 English Wordlist" (YouTube: `paehCmD14dI`,
UNLISTED) del puzzle de seed-phrase.com: descarga en la mejor resolución
disponible y verificación/decodificación del overlay QR que aparece cada
segundo (1 palabra por segundo, 2048 s).

## Estado del canal QR (lo que ya sabemos)

- El QR es **autorreferencial**: el payload de cada segundo p es
  `https://seed-phrase.com/?source=qr&i=p` (verificado en las 134 lecturas
  zxing a 1080p y en 513 verificaciones por plantilla a 480p).
- A 480p el transcode destruye el overlay en ~40% de los segundos (contraste
  ~1 nivel de gris): **513 match**, ~330 correlación total (invisibles), resto
  ambiguo. El cierre completo requiere el **1080p** (pitch ~12.4 px/módulo).
- Si en alguna palabra el QR NO coincide con `i=p`, ahí hay información
  oculta del puzzle (PNG en `qr_special/`).

## Uso en Vast.ai o cualquier Linux con el video 1080p

```bash
D=https://raw.githubusercontent.com/LICMORALES/nivel2-wallet-sweep/main/bip39-tools
for f in verify_qr_all.py vastai_decode_qr.py get_video.sh requirements.txt; do
  curl -fsSLO "$D/$f"
done
pip install -r requirements.txt

# 1) descarga 1080p si no la tienes (si da bot-check, usa --cookies cookies.txt):
bash get_video.sh wordlist.mp4

# 2) CIERRE DEL CANAL QR (verificacion por plantilla, auto-calibrada):
python3 verify_qr_all.py wordlist.mp4 --workers 64
#    -> verify_report.json + verify_geometry.json + qr_special/
#    match = consistente con i=p | MISMATCH = ¡QR distinto, posible pista!
#    Reanudable: --resume. Rango parcial: --range 1000-1048.

# 3) fallback: decodificador zxing con apilado temporal (para ambiguous):
python3 vastai_decode_qr.py wordlist.mp4 --workers 64
```

## Las dos herramientas

- `verify_qr_all.py` (v2) — **cierre por plantilla**: genera el QR esperado de
  cada palabra (v3, EC=L, mask=2, payload `i=p`), apila ~60 frames de la
  ventana [p−0.95, p+0.06] y compara módulo a módulo por BER de DATOS:
  match ≤5% · MISMATCH ≥10% · ambiguo (vuelca PNG + intento zxing).
  **Auto-calibra la geometría al arrancar** (x0, y0, pitch) minimizando el BER
  de los módulos de FUNCIÓN (finders/timing/alignment/format), que son
  idénticos para cualquier payload: la calibración no asume nada del
  contenido y aguanta el reencuadre de cada itag de YouTube (~34 px en 480p).
  La geometría queda en `verify_geometry.json` (reutilizable con `--geom`,
  recalibrable con `--calibrate P`).
- `vastai_decode_qr.py` (v3) — decodificador zxing con crop + stretch +
  apilado temporal; genera `wordmap.json` con el payload crudo de cada
  segundo. Útil como segunda opinión sobre los `ambiguo`.
- `get_video.sh` — descarga el video vía yt-dlp probando 1080p web, 1080p
  android, 720p y la mejor disponible; escribe `wordlist.mp4`.

## Qué devolver

1. `verify_report.json` (~300 KB) y `verify_geometry.json` — con ellos se
   cierra el canal QR 2048/2048 o se localizan los QR "distintos".
2. Si hay MISMATCH: los PNG de `qr_special/` (primeros ~20).
3. Del watch page de YouTube (F12, consola):
   `copy(ytInitialPlayerResponse.videoDetails.shortDescription)` y los
   comentarios tras hacer scroll.
