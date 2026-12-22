#!/usr/bin/env python3
# test_h2.py — variante "slots aritméticos exactos" (K2) de la hipótesis H1 — 2026-12-22
#
# Hipótesis H1 (estructura): la frase de 24 palabras sigue el ORDEN ANGULAR de los
# rayos del favicon (hue = (i-1)*360/2047, es decir orden por slot), con un punto de
# inicio arbitrario y ambas direcciones; las palabras de texto conocido y X (palabra
# que completa la suma 29045) se colocan en las posiciones libres.
#
# Diferencias clave con test_h1.py:
#   * known15 por defecto = K2, los slots ARITMÉTICOS EXACTOS (Σ=15610):
#       27,150,342,424,532,741,874,1159,1249,1366,1409,1599,1799,1926,2013
#       (addict..wine; sick #1599 bloqueado por la doble confirmación AES-GCM)
#   * pool de extras por defecto = los 5 rayos limpios no-KNOWN15 de la tabla v2:
#       466 demand, 613 erode, 640 exit, 699 firm, 1685 spoon
#   * sick NO va en el texto por defecto (ya está en K2); si lo pasas, se deduplica
#     con aviso (una palabra no puede ocupar dos huecos).
#   * Tabla de FACTIBILIDAD ARITMÉTICA antes de buscar: si el pool no puede alcanzar
#     la ventana de Σextras que hace X ∈ [1,2048], lo dice y aborta (ahorra horas).
#   * Derivación: usa bip_utils si está instalado; si no, implementación interna
#     pura (PBKDF2 + BIP32 + secp256k1 + bech32), validada contra el vector BIP84.
#
# Uso:
#   python3 test_h2.py --selftest                 # tests deterministas
#   python3 test_h2.py --no-derive                # solo tabla de factibilidad
#   python3 test_h2.py --include-v1 --workers 64  # búsqueda K2 + pool v2 ∪ v1
#   python3 test_h2.py --known15 "17,133,..." --text "1871,1225,1599" --rays "..."
#
# Salida: igual formato que test_h1 (checked / survivors / hits) + hits en h2_hits.txt

import argparse
import hashlib
import hmac
import itertools
import multiprocessing as mp
import os
import sys
import time

TARGET = "bc1q7x3p3rkmkxgf20n3apkccqcmn5mdtsf8zx5227"
SUM_TOTAL = 29045
N = 24

K2_DEFAULT = "27,150,342,424,532,741,874,1159,1249,1366,1409,1599,1799,1926,2013"
TEXT_DEFAULT = "1871,1225"                      # truth + october (sick vive en K2)
RAYS_V2_DEFAULT = "466,613,640,699,1685"        # extras limpios medidos (tabla v2)
V1_POOL = [1311, 1233, 1681, 639, 539, 516, 233, 1295, 1560, 1912, 2025,
           45, 1809, 436, 1284, 701, 1399]      # pool v1 (procedencia deprecada) no-K

WORDS_FILE_CANDIDATES = ["english.txt", "bip39_english.txt",
                         "/home/z/my-project/download/assets/bip39-english.txt"]

# ---------------------------------------------------------------- wordlist
def load_wordlist():
    for p in WORDS_FILE_CANDIDATES:
        if os.path.exists(p):
            wl = [w.strip() for w in open(p) if w.strip()]
            if len(wl) == 2048:
                return wl
    sys.exit("ERROR: wordlist BIP39 (english.txt, 2048 palabras) no encontrada")

WL = load_wordlist()

# ---------------------------------------------------------------- checksum BIP39
def bip39_ok(idx):
    """idx: lista de 24 índices 1..2048. True si el checksum BIP39 es válido."""
    bits = 0
    for i in idx:
        bits = (bits << 11) | (i - 1)
    entropy = bits >> 8
    cs = bits & 0xFF
    return hashlib.sha256(entropy.to_bytes(32, "big")).digest()[0] == cs

# ---------------------------------------------------------------- secp256k1 (puro)
P = 2**256 - 2**32 - 977
NORDER = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
GX = 0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798
GY = 0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8

def _inv(a, m):
    return pow(a, m - 2, m)

