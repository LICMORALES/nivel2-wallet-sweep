#!/usr/bin/env python3
"""
verify_qr_all.py — Verificacion TEMPLATE de los 2048 QR del video (1080p).

En vez de esperar que zxing lea el QR tenue (solo 134/2048), generamos el QR
ESPERADO de cada palabra (v3, EC=L, mask=2, payload
`https://seed-phrase.com/?source=qr&i=p`) y lo comparamos modulo a modulo con
el apilado temporal de ~60 frames del video. El BER (bit error rate) sobre los
modulos de DATOS dice:
    BER <= 6%   -> consistente con i=p   (canal cerrado para esa palabra)
    BER >= 14%  -> ¡QR DISTINTO!         (posible informacion oculta -> se vuelca)
    entre medias-> ambiguo (se lista)

USO EN VAST.AI:
    pip install qrcode numpy opencv-python-headless
    python3 verify_qr_all.py wordlist.mp4 --workers 64
    -> verify_report.json + qr_special/ (PNG de cualquier QR "distinto")

GEOMETRIA: cada itag de YouTube reencuadra (el a-priori x2.25 estaba ~34 px
fuera en 480p). Por eso el script AUTO-CALIBRA al arrancar: busca (x0, y0,
pitch) minimizando el BER sobre los modulos de FUNCION (finders, timing,
alignment, format), que son IDENTICOS para cualquier payload -> la
calibracion no asume nada sobre el contenido. La geometria queda en
verify_geometry.json y se reutiliza con --geom (o se recalibra con
--calibrate P usando otra palabra).

Reanudable con --resume. Rango parcial con --range 1000-1048.
"""
import argparse
import json
import multiprocessing as mp
import os
import sys
import time

import cv2
import numpy as np

try:
    import qrcode
    from qrcode.constants import ERROR_CORRECT_L
    HAVE_QR = True
except ImportError:
    HAVE_QR = False

NWORDS = 2048
FPS_HINT = 60.0
# Ventana temporal de la palabra p (medida): visible en [p-0.933, p+0.067]
T0_OFF, T1_OFF = -0.95, +0.06
# Recorte de interes en 1080p (region QR con margen), (y0,y1,x0,x1)
CROP = (560, 1080, 690, 1260)
# Geometria a priori (geom4 de 480p x2.25) en coords del recorte
G_X0, G_Y0, G_AX, G_BY = 134.15 - (690 - 720), 92.12 - (560 - 596), 12.4245, 12.4043

TMPL = "https://seed-phrase.com/?source=qr&i={i}"
VERSION, MASK = 3, 2


def expected_matrix(p):
    """Matriz 29x29 (bool) del QR esperado para la palabra p."""
    qr = qrcode.QRCode(version=VERSION, error_correction=ERROR_CORRECT_L,
                       mask_pattern=MASK, border=0)
    qr.add_data(TMPL.format(i=p))
    qr.make(fit=False)
    m = np.array(qr.get_matrix(), dtype=bool)
    assert m.shape == (29, 29), m.shape
    return m


# posiciones de FUNCION (independientes del payload): finders+separadores,
# timing, alignment, formato — se usan para auto-alinear el muestreo
def function_mask():
    n = 29
    fm = np.zeros((n, n), dtype=bool)
    def finder(r, c):
        fm[r:r + 7, c:c + 7] = True
        fm[r:r + 7, c + 7] = True      # separador
        fm[r + 7, c:c + 7] = True
        fm[r - 1, c - 1:c + 8] = True  # margen blanco superior/izq
        fm[r - 1:c + 8, c - 1] = True
    finder(0, 0)
    finder(0, n - 8)
    finder(n - 8, 0)
    fm[6, :] = True                    # timing horizontal
    fm[:, 6] = True                    # timing vertical
    fm[n - 9:n - 4, n - 9:n - 4] = True  # alignment 5x5 (centro 22,22)
    # format info (2 copias)
    fm[8, :] = True
    fm[:, 8] = True
    fm[n - 8, 8] = False
    fm[8, n - 8] = False
    return fm


FMASK = function_mask()


