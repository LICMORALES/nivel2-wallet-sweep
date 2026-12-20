#!/usr/bin/env python3
"""
vastai_decode_qr.py (v2) - decodifica los QR de las 2048 palabras del video
"BIP-39 English Wordlist" (paehCmD14dI) para el puzzle de seed-phrase.com.

USO EN TU INSTANCIA VAST.AI:
  pip install yt-dlp zxing-cpp opencv-python-headless numpy
  bash get_video.sh wordlist.mp4        # descarga 1080p con fallbacks
  python3 vastai_decode_qr.py wordlist.mp4
  -> wordmap.json (texto, ~80 KB) : DEVUELVELO en el chat

Mejoras v2:
  * 3 intentos de tiempo por palabra (p-0.60 / p-0.50 / p-0.40)
  * apilado temporal (promedio de ~15 frames de la ventana estatica) si falla
  * acepta CUALQUIER payload QR (para palabras 1000-2048 el contenido NO es i=p)
  * fallback cv2.QRCodeDetector y ultimo recurso: frame completo
  * reanudable (--resume), con estadisticas separadas 1-999 / 1000-2048
  * guarda PNG de los fallos (--dump-dir) para analisis posterior

Notas del canal QR (medidas a 480p, validadas en la investigacion):
  * QR version 3 (29x29), esquina inferior-central del frame
  * la palabra p es visible en [p-0.933, p+0.067] s (estatica ~27 frames)
  * payload tipico: https://seed-phrase.com/?source=qr&i=N
"""
import argparse
import json
import os
import re
import sys

import numpy as np
import cv2

try:
    import zxingcpp
except ImportError:
    zxingcpp = None

NWORDS = 2048
# Region QR medida a 480p (854x480): QR x[350,510] y[299,473]; crop con margen
QR_X0, QR_Y0 = 320 / 854.0, 265 / 480.0
QR_X1, QR_Y1 = 545 / 854.0, 480 / 480.0


def seek_read(cap, t_sec):
    """Posiciona el video en t_sec (segundos) y devuelve el frame o None."""
    cap.set(cv2.CAP_PROP_POS_MSEC, t_sec * 1000.0)
    ok, frame = cap.read()
    return frame if ok else None