def _jac_double(pt):
    X1, Y1, Z1 = pt
    if Y1 == 0:
        return (1, 1, 0)
    YY = (Y1 * Y1) % P
    S = (4 * X1 * YY) % P
    M = (3 * X1 * X1) % P                 # curva a=0 (secp256k1)
    X3 = (M * M - 2 * S) % P
    Y3 = (M * (S - X3) - 8 * YY * YY) % P
    Z3 = (2 * Y1 * Z1) % P
    return (X3, Y3, Z3)

def _jac_add(pt1, pt2):
    X1, Y1, Z1 = pt1
    X2, Y2, Z2 = pt2
    if Z1 == 0:
        return pt2
    if Z2 == 0:
        return pt1
    Z1Z1 = (Z1 * Z1) % P
    Z2Z2 = (Z2 * Z2) % P
    U1 = (X1 * Z2Z2) % P
    U2 = (X2 * Z1Z1) % P
    S1 = (Y1 * Z2 * Z2Z2) % P
    S2 = (Y2 * Z1 * Z1Z1) % P
    if U1 == U2:
        if S1 != S2:
            return (1, 1, 0)
        return _jac_double(pt1)
    H = (U2 - U1) % P
    R = (S2 - S1) % P
    HH = (H * H) % P
    HHH = (H * HH) % P
    V = (U1 * HH) % P
    X3 = (R * R - HHH - 2 * V) % P
    Y3 = (R * (V - X3) - S1 * HHH) % P
    Z3 = (Z1 * Z2 * H) % P
    return (X3, Y3, Z3)

def _jac_mul(pt, scalar):
    result = (1, 1, 0)          # punto en el infinito
    addend = pt
    while scalar:
        if scalar & 1:
            result = _jac_add(result, addend)
        addend = _jac_double(addend)
        scalar >>= 1
    return result

def compressed_pubkey(priv):
    x, y, z = _jac_mul((GX, GY, 1), priv)
    zinv = _inv(z, P)
    x = (x * zinv * zinv) % P
    y = (y * zinv * zinv * zinv) % P
    return bytes([2 | (y & 1)]) + x.to_bytes(32, "big")

# ---------------------------------------------------------------- bech32 (BIP173)
CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"

def _polymod(values):
    gen = [0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3]
    chk = 1
    for v in values:
        b = chk >> 25
        chk = ((chk & 0x1FFFFFF) << 5) ^ v
        for i in range(5):
            chk ^= gen[i] if ((b >> i) & 1) else 0
    return chk

def _hrp_expand(hrp):
    return [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]

def _convertbits(data, frombits, tobits):
    acc = 0
    bits = 0
    ret = []
    maxv = (1 << tobits) - 1
    for value in data:
        acc = ((acc << frombits) | value) & 0xFFFFFFFF
        bits += frombits
        while bits >= tobits:
            bits -= tobits
            ret.append((acc >> bits) & maxv)
    return ret

def encode_p2wpkh(h160):
    data = [0] + _convertbits(h160, 8, 5)
    chk = _polymod(_hrp_expand("bc") + data + [0] * 6) ^ 1
    checksum = [(chk >> 5 * (5 - i)) & 31 for i in range(6)]
    return "bc1" + "".join(CHARSET[d] for d in data + checksum)

# ---------------------------------------------------------------- derivación BIP84
try:                                              # vía rápida (nodo)
    from bip_utils import (Bip39SeedGenerator, Bip84, Bip84Coins, Bip44Changes)

    def _seed(mnemonic_str):
        return Bip39SeedGenerator(mnemonic_str).Generate()

    def _derive_addr_biputils(idx, _cache={}):
        key = tuple(idx)
        if key in _cache:
            return _cache[key]
        m = " ".join(WL[i - 1] for i in idx)
        addr = (Bip84.FromSeed(_seed(m), Bip84Coins.BITCOIN)
                .Purpose().Coin().Account(0)
                .Change(Bip44Changes.CHAIN_EXT).AddressIndex(0)
                .PublicKey().ToAddress())
        _cache[key] = addr
        return addr

    DERIVE_MODE = "bip_utils"
