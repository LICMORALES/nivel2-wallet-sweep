#!/usr/bin/env python3
# test_h2b.py — variantes residuales sobre el motor de test_h2 (K2 = KNOWN15) — 2026-12-22
#
# Contexto: test_h2 --include-v1 terminó con hits=0 (checked=1,744,364,160, 391s).
# Queda EXCLUIDO: slots K2 exactos + texto truth+october + 6 extras del pool v1∪v2
# (22 palabras) en TODAS las colocaciones angulares. test_h2b barre las familias
# residuales baratas antes de invertir en evidencia nueva (QR/vídeo):
#
#   stage 1  shift±1    UN slot K2 se mueve ±1     (sick 1599 NUNCA se mueve: AES-GCM ×2)
#   stage 2  shift±2    UN slot K2 se mueve ±2
#   stage 5  drop_oct   texto=[1871]               (october era la PASSWORD AES: que sea
#                                                  palabra de la frase es una suposición)
#   stage 6  drop_truth texto=[1225]
#   stage 7  drop_both  texto=[]                   (n_extra=8; coste por conjunto mínimo)
#   stage 3  replace1   UN slot K2 sale de slots y entra al pool (n_extra=7)
#   stage 4  once3text  texto=[1871,1225,1237]     (n_extra=5; coste por conjunto ×20)
#
# Orden de "all" = 1,2,5,6,7,3,4 (primero lo barato). Pool = el MISMO 22 de la corrida
# H2 (5 limpios v2 + 17 no-K de v1) para que los resultados sean comparables.
# Reutiliza el motor de test_h2 (checksum BIP39 + derivación BIP84) vía import.
#
# Uso:
#   python3 test_h2b.py --stage all --dry                    # tamaños por stage/patrón
#   nohup python3 test_h2b.py --stage 1,2,5,6,7 --workers 64 > h2b_run.out 2>&1 &
#   nohup python3 test_h2b.py --stage 3,4 --workers 64 > h2b34.out 2>&1 &
#
# Hits → h2b_hits.txt (línea: [tag] frase  addr). Exit 2 si hubo hits, 0 si limpio.

import argparse
import itertools
import multiprocessing as mp
import sys
import time

import test_h2 as T

SICK = 1599
TEXT_BASE = (1871, 1225)
ONCE = 1237
K2 = tuple(T.K2_LIST)
POOL = sorted((set(int(x) for x in T.RAYS_V2_DEFAULT.split(",")) | set(T.V1_POOL))
              - set(K2) - set(TEXT_BASE))


def feasible_jobs(K, text, pool, n_extra, tag, want):
    """Conjuntos factibles: X = 29045 − base − Σextras ∈ [1,2048] y sin colisiones."""
    base = sum(K) + sum(text)
    Kt, text_t = tuple(K), tuple(text)
    jobs = []
    for ex in itertools.combinations(pool, n_extra):
        xval = T.SUM_TOTAL - base - sum(ex)
        if 1 <= xval <= 2048 and xval not in Kt and xval not in ex and xval not in text_t:
            jobs.append((Kt, text_t, ex, xval, tag, want))
    return jobs


def build_stage(stage, slots, want):
    """Devuelve (nombre, jobs). jobs = [(K, text, extras, xval, tag, want), ...]"""
    if stage in ("1", "2"):
        d = 1 if stage == "1" else 2
        pats = [(i, dd) for i in K2 if i != SICK for dd in (-d, d)]
        if slots:
            pats = [(i, dd) for (i, dd) in pats if i in slots]
        jobs = []
        for i, dd in pats:
            Kp = tuple(sorted(k + dd if k == i else k for k in K2))
            jobs += feasible_jobs(Kp, TEXT_BASE, POOL, 6, "s%d%+d" % (i, dd), want)
        return "shift±%d (un slot K2, sick fijo)" % d, jobs
    if stage == "3":
        pats = [i for i in K2 if i != SICK and (not slots or i in slots)]
        jobs = []
        for i in pats:
            Kp = tuple(k for k in K2 if k != i)
            jobs += feasible_jobs(Kp, TEXT_BASE, sorted(POOL + [i]), 7,
                                  "rep%d" % i, want)
        return "replace1 (un slot K2 -> pool, n_extra=7)", jobs
    if stage == "4":
        return "once3text (texto+once 1237, n_extra=5)", \
               feasible_jobs(K2, TEXT_BASE + (ONCE,), POOL, 5, "once", want)
    if stage == "5":
        return "drop_oct (texto=[truth], n_extra=7)", \
               feasible_jobs(K2, (TEXT_BASE[0],), POOL, 7, "nooct", want)
    if stage == "6":
        return "drop_truth (texto=[october], n_extra=7)", \
               feasible_jobs(K2, (TEXT_BASE[1],), POOL, 7, "notru", want)
    if stage == "7":
        return "drop_both (texto=[], n_extra=8)", \
               feasible_jobs(K2, (), POOL, 8, "noboth", want)
    raise SystemExit("stage inválida: %s (usa 1..7 o all)" % stage)