def prep_variants(crop):
    """Variantes de pre-procesado del crop para intentar decodificar."""
    g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    h, w = g.shape
    # llevar el lado mayor a ~900 px (QR v3 => ~30 px por modulo)
    scale = float(np.clip(900.0 / max(h, w), 1.0, 5.0))
    big = cv2.resize(g, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    lo, hi = np.percentile(g, [2, 60])
    st8 = np.clip((g.astype(np.float32) - lo) * 255.0 / (hi - lo + 1e-9), 0, 255).astype(np.uint8)
    stbig = cv2.resize(st8, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    return [big, stbig]


def zxing_try(img):
    if zxingcpp is None:
        return []
    try:
        return zxingcpp.read_barcodes(img)
    except Exception:
        return []


def decode_candidates(imgs):
    """Devuelve (texto, fuerte) del mejor QR encontrado en las imagenes dadas."""
    weak = None
    for img in imgs:
        for r in zxing_try(img):
            t = (r.text or "").strip()
            if not t:
                continue
            if "seed-phrase" in t or "source=qr" in t:
                return t, True
            if weak is None:
                weak = t
        # fallback opencv sobre la primera variante
        if weak is None and len(imgs):
            try:
                det = cv2.QRCodeDetector()
                t, _, _ = det.detectAndDecode(imgs[0])
                t = (t or "").strip()
                if t:
                    weak = t if weak is None else weak
            except Exception:
                pass
    return (weak, False) if weak else (None, False)


def parse_index(text):
    if not text:
        return None
    m = re.search(r"[?&]i=(\d{1,4})", text) or re.search(r"i=(\d{1,4})", text)
    if not m:
        return None
    v = int(m.group(1))
    return v if 1 <= v <= 9999 else None


def stack_average(cap, p, fps, step_div=2):
    """Promedia los frames de la ventana estatica de la palabra p."""
    t0 = p - 0.90
    n = max(2, int(0.93 * fps))
    step = max(1, fps // step_div)
    if not cap.set(cv2.CAP_PROP_POS_MSEC, t0 * 1000.0):
        return None
    acc = None
    cnt = 0
    i = 0
    while i < n:
        ok, frame = cap.read()
        if not ok:
            break
        if i % step == 0:
            g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32)
            acc = g if acc is None else acc + g
            cnt += 1
        i += 1
    if not cnt:
        return None
    return (acc / cnt).astype(np.uint8)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--out", default="wordmap.json")
    ap.add_argument("--range", action="append", default=[],
                    help="solo estas palabras: a-b (repetible), p.ej. --range 1000-1048")
    ap.add_argument("--stack-limit", type=int, default=1200,
                    help="maximo de palabras con apilado temporal (default 1200)")
    ap.add_argument("--full-frame-limit", type=int, default=300,
                    help="maximo de palabras con intento de frame completo (default 300)")
    ap.add_argument("--dump-dir", default="fail_png",
                    help="carpeta para PNG de fallos (default fail_png)")
    ap.add_argument("--dump-limit", type=int, default=400)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--redo", action="store_true")
    args = ap.parse_args()

    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        print("ERROR: no pude abrir", args.video)
        sys.exit(1)
    W = cap.get(cv2.CAP_PROP_FRAME_WIDTH)
    H = cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    print(f"video: {W:.0f}x{H:.0f} @ {fps:.2f} fps | zxing={'si' if zxingcpp else 'NO (pip install zxing-cpp)'}")

    x0, y0 = int(QR_X0 * W), int(QR_Y0 * H)
    x1, y1 = int(QR_X1 * W), int(QR_Y1 * H)

    wordmap = {}
    if args.resume and os.path.exists(args.out):
        wordmap = json.load(open(args.out))
        print(f"resume: {len(wordmap)} entradas cargadas")

    if args.range:
        todo = []
        for spec in args.range:
            a, b = spec.split("-")
            todo.extend(range(int(a), int(b) + 1))
    else:
        todo = range(1, NWORDS + 1)

    os.makedirs(args.dump_dir, exist_ok=True)
    dumped = 0
    stacked = 0
    fullframed = 0

    for p in todo:
        key = str(p)
        prev = wordmap.get(key)
        if prev and not args.redo and (prev.get("i") is not None or prev.get("done")):
            continue

        text = None
        frame0 = None
        for dt in (-0.60, -0.50, -0.40):
            frame = seek_read(cap, p + dt)
            if frame is None:
                continue
            if frame0 is None:
                frame0 = frame
            imgs = prep_variants(frame[y0:y1, x0:x1])
            text, strong = decode_candidates(imgs)
            if text:
                break

        if text is None and stacked < args.stack_limit:
            stacked += 1
            avg = stack_average(cap, p, fps)
            if avg is not None:
                imgs = prep_variants(cv2.cvtColor(avg, cv2.COLOR_GRAY2BGR))
                text, _ = decode_candidates(imgs)
                if text is None and dumped < args.dump_limit and frame0 is not None:
                    cv2.imwrite(os.path.join(args.dump_dir, f"fail_p{p:04d}_stack.png"), avg)
                    dumped += 1

        if text is None and fullframed < args.full_frame_limit:
            fullframed += 1
            if frame0 is not None:
                text, _ = decode_candidates([frame0])

        idx = parse_index(text)
        wordmap[key] = {"i": idx, "raw": text, "done": True}

        if p % 100 == 0:
            ndec = sum(1 for v in wordmap.values() if v.get("i") is not None)
            print(f"  palabra {p}/2048  decodificadas={ndec}", flush=True)
        if p % 500 == 0:
            json.dump(wordmap, open(args.out, "w"))

    json.dump(wordmap, open(args.out, "w"))

    # estadisticas
    lo1 = [k for k in wordmap if int(k) <= 999]
    hi1 = [k for k in wordmap if int(k) >= 1000]
    d1 = sum(1 for k in lo1 if wordmap[k].get("i") is not None)
    m1 = sum(1 for k in lo1 if wordmap[k].get("i") == int(k))
    d2 = sum(1 for k in hi1 if wordmap[k].get("i") is not None)
    m2 = sum(1 for k in hi1 if wordmap[k].get("i") == int(k))
    mm2 = sum(1 for k in hi1 if wordmap[k].get("i") is not None and wordmap[k]["i"] != int(k))
    print("-" * 60)
    print(f"1-999   : decodificadas={d1}/{len(lo1)}  i==posicion: {m1}")
    print(f"1000-2048: decodificadas={d2}/{len(hi1)}  i==posicion: {m2}  i!=posicion: {mm2}")
    print(f"apilados={stacked}  frame-completo={fullframed}  png_fallos={dumped}")
    ex = [(k, wordmap[k]["raw"]) for k in hi1 if wordmap[k].get("i") is not None and wordmap[k]["i"] != int(k)]
    for k, raw in ex[:20]:
        print(f"  p={k} raw={raw!r}")
    print("resultado en", args.out)


if __name__ == "__main__":
    main()