except ImportError:                               # vía pura (sandbox / sin deps)
    DERIVE_MODE = "puro"

def _seed_pure(mnemonic_str):
    return hashlib.pbkdf2_hmac("sha512", mnemonic_str.encode("utf-8"),
                               b"mnemonic", 2048)

def _bip32_derive(seed, path):
    I = hmac.new(b"Bitcoin seed", seed, hashlib.sha512).digest()
    k, c = I[:32], I[32:]
    for hardened, child in path:
        if hardened:
            data = b"\x00" + k + child.to_bytes(4, "big")
        else:
            data = compressed_pubkey(int.from_bytes(k, "big")) + child.to_bytes(4, "big")
        I = hmac.new(c, data, hashlib.sha512).digest()
        tweak = int.from_bytes(I[:32], "big")
        if tweak >= NORDER:
            raise ValueError("índice BIP32 inválido (IL >= n)")
        k = ((tweak + int.from_bytes(k, "big")) % NORDER).to_bytes(32, "big")
        c = I[32:]
    return k

def derive_addr_pure(idx, _cache={}):
    key = tuple(idx)
    if key in _cache:
        return _cache[key]
    m = " ".join(WL[i - 1] for i in idx)
    seed = _seed_pure(m)
    path = [(True, 84 + 0x80000000), (True, 0 + 0x80000000),
            (True, 0 + 0x80000000), (False, 0), (False, 0)]
    priv = int.from_bytes(_bip32_derive(seed, path), "big")
    h160 = hashlib.new("ripemd160", hashlib.sha256(compressed_pubkey(priv)).digest()).digest()
    addr = encode_p2wpkh(h160)
    _cache[key] = addr
    return addr

def derive_addr(idx):
    if DERIVE_MODE == "bip_utils":
        return _derive_addr_biputils(idx)
    return derive_addr_pure(idx)

# ---------------------------------------------------------------- generación de frases
def scan_set(K, text, extras, xval, want_derive=True):
    """Todas las colocaciones de un conjunto fijo (K + extras + text + X).
    Devuelve (candidates, survivors, hits) — hits = [(idx, addr)]."""
    candidates = survivors = 0
    hits = []
    for out in _gen_candidates_of_set(K, text, extras, xval):
        candidates += 1
        if bip39_ok(out):
            survivors += 1
            if want_derive:
                addr = derive_addr(out)
                if addr == TARGET:
                    hits.append((list(out), addr))
    return candidates, survivors, hits

def _worker(job):
    K, text, extras, xval, want_derive = job
    try:
        return scan_set(K, text, extras, xval, want_derive)
    except Exception as e:                        # nunca matar el pool
        sys.stderr.write("worker error %r: %s\n" % (extras, e))
        return (0, 0, [])

# ---------------------------------------------------------------- factibilidad
def feasibility_report(K, text, pool, n_extra):
    base = sum(K) + sum(text)
    lo = max(0, SUM_TOTAL - base - 2048)          # Σextras mínima para X ≤ 2048
    hi = SUM_TOTAL - base - 1                     # Σextras máxima para X ≥ 1
    print("== FACTIBILIDAD ARITMÉTICA ==")
    print("  |K|=%d (Σ=%d)  texto=%s (Σ=%d)  libres=%d (extras=%d + X)" %
          (len(K), sum(K), text, sum(text), N - len(K) - len(text), n_extra))
    print("  X = %d − Σextras   ⇒  Σextras debe estar en [%d, %d]" %
          (SUM_TOTAL - base, lo, hi))
    total = sum(pool)
    from math import comb
    n_comb = comb(len(pool), n_extra) if len(pool) >= n_extra else 0
    # conteo por DP de subconjuntos (rápido aunque la máquina esté lenta)
    valid = 0
    if n_comb:
        dp = {0: {0: 1}}                     # tamaño -> {suma: formas}
        for w in pool:
            for k in range(min(n_extra - 1, len(dp)) , -1, -1):
                for s, ways in list(dp.get(k, {}).items()):
                    dp.setdefault(k + 1, {})
                    dp[k + 1][s + w] = dp[k + 1].get(s + w, 0) + ways
        valid = sum(ways for s, ways in dp.get(n_extra, {}).items() if lo <= s <= hi)
    print("  pool=%d palabras (Σ=%d, máx posible con %d: %d)  combinaciones=%d  con X válido=%d" %
          (len(pool), total, n_extra,
           sum(sorted(pool)[-n_extra:]) if len(pool) >= n_extra else total, n_comb, valid))
    return valid

# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description="test_h2 — slots aritméticos exactos (K2)")
    ap.add_argument("--known15", default=K2_DEFAULT)
    ap.add_argument("--text", default=TEXT_DEFAULT)
    ap.add_argument("--rays", default=RAYS_V2_DEFAULT, help="pool de extras (slots)")
    ap.add_argument("--include-v1", action="store_true", help="añade el pool v1 (deprecado)")
    ap.add_argument("--n-extra", type=int, default=None)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--no-derive", action="store_true")
    ap.add_argument("--max-sets", type=int, default=500000)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        sys.exit(selftest())

    K = sorted(set(int(x) for x in args.known15.split(",") if x.strip()))
    text = [int(x) for x in args.text.split(",") if x.strip()]
    dup = [t for t in text if t in K]
    if dup:
        print("[dedup] texto ∩ K = %s → quitadas del texto (1 palabra = 1 hueco)" %
              [WL[t - 1] for t in dup])
        text = [t for t in text if t not in K]
    pool = set(int(x) for x in args.rays.split(",") if x.strip())
    if args.include_v1:
        pool |= set(V1_POOL)
    pool = sorted(pool - set(K) - set(text))
    n_extra = args.n_extra if args.n_extra is not None else N - len(K) - len(text) - 1

    print("TARGET  :", TARGET)
    print("modo der.:", DERIVE_MODE, " workers:", args.workers)
    print("K       :", K, "=", " ".join(WL[i - 1] for i in K))
    print("texto   :", text, "=", " ".join(WL[i - 1] for i in text))
    print("pool    :", pool, "=", " ".join(WL[i - 1] for i in pool))
    print()

    valid = feasibility_report(K, text, pool, n_extra)
    if args.no_derive:
        print("\n[--no-derive] solo informe de factibilidad; fin.")
        return 0
    if n_extra < 0 or len(pool) < n_extra:
        print("\n[ABORTA] el pool (%d) no alcanza para n_extra=%d." % (len(pool), n_extra))
        print("  Sugerencias: --include-v1 · ampliar --rays · --text con más palabras")
        return 1
    if valid == 0:
        print("\n[ABORTA] 0 combinaciones del pool alcanzan la ventana de Σextras.")
        print("  ⇒ Con este pool la aritmética es IMPOSIBLE: no gastes CPU aquí.")
        print("  La ventana exige palabras de índice alto que NO están medidas;")
        print("  prueba --include-v1 o consigue más rayos (favicon 256px limitado).")
        return 1

    want_derive = not args.no_derive
    base = sum(K) + sum(text)
    jobs = []
    for ex in itertools.combinations(pool, n_extra):
        xval = SUM_TOTAL - base - sum(ex)
        if not (1 <= xval <= 2048) or xval in K or xval in ex or xval in text:
            continue
        jobs.append((K, text, ex, xval, want_derive))
    jobs = jobs[:args.max_sets]
    print("\n== BÚSQUEDA ==  conjuntos a probar: %d  (~%d orientaciones × colocaciones c/u)" %
          (len(jobs), 2 * (len(K) + n_extra)))
    t0 = time.time()
    checked = survivors = 0
    hits = []
    if args.workers > 1:
        ctx = mp.get_context("fork")
        with ctx.Pool(args.workers) as wp:
            for i, (c, s, h) in enumerate(wp.imap_unordered(_worker, jobs, chunksize=4)):
                checked += c
                survivors += s
                for hit in h:
                    hits.append(hit)
                    print("\n*** HIT *** %s\n    addr=%s" %
                          (" ".join(WL[w - 1] for w in hit[0]), hit[1]))
                if (i + 1) % 25 == 0:
                    print("  [%6d/%d conjuntos] checked=%d survivors=%d  %.0fs" %
                          (i + 1, len(jobs), checked, survivors, time.time() - t0))
    else:
        for i, job in enumerate(jobs):
            c, s, h = _worker(job)
            checked += c
            survivors += s
            hits.extend(h)
            if (i + 1) % 10 == 0:
                print("  [%6d/%d] checked=%d survivors=%d  %.0fs" %
                      (i + 1, len(jobs), checked, survivors, time.time() - t0))
    print("\n== FIN == checked=%d survivors=%d hits=%d  (%.0fs)" %
          (checked, survivors, len(hits), time.time() - t0))
    if hits:
        with open("h2_hits.txt", "a") as f:
            for idx, addr in hits:
                f.write("%s  %s\n" % (" ".join(WL[w - 1] for w in idx), addr))
        print("hits guardados en h2_hits.txt")
    return 0 if hits == 0 else 2