def stack_word(cap, p, fps, nframes):
    """Promedio de los frames de la ventana de la palabra p (recorte)."""
    f0 = max(0, int((p + T0_OFF) * fps))
    f1 = min(nframes, max(f0 + 2, int((p + T1_OFF) * fps)))
    if not cap.set(cv2.CAP_PROP_POS_FRAMES, f0):
        return None
    acc = None
    cnt = 0
    for _ in range(f1 - f0):
        ok, fr = cap.read()
        if not ok:
            break
        crop = fr[CROP[0]:CROP[1], CROP[2]:CROP[3]]
        if acc is None:
            acc = np.zeros(crop.shape, np.float32)
        acc += crop
        cnt += 1
    if cnt == 0:
        return None
    return cv2.cvtColor((acc / cnt).astype(np.uint8), cv2.COLOR_BGR2GRAY)


def highpass(img):
    bg = cv2.GaussianBlur(img, (0, 0), 25)
    return cv2.subtract(img, bg).astype(np.float32)


def sample_grid(hp, x0, y0, ax, by):
    """Muestrea el centro de cada modulo (media 3x3) -> 29x29 float (vectorizado)."""
    rows = np.arange(29) * by + y0
    cols = np.arange(29) * ax + x0
    rr = np.clip(np.round(rows).astype(int), 1, hp.shape[0] - 2)
    cc = np.clip(np.round(cols).astype(int), 1, hp.shape[1] - 2)
    acc = np.zeros((29, 29), np.float32)
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            acc += hp[rr + dr][:, cc + dc]
    return acc / 9.0


