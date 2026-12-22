#!/usr/bin/env python3
"""order_consume.py — read survivor records (24 x uint16 LE) from ./surv/*.bin,
derive BIP84 m/84'/0'/0'/0/0 address, compare to target.

run: python3 order_consume.py [workers]
Wordlist: english.txt (BIP39, 2048 words) next to this script.
"""
import glob, hashlib, os, struct, sys, time
from multiprocessing import Pool

TARGET = 'bc1q7x3p3rkmkxgf20n3apkccqcmn5mdtsf8zx5227'
_cand = [p for p in ('english.txt', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'english.txt'),
                     '/home/z/my-project/download/puzzle_assets/english.txt') if os.path.exists(p)]
WL = [w.strip() for w in open(_cand[0])] if _cand else []
assert len(WL) == 2048, 'english.txt (BIP39) not found next to script'
SURV = 'surv'

import coincurve
from hashlib import sha512
import hmac as _hmac

CURVE_ORDER = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141

def hmac_sha512(key, msg):
    return _hmac.new(key, msg, sha512).digest()

def convertbits(data, frombits, tobits, pad=True):
    acc = 0; bits = 0; ret = []
    maxv = (1 << tobits) - 1
    for value in data:
        acc = (acc << frombits) | value
        bits += frombits
        while bits >= tobits:
            bits -= tobits
            ret.append((acc >> bits) & maxv)
    if pad and bits:
        ret.append((acc << (tobits - bits)) & maxv)
    return ret

def CKDpriv(k, chain, index):
    data = b'\x00' + k.to_bytes(32, 'big') + index.to_bytes(4, 'big')
    I = hmac_sha512(chain, data)
    kn = (k + int.from_bytes(I[:32], 'big')) % CURVE_ORDER
    return kn, I[32:]

def CKDpriv_norm(k, chain, index):
    pub = coincurve.PrivateKey(k.to_bytes(32, 'big')).public_key.format(compressed=True)
    data = pub + index.to_bytes(4, 'big')
    I = hmac_sha512(chain, data)
    kn = (k + int.from_bytes(I[:32], 'big')) % CURVE_ORDER
    return kn, I[32:], pub

def segwit_addr(h160):
    # bech32 (witver 0) P2WPKH per BIP173 reference
    CH = 'qpzry9x8gf2tvdw0s3jn54khce6mua7l'
    def polymod(values):
        gen = [0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3]
        chk = 1
        for v in values:
            b = chk >> 25
            chk = (chk & 0x1ffffff) << 5 ^ v
            for i in range(5):
                chk ^= gen[i] if ((b >> i) & 1) else 0
        return chk
    def hrp_expand(hrp):
        return [ord(x) >> 5 for x in hrp] + [0] + [ord(x) & 31 for x in hrp]
    hrp = 'bc'
    data = [0] + convertbits(h160, 8, 5)
    pm = polymod(hrp_expand(hrp) + data + [0, 0, 0, 0, 0, 0]) ^ 1
    checksum = [(pm >> 5 * (5 - d)) & 31 for d in range(6)]
    return hrp + '1' + ''.join(CH[d] for d in data + checksum)

def derive_addr(seed64):
    """BIP84 m/84'/0'/0'/0/0 -> bc1q address from 64-byte BIP39 seed."""
    I = hmac_sha512(b'Bitcoin seed', seed64)
    k = int.from_bytes(I[:32], 'big')
    chain = I[32:]
    for idx in (84 + 2**31, 2**31, 2**31):  # 84'/0'/0'
        k, chain = CKDpriv(k, chain, idx)
    for idx in (0, 0):  # /0/0 non-hardened
        k, chain, _ = CKDpriv_norm(k, chain, idx)
    pub = coincurve.PrivateKey(k.to_bytes(32, 'big')).public_key.format(compressed=True)
    h160 = hashlib.new('ripemd160', hashlib.sha256(pub).digest()).digest()
    return segwit_addr(h160)

def selftest():
    idx = [WL.index(w) + 1 for w in ['abandon']*11 + ['about']]
    words = ' '.join(WL[i-1] for i in idx)
    seed = hashlib.pbkdf2_hmac('sha512', words.encode(), b'mnemonic', 2048)
    a = derive_addr(seed)
    ok = a == 'bc1qcr8te4kr609gcawutmrza0j4xv80jy8z306fyu'
    print('selftest:', 'OK' if ok else f'FAIL got {a}', flush=True)
    return ok

def process_file(path):
    hits = []
    n = os.path.getsize(path) // 48
    t0 = time.time()
    with open(path, 'rb') as f:
        for _ in range(n):
            rec = f.read(48)
            idx = struct.unpack('<24H', rec)
            words = ' '.join(WL[x-1] for x in idx)
            seed = hashlib.pbkdf2_hmac('sha512', words.encode(), b'mnemonic', 2048)
            a = derive_addr(seed)
            if a == TARGET:
                print('*** HIT ***', words, a, flush=True)
                hits.append((words, a))
                with open('ORDER_HITS.txt', 'a') as hf:
                    hf.write(f'{words} | {a}\n')
    return hits, n, time.time() - t0

def main():
    if not selftest():
        return 2
    files = sorted(glob.glob(os.path.join(SURV, 'surv_*.bin')))
    print(f'{len(files)} survivor files, {sum(os.path.getsize(f) for f in files)//48} records', flush=True)
    workers = int(sys.argv[1]) if len(sys.argv) > 1 else min(32, os.cpu_count() or 4)
    all_hits = []
    t0 = time.time()
    with Pool(workers) as pool:
        for hits, n, dt in pool.imap_unordered(process_file, files):
            all_hits.extend(hits)
            print(f'records={n} in {dt:.0f}s (hits so far {len(all_hits)})', flush=True)
    print(f'== FIN == hits={len(all_hits)} ({time.time()-t0:.0f}s)')
    for w, a in all_hits:
        print('HIT:', w, a)
    return 2 if all_hits else 0

if __name__ == '__main__':
    sys.exit(main())