# ---------------------------------------------------------------- selftest
def selftest():
    print("== SELFTEST test_h2 ==")
    # 1) empaquetado BIP39: frase sintética de 24 palabras con checksum correcto
    entropy = bytes(range(32))
    cs = hashlib.sha256(entropy).digest()[0]
    bits = (int.from_bytes(entropy, "big") << 8) | cs
    idx_synth = [(bits >> (11 * (23 - j))) & 0x7FF for j in range(24)]
    idx_synth = [v + 1 if v + 1 <= 2048 else 2048 for v in idx_synth]  # 1..2048
    ok1 = bip39_ok(idx_synth)
    print("  [1] empaquetado/suma de control BIP39 (24w sintética):", "OK" if ok1 else "FALLO")
    # 2) vector oficial BIP84 (frase de 12 palabras; la derivación no exige checksum)
    idx = [WL.index("abandon") + 1] * 11 + [WL.index("about") + 1]
    addr = derive_addr(idx)
    print("  [2] m/84'/0'/0'/0/0 =", addr)
    esperado = "bc1qcr8te4kr609gcawutmrza0j4xv80jy8z306fyu"
    print("      esperado (BIP84)  =", esperado, "→", "OK" if addr == esperado else "FALLO")
    # 3) frase sintética H1: K2 + extras v1 + truth/october/X, plantada en orientación 0
    K = K2_LIST
    text = [1871, 1225]
    extras = [1233, 1284, 1560, 1912, 2018, 2025]
    xval = SUM_TOTAL - sum(K) - sum(text) - sum(extras)
    assert 1 <= xval <= 2048 and xval not in K + text + extras, "X sintético inválido: %d" % xval
    merged = sorted(set(K) | set(extras))
    frase = merged + text + [xval]              # orientación start=0, dir=+1, texto al final
    found = any(cand == frase for cand in _gen_candidates_of_set(K, text, extras, xval))
    print("  [3] frase sintética generada por scan_set:", "OK" if found else "FALLO",
          "(X=%d, Σ=%d)" % (xval, sum(frase)))
    good = ok1 and addr == esperado and found
    print("== SELFTEST %s ==" % ("OK" if good else "FALLO"))
    return 0 if good else 3

def _gen_candidates_of_set(K, text, extras, xval, want_derive=True):
    """Variante generadora (para selftest): produce candidatos como listas."""
    merged = sorted(set(K) | set(extras))
    m = len(merged)
    t = len(text)
    for start in range(m):
        for direction in (1, -1):
            base = [merged[(start + direction * i) % m] for i in range(m)]
            for pos in itertools.combinations(range(N), t + 1):
                for xslot in pos:
                    others = [p for p in pos if p != xslot]
                    for perm in itertools.permutations(text):
                        out = []
                        bi = 0
                        for p in range(N):
                            if p == xslot:
                                out.append(xval)
                            elif p in others:
                                out.append(perm[others.index(p)])
                            else:
                                out.append(base[bi])
                                bi += 1
                        yield out

# orden limpio: definir K2_LIST tras las constantes
K2_LIST = [int(x) for x in K2_DEFAULT.split(",")]

if __name__ == "__main__":
    sys.exit(main())