def worker(job):
    K, text, ex, xval, tag, want = job
    try:
        c, s, h = T.scan_set(K, text, ex, xval, want)
        return (c, s, h, tag)
    except Exception as e:
        sys.stderr.write("worker error %s %r: %s\n" % (tag, ex, e))
        return (0, 0, [], tag)


def run_stage(st, jobs, workers, n_derive_label):
    t0 = time.time()
    checked = surv = hits = 0
    n = len(jobs)
    ctx = mp.get_context("fork")
    with ctx.Pool(workers) as wp:
        for i, (c, s, h, tag) in enumerate(wp.imap_unordered(worker, jobs, chunksize=4)):
            checked += c
            surv += s
            for idx, addr in h:
                hits += 1
                frase = " ".join(T.WL[k - 1] for k in idx)
                print("\n*** HIT *** [%s] (%s)\n    %s\n    addr=%s" %
                      (tag, n_derive_label, frase, addr), flush=True)
                with open("h2b_hits.txt", "a") as f:
                    f.write("[%s] %s  %s\n" % (tag, frase, addr))
            if (i + 1) % 100 == 0 or i + 1 == n:
                el = time.time() - t0
                rate = (i + 1) / el if el > 0 else 0.0
                eta = (n - i - 1) / rate if rate > 0 else 0.0
                print("  [s%s %6d/%d] checked=%d survivors=%d %.0fs ETA %.1fmin" %
                      (st, i + 1, n, checked, surv, el, eta / 60.0), flush=True)
    print("== FIN stage %s == conjuntos=%d checked=%d survivors=%d hits=%d (%.0fs)" %
          (st, n, checked, surv, hits, time.time() - t0), flush=True)
    return checked, surv, hits


def main():
    ap = argparse.ArgumentParser(description="test_h2b — variantes residuales de K2")
    ap.add_argument("--stage", default="all",
                    help="1..7, lista separada por comas (ej 1,2,5) o all")
    ap.add_argument("--slots", default="", help="restringe slots K2 movibles (CSV)")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--max-sets", type=int, default=0, help="0 = sin límite")
    ap.add_argument("--no-derive", action="store_true", help="solo checksum (humo)")
    ap.add_argument("--dry", action="store_true", help="sólo tamaños por patrón")
    args = ap.parse_args()

    slots = set(int(x) for x in args.slots.split(",") if x.strip())
    if args.stage == "all":
        stages = ["1", "2", "5", "6", "7", "3", "4"]
    else:
        stages = [s.strip() for s in args.stage.split(",") if s.strip()]

    want = not args.no_derive
    t00 = time.time()
    g_c = g_s = g_h = 0
    print("TARGET  :", T.TARGET)
    print("pool    : %d palabras (v1∪v2, idéntico a la corrida H2)" % len(POOL))
    print("modo    : deriv=%s workers=%d stages=%s" %
          ("ON" if want else "OFF", args.workers, ",".join(stages)))
    sys.stdout.flush()

    for st in stages:
        name, jobs = build_stage(st, slots, want)
        if args.max_sets > 0:
            jobs = jobs[:args.max_sets]
        print("\n== STAGE %s == %s  conjuntos=%d" % (st, name, len(jobs)), flush=True)
        if args.dry:
            per = {}
            for j in jobs:
                per[j[4]] = per.get(j[4], 0) + 1
            for tag in sorted(per):
                print("    %-8s %7d" % (tag, per[tag]), flush=True)
            continue
        if not jobs:
            print("  (0 conjuntos factibles — stage vacía)", flush=True)
            continue
        c, s, h = run_stage(st, jobs, args.workers, name)
        g_c += c
        g_s += s
        g_h += h

    print("\n== TODO FIN == stages=%s checked=%d survivors=%d hits=%d (%.0fs)" %
          (",".join(stages), g_c, g_s, g_h, time.time() - t00))
    return 2 if g_h else 0


if __name__ == "__main__":
    sys.exit(main())
