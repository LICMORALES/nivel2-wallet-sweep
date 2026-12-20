# bip39-tools

Herramientas para el video "BIP-39 English Wordlist" (YouTube: `paehCmD14dI`)
del puzzle de seed-phrase.com: descarga en la mejor resolución disponible y
decodificación del overlay QR que aparece cada segundo.

## Uso (instancia Vast.ai o cualquier Linux)

```bash
pip install yt-dlp zxing-cpp opencv-python-headless numpy
bash get_video.sh wordlist.mp4
python3 vastai_decode_qr.py wordlist.mp4
```

- `get_video.sh` — descarga el video vía yt-dlp probando 1080p web, 1080p
  android, 720p y la mejor disponible; escribe `wordlist.mp4`.
- `vastai_decode_qr.py` — decodifica el QR de cada segundo (1..2048) y genera
  `wordmap.json` con entradas `{"i": índice, "raw": payload, "done": true}`.
  Opciones: `--range 1000-2048` (solo esa parte), `--resume` (reanudar),
  `--redo`, `--dump-dir fail_png` (PNG de fallos), `--stack-limit`,
  `--full-frame-limit`.

El QR es una versión 3 (29x29) situada en la esquina inferior-central del
frame y es estático durante ~[p-0.93, p+0.07] s por palabra. Si zxing falla,
el script promedia los frames de esa ventana (apilado temporal) antes de
rendirse, y guarda PNG de los fallos para análisis posterior.