def decide(vals):
    """Binariza la muestrea con Otsu sobre los 841 valores."""
    v8 = np.clip(vals, 0, 255).astype(np.uint8)
    thr, _ = cv2.threshold(v8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return vals < thr, float(thr)


def compare(grid_bool, exp):
    fm = FMASK
    ber_f = float((grid_bool[fm] != exp[fm]).mean())
    ber_d = float((grid_bool[~fm] != exp[~fm]).mean())
    return ber_f, ber_d


# ---------------------------------------------------------------- calibracion
def func_template():
    """Plantilla de FUNCION: finders/timing/alignment/format del QR v3 EC=L mask=2.
    Identica para CUALQUIER payload -> la calibracion no asume contenido."""
    return expected_matrix(1)


def calibrate_geometry(hp, x0a, y0a, pita, verbose=True):
    """Busqueda global (x0,y0,pitch) minimizando BER de FUNCION.
    Grueso (paso 2 px) -> fino (1 px) -> subpixel (escala del pitch)."""
    ref = func_template()
    best = None
    for pitch in np.arange(pita - 0.15, pita + 0.16, 0.05):
        for x0 in range(int(x0a) - 48, int(x0a) + 49, 2):
            for y0 in range(int(y0a) - 48, int(y0a) + 49, 2):
                vals = sample_grid(hp, x0, y0, pitch, pitch)
                gb, _ = decide(vals)
                bf = float((gb[FMASK] != ref[FMASK]).mean())
                if best is None or bf < best[0]:
                    best = (bf, x0, y0, float(pitch))
    bf, x0, y0, pitch = best
    for it in range(3):  # refinamiento 1 px -> 0.33 px
        step = 1.0 / (it + 1)
        imp = best
        for dx in (-step, 0, step):
            for dy in (-step, 0, step):
                for dp in (-step, 0, step):
                    vals = sample_grid(hp, x0 + dx, y0 + dy, pitch + dp, pitch + dp)
                    gb, _ = decide(vals)
                    b2 = float((gb[FMASK] != ref[FMASK]).mean())
                    if b2 < imp[0]:
                        imp = (b2, x0 + dx, y0 + dy, pitch + dp)
        best = imp
        bf, x0, y0, pitch = best
    if verbose:
        print(f"  calibracion: ber_func={bf:.4f} x0={x0:.2f} y0={y0:.2f} pitch={pitch:.3f}")
    return dict(ber_func=round(bf, 4), x0=round(float(x0), 2), y0=round(float(y0), 2),
                pitch=round(float(pitch), 4))


def verify_word(cap, p, fps, nframes, dump_dir, exp_cache, geom):
    exp = exp_cache[p]
    stk = stack_word(cap, p, fps, nframes)
    if stk is None:
        return {"p": p, "verdict": "sin_frames"}
    hp = highpass(stk)
    gx, gy, gp = geom["x0"], geom["y0"], geom["pitch"]
    best = None
    for dx in range(-4, 5):
        for dy in range(-4, 5):
            vals = sample_grid(hp, gx + dx, gy + dy, gp, gp)
            gb, _ = decide(vals)
            bf, _ = compare(gb, exp)
            if best is None or bf < best[0]:
                best = (bf, dx, dy)
    bf, dx, dy = best
    sc_best = 1.0
    if bf > 0.08:  # reintento con escala fina
        for sc in (0.98, 0.985, 0.99, 1.01, 1.015, 1.02):
            vals = sample_grid(hp, gx + dx, gy + dy, gp * sc, gp * sc)
            gb, _ = decide(vals)
            b2, _ = compare(gb, exp)
            if b2 < bf:
                bf, sc_best = b2, sc
    vals = sample_grid(hp, gx + dx, gy + dy, gp * sc_best, gp * sc_best)
    gb, thr = decide(vals)
    ber_f, ber_d = compare(gb, exp)
    verdict = ("match" if ber_d <= 0.05 else
               "MISMATCH" if ber_d >= 0.10 else "ambiguo")
    rec = {"p": p, "ber_func": round(bf, 4), "ber_data": round(ber_d, 4),
           "verdict": verdict, "dx": dx, "dy": dy}
    if verdict in ("MISMATCH", "ambiguo"):
        os.makedirs(dump_dir, exist_ok=True)
        tag = "special" if verdict == "MISMATCH" else "ambig"
        png = os.path.join(dump_dir, f"{tag}_p{p:04d}_ber{ber_d:.2f}.png")
        big = cv2.resize(stk, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        cv2.imwrite(png, big)
        rec["png"] = png
        try:  # segunda opinion: zxing sobre el apilado amplificado
            import zxingcpp
            amp = np.clip(hp * 6 + 128, 0, 255).astype(np.uint8)
            for r in zxingcpp.read_barcodes(amp):
                rec["zxing_raw"] = r.text
        except Exception:
            pass
    return rec


def worker(job):
    (video, fps, nframes, words, dump_dir, done, redo, geom) = job
    cap = cv2.VideoCapture(video)
    exp_cache = {p: expected_matrix(p) for p in words}
    out = []
    for p in words:
        if p in done and not redo:
            continue
        try:
            out.append(verify_word(cap, p, fps, nframes, dump_dir, exp_cache, geom))
        except Exception as e:
            out.append({"p": p, "verdict": "error", "err": str(e)[:120]})
    cap.release()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--out", default="verify_report.json")
    ap.add_argument("--workers", type=int, default=min(64, os.cpu_count() or 1))
    ap.add_argument("--chunk", type=int, default=16)
    ap.add_argument("--range", action="append", default=[])
    ap.add_argument("--dump-dir", default="qr_special")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--redo", action="store_true")
    ap.add_argument("--fps", type=float, default=FPS_HINT)
    ap.add_argument("--geom", default="verify_geometry.json",
                    help="geometria calibrada (se crea si no existe)")
    ap.add_argument("--calibrate", type=int, default=100,
                    help="palabra usada para calibrar si no hay geometria")
    args = ap.parse_args()

    if not HAVE_QR:
        print("FALTA qrcode:  pip install qrcode")
        sys.exit(1)

    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        print("no pude abrir", args.video)
        sys.exit(1)
    fps = cap.get(cv2.CAP_PROP_FPS) or args.fps
    nframes = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    print(f"video {W}x{H} @ {fps:.2f} fps frames={nframes} | workers={args.workers}")
    if W not in (1920, 1080) and H != 1080:
        print("AVISO: geometria calibrada para 1080p; revisa CROP/geom")

    # --- geometria: cargar o calibrar (una sola vez, serial) ---
    geom = None
    if os.path.exists(args.geom):
        try:
            geom = json.load(open(args.geom))
            print(f"geometria cargada: {geom}")
        except Exception:
            geom = None
    if geom is None:
        print(f"calibrando geometria con palabra p={args.calibrate} ...")
        cap = cv2.VideoCapture(args.video)
        stk = stack_word(cap, args.calibrate, fps, nframes)
        cap.release()
        if stk is None:
            print("calibracion sin frames; revisa CROP/fps")
            sys.exit(1)
        geom = calibrate_geometry(highpass(stk), G_X0, G_Y0, G_AX)
        json.dump(geom, open(args.geom, "w"))
        print("geometria guardada:", args.geom)
    if geom["ber_func"] > 0.10:
        print("AVISO: ber_func de calibracion alto (>0.10); la geometria puede "
              "estar mal -> prueba --calibrate con otra palabra o revisa CROP")

    todo = []
    for spec in args.range:
        a, b = spec.split("-")
        todo.extend(range(int(a), int(b) + 1))
    todo = todo or list(range(1, NWORDS + 1))

    done = {}
    if args.resume and os.path.exists(args.out):
        try:
            prev = json.load(open(args.out))
            done = {r["p"]: r for r in prev.get("records", [])}
            print(f"resume: {len(done)} listos")
        except Exception:
            pass

    pending = [p for p in todo if p not in done or args.redo]
    print(f"palabras a verificar: {len(pending)}")
    if not pending:
        summarize(done, args.out)
        return

    jobs = []
    for i in range(0, len(pending), args.chunk):
        blk = pending[i:i + args.chunk]
        jobs.append((args.video, fps, nframes, blk, args.dump_dir,
                     set(done.keys()), args.redo, geom))
    t0 = time.time()
    pool = mp.Pool(args.workers)
    ndone = 0
    for res in pool.imap_unordered(worker, jobs, 1):
        for r in res:
            done[r["p"]] = r
            ndone += 1
        if ndone % 128 < len(res):
            print(f"  {ndone}/{len(pending)} | {time.time()-t0:.0f}s", flush=True)
    pool.close()
    pool.join()
    summarize(done, args.out)


def summarize(done, out_path):
    rs = [r for r in done.values() if r.get("verdict") in
          ("match", "MISMATCH", "ambiguo")]
    n_match = sum(1 for r in rs if r["verdict"] == "match")
    n_mis = sum(1 for r in rs if r["verdict"] == "MISMATCH")
    n_amb = sum(1 for r in rs if r["verdict"] == "ambiguo")
    bers = sorted(r["ber_data"] for r in rs if "ber_data" in r)
    print("-" * 60)
    if bers:
        import statistics as st
        print(f"BER datos: mediana={st.median(bers):.3f} "
              f"p90={bers[int(0.9 * len(bers))]:.3f} max={bers[-1]:.3f}")
    print(f"match={n_match}  MISMATCH={n_mis}  ambiguo={n_amb}  "
          f"(total {len(rs)})")
    if n_mis:
        print("*** QRs DISTINTOS (posible info oculta):")
        for r in sorted(rs, key=lambda x: x["p"]):
            if r["verdict"] == "MISMATCH":
                print(f"  p={r['p']} ber_data={r['ber_data']} "
                      f"zxing={r.get('zxing_raw')!r} png={r.get('png')}")
    if n_amb:
        amb = [r for r in sorted(rs, key=lambda x: x["p"])
               if r["verdict"] == "ambiguo"]
        print(f"ambiguos ({len(amb)}; revisar pngs / relanzar --resume):")
        for r in amb[:25]:
            print(f"  p={r['p']} ber_data={r['ber_data']} "
                  f"zxing={r.get('zxing_raw')!r} png={r.get('png')}")
        if len(amb) > 25:
            print(f"  ... y {len(amb) - 25} mas")
    json.dump({"records": list(done.values())}, open(out_path, "w"))
    print("guardado:", out_path)


if __name__ == "__main__":
    main()
